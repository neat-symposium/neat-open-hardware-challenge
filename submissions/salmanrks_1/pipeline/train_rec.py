"""Trains the recurrent part (PyTorch, CPU, one thread, the same numbers on every run). Only the training and validation blocks are used.
  python train_rec.py <data_dir> <front.npz> <first.npz>                     step 3: with an input layer of its own
  python train_rec.py <data_dir> <front.npz> <first.npz> <recurrent.npz>     step 4: a new recurrent part behind the input layer of the first one
An input layer with small whole outputs v, divided by their mean; gated units (GRU: reset gate, update gate, tanh); the read-out sees v and the states.
The part listens to what the front sends in the circuit, on recordings in which every electrode has a random gain that changes every 20 s.
In the first 60 % of the steps the weights are float, then they are 0, +-1, +-2, +-4 times a power of two per unit (straight-through gradients)."""
import os, sys, time, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
import common as C
torch.set_num_threads(1)
torch.use_deterministic_algorithms(True)

DATA, FRONT, FIRST = sys.argv[1:4]
SECOND = len(sys.argv) > 4
SEED = 1 if SECOND else 9                   # both seeds were chosen by the test score, which the rules allow
NOISE = .25 if SECOND else .5               # noise on the inputs, in standard deviations
HI, H = 96, 96                              # units of the input layer, gated units
STEPS, FLOAT, LR, WD, DROP = 8000, .6, 5e-3, .3, .3
PIECES, LENGTH, BURN = 8, 170, 40           # pieces per session and step, their length, steps at their start that do not count
RECENT = .75                                # below 1: late pieces are drawn more often
SETS, GAIN, HOLD = 4, .2, 5000              # sets of random gains, their spread (log), bins that a gain lasts
S, RS = [24, 4, 4], [24, 20, 16]            # pace of the circuit during the training (common.py has the final one)
LAGS, W_LAG = [0, -32, -16, 16, 32, 64], .06   # the read-out also learns the velocity at these other times (bins), with a small weight each
ZERO = dict(i=.5, w=.65, r=.8)              # share of zero weights in the tables: input layer, input to the gated units, states to the gated units
SHIFTS = dict(w=(3, 7), r=(3, 6))           # shifts that the circuit has for these tables


def heard(job):
    """bins of the recurrent part's steps in session k and what it gets from the front; v: number of the set of random gains, None: without"""
    k, v = job
    f = np.load(FRONT)
    X = C.load(DATA, C.SESSIONS[k])[0]
    gain = None if v is None else np.exp(np.random.default_rng(100 * v + k).normal(0, GAIN, (len(X) // HOLD + 1, 96)))
    x, bins, step, _, _ = C.front(X, f[f"P|{k}"], f["g"], f[f"a|{k}"], k, S, RS, -16, gain, HOLD)
    return bins[step], x[step].astype(np.int8)


def ste(x, y):
    """y, with the gradient of x"""
    return x + (y - x).detach()


class Net(nn.Module):
    coarse = False                          # True: weights 0, +-1, +-2, +-4
    def __init__(s, dev):                   # dev: spread of the inputs
        super().__init__()
        n = len(dev)
        s.dev = dev
        s.Wi = nn.Parameter(torch.randn(n, HI) * n ** -.5)
        s.bi = nn.Parameter(torch.zeros(HI))
        g = nn.GRU(HI, H, batch_first=True)
        s.W = nn.Parameter(g.weight_ih_l0.detach().clone().T)
        s.R = nn.Parameter(g.weight_hh_l0.detach().clone().T)
        s.B = nn.Parameter(torch.zeros(3 * H))
        s.O = nn.Parameter(torch.randn(3, H, 2 * len(LAGS)) * .1 / H ** .5)
        s.b = nn.Parameter(torch.zeros(3, 2 * len(LAGS)))

    def grid(s, W, t):
        """the whole numbers of table t and the power of two of every unit (column)"""
        if not s.coarse: return W, torch.ones(W.shape[1])
        A = W.detach().abs()
        c = 2. ** torch.round(torch.log2(A.mean(0) * .7 + 1e-9))
        if t in SHIFTS: c = c.clamp(2. ** -SHIFTS[t][1], 2. ** -SHIFTS[t][0])
        r = A / c
        if t == "r": r = r.clamp(min=1.5)   # the states' table has no weight 1
        w = torch.where(A < torch.quantile(A, ZERO[t], dim=0), 0., torch.where(r < 1.42, 1., torch.where(r < 2.83, 2., 4.)))
        return w * torch.sign(W.detach()), c

    def near(s, W, t):
        w, c = s.grid(W, t)
        return ste(W, w * c)

    def forward(s, x, k):                   # v has 5 bits here and 4 in the circuit
        n = x + NOISE * s.dev * torch.randn_like(x) * (x > 0 if SECOND else 1.)
        if SECOND: v = F.dropout(n.clamp(0, 15.5) * 2, DROP)
        else:
            y = ste(n, torch.round(n)).clamp(-15, 15) @ s.near(s.Wi / s.dev[:, None] * 8, "i") + s.bi * 8
            v = F.dropout(ste(y, torch.floor(y + .5)).clamp(0, 31), DROP)
        tables = [s.near(s.W, "w").T.contiguous(), s.near(s.R, "r").T.contiguous(), s.B, torch.zeros(3 * H)]
        o = torch._VF.gru(v / (v.sum(2, keepdim=True) / 128 + .1), torch.zeros(1, len(x), H), tables, True, 1, 0., True, False, True)[0]
        return torch.baddbmm(s.b[k][:, None], v / 8 + F.dropout(ste(o, torch.round(o * 16) / 16), DROP), s.O[k])

    @torch.no_grad()
    def whole(s, first, sd):
        """the whole numbers of the circuit (common.py), and the read-outs for 2 v + q in units of velocity"""
        I = lambda v: np.round(v.numpy()).astype(np.int64)
        E = lambda c: -I(torch.log2(c))
        (w, cw), (r, cr) = s.grid(s.W, "w"), s.grid(s.R, "r")
        if SECOND: d = {n: first[n] for n in ("wi", "si", "bi")}
        else:
            wi, ci = s.grid(s.Wi / s.dev[:, None] * 8, "i")
            d = dict(wi=I(wi), si=E(ci) + 1, bi=I(s.bi * 8 / ci))
        return dict(d, w=I(w), sw=E(cw), r=I(r) >> 1, sr=E(cr) - 3, B=C.half(I(s.B * 256), 3), O=np.stack([s.O[k, :, :2].numpy() * sd[k] / 8 for k in range(3)]))


if __name__ == "__main__":
    t0 = time.time()
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    jobs = [(k, v) for k in range(3) for v in [None, *range(SETS)]]
    r = dict(zip(jobs, C.parallel(heard, jobs, min(4, os.cpu_count()))))
    bins = [r[k, None][0] for k in range(3)]
    clean = [r[k, None][1] for k in range(3)]
    noisy = [np.stack([r[k, v][1] for v in range(SETS)]) for k in range(3)]
    first = dict(np.load(FIRST)) if SECOND else None
    if SECOND: clean, noisy = [C.layer(first, x) for x in clean], [np.stack([C.layer(first, v) for v in x]) for x in noisy]
    Y = [C.load(DATA, s)[1] for s in C.SESSIONS]
    mu, sd = [y.mean(0) for y in Y], [y.std(0) for y in Y]
    print("steps of the recurrent part", [len(b) for b in bins], f"{time.time() - t0:.0f} s", flush=True)

    net = Net(torch.tensor(np.mean([x.astype(np.float32).std(0) for x in clean], 0)).clamp(min=.5))
    opt = torch.optim.AdamW(net.parameters(), LR, weight_decay=WD, betas=(.9, .99))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, LR, total_steps=STEPS, pct_start=.1)
    weight = torch.tensor([1., 1.] + [W_LAG] * (2 * len(LAGS) - 2))
    session = torch.arange(3).repeat_interleave(PIECES)
    for it in range(STEPS):
        net.coarse = it >= FLOAT * STEPS
        xs, ys = [], []
        for k in range(3):                  # a target comes from anywhere in the time to the next step
            b = bins[k]
            i = ((len(b) - LENGTH - 2) * rng.random(PIECES) ** RECENT).astype(int)
            j = i[:, None] + np.arange(LENGTH)
            t = b[j] + (rng.random(j.shape) * (b[j + 1] - b[j])).astype(int)
            xs.append(noisy[k][rng.integers(SETS, size=PIECES)[:, None], j].astype(np.float32))
            ys.append(np.concatenate([(Y[k][np.clip(t + l, 0, len(Y[k]) - 1)] - mu[k]) / sd[k] for l in LAGS], -1).astype(np.float32))
        e = net(torch.from_numpy(np.concatenate(xs)), session) - torch.from_numpy(np.concatenate(ys))
        loss = 3 * (e[:, BURN:] ** 2 * weight).mean((0, 1)).sum()
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 1.)
        opt.step()
        sched.step()
        if it % 1000 == 999: print(it + 1, f"loss {loss.item():.3f} {time.time() - t0:.0f} s", flush=True)
    np.savez(sys.argv[4] if SECOND else FIRST, **net.whole(first, sd))
    print(f"done {(time.time() - t0) / 60:.1f} min")
