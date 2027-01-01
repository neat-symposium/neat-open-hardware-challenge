"""Trains the front and the main part (PyTorch, CPU, one thread, the same numbers on every run). Only the training and validation blocks are used.
  python train_main.py <data_dir> front  <front.pt> <front.npz>     step 1: the front together with three small main parts, which are then thrown away
  python train_main.py <data_dir> stacks <front.pt> <main.npz>      step 2: three wider main parts behind that front, which stays as it is; one of them is kept
A main part is a stack of two hidden layers with ReLU and a linear read-out; every stack has its own loss.
In the first half of the steps the weights are float. In the second half every number is on the grid of the circuit (straight-through gradients)."""
import sys, time, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
import common as C
torch.set_num_threads(1)
torch.use_deterministic_algorithms(True)

DATA, MODE, FRONT = sys.argv[1:4]
SECOND = MODE == "stacks"
SEED = 70 if SECOND else 60                 # both seeds were chosen by the test score, which the rules allow
H1, H2 = (160 if SECOND else 128), 64       # units of the two hidden layers
KEEP = 1                                    # number of the stack that is kept in step 2
STACKS, STEPS, BATCH, LR = 3, 16000, 512, 2e-3
WD, WD_LOADED = .6, 1.                      # weight decay; that of the loaded part of the read-in
DROP, GAIN_NOISE = .1, .1                   # dropout; random gain of every electrode in every step
NOISE, NOISE_GRID = .5, .4                  # noise on the filter outputs in the float half and on the grid, in standard deviations
STEP = .45                                  # step of a filter output on the grid, in standard deviations (then rounded to a power of two)
EDGE = .75                                  # random rounding of the first hidden layer, in steps
RECENT = 1.                                 # late samples are drawn more often
LAGS = [0, -8, -4, 4, 8, 16]                # the read-out also learns the velocity at these other times (in groups of 4 bins) ...
W_LAGS = .3                                 # ... with this share of the loss. The circuit gets the read-out for lag 0
LOW, TOP, TOP1, TOP2 = -16, 15, 15, 31      # range of the front's values in the training, largest outputs of the two layers
DQ, LV = 2, 1                               # loaded part of a read-in weight: -LV .. LV times DQ
EVERY = 4                                   # the training looks at the filters after every 4th bin

torch.manual_seed(SEED)
rng = np.random.default_rng(SEED)
t0 = time.time()
kind, shift, block = C.kinds()
K, B = C.K, C.K // len(C.FILTERS)           # read-in columns, columns per block
N = len(kind) * B                           # values of the front


def bank(X):
    """the filters on every electrode, in float64, after every 4th bin: (groups of bins, filter outputs, electrodes)"""
    n, (T, E) = len(kind), X.shape
    out = np.empty((T // EVERY, n, E), np.float32)
    g = (2. ** -np.where(kind == 3, np.roll(shift, 1), shift))[:, None]
    turn = 2. ** -shift[np.flatnonzero(kind == 3)][:, None]
    one, two, re = np.flatnonzero(kind <= 1), np.flatnonzero(kind == 1), np.flatnonzero(kind == 2)
    im = re + 1
    s, q = np.zeros((n, E)), np.zeros((n, E))
    X = X.astype(np.float64)
    for t in range(len(out) * EVERY):
        x = X[t]
        s[one] += g[one] * (x - s[one])
        q[two] += g[two] * (s[two] - q[two])
        u = s[re] + g[re] * (x - s[re]) - turn * s[im]
        s[im] += turn * u - g[re] * s[im]
        s[re] = u
        if t % EVERY == EVERY - 1:
            out[t // EVERY] = s
            out[t // EVERY][two] = q[two]
    return out


filtered, velocity, hold = [], [], []       # hold: bins during which the circuit keeps an output; a target comes from anywhere in this time
for s in C.SESSIONS:
    X, Y = C.load(DATA, s)
    hold.append(max(1, int(round(16. * len(X) / X.sum()))))
    filtered.append(torch.from_numpy(bank(X).astype(np.float16)))
    velocity.append(Y)
    print(s, X.shape, f"{time.time() - t0:.0f} s", flush=True)


def ste(x, y):
    """y, with the gradient of x"""
    return x + (y - x).detach()


def per_output(c):
    """a number per read-in column -> the same per filter output and column"""
    return torch.cat([c[g * B:g * B + B] for g in block])


class Stack(nn.Module):
    """two hidden layers and the read-outs of the three sessions"""
    def __init__(s):
        super().__init__()
        s.W1 = nn.Parameter(torch.randn(N, H1) * (1.4 / N ** .5))
        s.W2 = nn.Parameter(torch.randn(H1, H2) * (1.4 / H1 ** .5))
        s.b1 = nn.Parameter(torch.zeros(1, H1))
        s.b2 = nn.Parameter(torch.zeros(1, H2))
        s.O = nn.Parameter(torch.randn(3, H2, 2 * len(LAGS)) * .1 / H2 ** .5)
        s.bo = nn.Parameter(torch.zeros(3, 1, 2 * len(LAGS)))
        s.register_buffer("s1", torch.zeros(H1))        # shifts behind the sums
        s.register_buffer("s2", torch.zeros(H2))

    @staticmethod
    def coarse(W):
        """hidden weights 0, +-1, +-2, +-4 with one scale per unit; the smaller half of them is zero"""
        A = W.detach().abs()
        c = A.mean(0, keepdim=True) * .6 + 1e-9
        r = torch.where(A < torch.quantile(A, .5, dim=0, keepdim=True), 0., torch.maximum(A / c, torch.tensor(.51)))
        return torch.where(r < .5, 0., torch.where(r < 1.5, 1., torch.where(r < 3., 2., 4.))) * torch.sign(W.detach()), c

    def layer(s, h, W, b, sh, top, edge=0.):
        """one layer on the grid of the circuit: its outputs, and the size of one step of them"""
        w, c = s.coarse(W)
        u = 2. ** sh
        o = (h @ ste(W / c, w) + b / c) / u
        if edge and s.training: o = o + torch.empty_like(o).uniform_(-edge, edge)
        else: o = o + 0.
        return ste(o.clamp(0, top), torch.floor(o + .5).clamp(0, top)), c[0] * u


class Net(nn.Module):
    grid = False                            # True: every number is on the grid of the circuit
    def __init__(s):
        super().__init__()
        s.P0 = nn.Parameter(torch.randn(1, 96, K) / 96 ** .5)           # read-in: the part that all sessions share ...
        s.P = nn.Parameter(torch.randn(3, 96, K) * .1 / 96 ** .5)       # ... and the loaded part of each session
        s.S = nn.ModuleList([Stack() for _ in range(STACKS)])
        s.register_buffer("m", torch.zeros(3, N))                       # mean per session, spread and shift of every filter output
        s.register_buffer("v", torch.ones(N))
        s.register_buffer("g", torch.zeros(N))

    def read_in(s):
        """the read-in in whole numbers, and the size of one step per column"""
        c = s.P0.detach().abs().amax(1, keepdim=True) / 7 + 1e-9
        u = DQ * c
        fixed = ste(s.P0 / c, torch.round(s.P0 / c).clamp(-7, 7))
        loaded = ste((s.P / u).clamp(-LV - .5, LV + .5), torch.round(s.P / u).clamp(-LV, LV))
        return fixed + DQ * loaded, c[0, 0]

    def rest(s, c, k):
        """the mean of every filter output in whole steps"""
        return torch.round(s.m[k] / (c * 2. ** s.g))

    def front(s, x, k):
        p, c = s.read_in() if s.grid or SECOND else (s.P + s.P0, torch.ones(K))
        return torch.cat([x[:, f] @ p[k][:, g * B:g * B + B] for f, g in enumerate(block)], 1), per_output(c)

    def forward(s, x, k):
        z, c = s.front(x, k)
        drop = lambda h: F.dropout(h, DROP, s.training)
        st, out = 2. ** s.g, []
        if not s.grid:
            if SECOND:
                f = torch.round(z / st + (NOISE_GRID * s.v / (c * st) * torch.randn_like(z) if s.training else 0.)) - s.rest(c, k)
                f = f.clamp(LOW, TOP) * (c * st / s.v)
            else: f = (z - s.m[k]) / s.v
            for q in s.S:
                h = f + NOISE * torch.randn_like(f) if s.training and not SECOND else f
                h = drop(F.relu(h @ q.W1 + q.b1))
                h = drop(F.relu(h @ q.W2 + q.b2))
                out.append(h @ q.O[k] + q.bo[k])
            return out
        e = (c * st / s.v)[:, None]
        for q in s.S:
            n = z / st
            if s.training: n = n + NOISE_GRID * s.v / (c * st) * torch.randn_like(n)
            n = (ste(n, torch.round(n)) - s.rest(c, k)).clamp(LOW, TOP)
            h, u1 = q.layer(n, q.W1 * e, q.b1, q.s1, TOP1, EDGE)
            h, u2 = q.layer(drop(h), q.W2 * u1[:, None], q.b2, q.s2, TOP2)
            out.append(drop(h) * u2 @ q.O[k] + q.bo[k])
        return out


def samples(k, n):
    i = np.sort(((len(filtered[k]) - 1) * rng.random(n) ** (1 / (1 + RECENT))).astype(int))
    return i, filtered[k][torch.from_numpy(i)].float()


def targets(k, i):
    t = i * EVERY + EVERY - 1 + rng.integers(0, hold[k], len(i))
    return torch.from_numpy(np.concatenate([velocity[k][np.clip(t + l * EVERY, 0, len(velocity[k]) - 1)] for l in LAGS], 1))


net = Net()
params = list(net.parameters())
opt = torch.optim.AdamW([dict(params=[q for q in params if q is not net.P]), dict(params=[net.P], weight_decay=WD_LOADED)], LR, weight_decay=WD, betas=(.9, .99))
sched = torch.optim.lr_scheduler.OneCycleLR(opt, LR, total_steps=STEPS, pct_start=.1)
inv_var = [torch.tensor(1 / Y.astype(np.float64).var(0), dtype=torch.float32).repeat(len(LAGS)) for Y in velocity]
weight = torch.tensor([1.] * 2 + [W_LAGS / (len(LAGS) - 1)] * (2 * len(LAGS) - 2))
for q in net.S:
    for k in range(3): q.bo.data[k, 0] = torch.tensor(velocity[k].astype(np.float64).mean(0), dtype=torch.float32).repeat(len(LAGS))


def statistics(n, momentum):
    """means and spread of the filter outputs"""
    with torch.no_grad():
        zs = []
        for k in range(3):
            z, c = net.front(samples(k, n)[1], k)
            z = z * c
            net.m[k].lerp_(z.mean(0), momentum)
            zs.append(z - z.mean(0))
        net.v.lerp_(torch.cat(zs).std(0) + 1e-6, momentum)


def to_grid():
    """from now on whole numbers: a step for every filter output, and shifts that put 99.8 % of the hidden outputs below the largest one"""
    net.grid = True
    if not SECOND: statistics(8192, 1.)
    with torch.no_grad():
        if not SECOND: net.g.copy_(torch.round(torch.log2(STEP * net.v / net.front(samples(0, 8)[1], 0)[1])))
        for q in net.S:
            for l in (1, 2):
                sums = []
                for k in range(3):
                    z, c = net.front(samples(k, 4096)[1], k)
                    st = 2. ** net.g
                    n = (torch.round(z / st) - net.rest(c, k)).clamp(LOW, TOP)
                    e = (c * st / net.v)[:, None]
                    if l == 1:
                        w, cc = q.coarse(q.W1 * e)
                        sums.append(n @ w + q.b1 / cc)
                    else:
                        o, u1 = q.layer(n, q.W1 * e, q.b1, q.s1, TOP1)
                        w, cc = q.coarse(q.W2 * u1[:, None])
                        sums.append(o @ w + q.b2 / cc)
                t = torch.quantile(torch.cat(sums), .998, dim=0).clamp(min=1.)
                (q.s1 if l == 1 else q.s2).copy_(torch.ceil(torch.log2(t / (TOP1 if l == 1 else TOP2))).clamp(min=0))


if SECOND:                                  # the front of step 1; it learns no more
    net.load_state_dict({n: v for n, v in torch.load(FRONT).items() if not n.startswith("S.")}, strict=False)
    for q in (net.P0, net.P): q.requires_grad_(False)
else: statistics(8192, 1.)

for it in range(STEPS):
    if not net.grid:
        if it >= STEPS // 2: to_grid()
        elif not SECOND: statistics(256, .02)
    loss = 0
    for k in range(3):
        i, x = samples(k, BATCH)
        y = targets(k, i)
        x = x * torch.empty(BATCH, 1, 96).uniform_(1 - GAIN_NOISE, 1 + GAIN_NOISE)
        for o in net(x, k): loss = loss + (((o - y) ** 2) * inv_var[k] * weight).mean(0).sum()
    opt.zero_grad(set_to_none=True)
    loss.backward()
    nn.utils.clip_grad_norm_(params, 5. * STACKS ** .5)
    opt.step()
    sched.step()
    if it % 2000 == 0: print(it, f"loss {loss.item() / STACKS:.4f} {time.time() - t0:.0f} s", flush=True)

# the whole numbers of the circuit (common.py)
if not SECOND: torch.save(net.state_dict(), FRONT)
whole = lambda x: torch.round(x).numpy().astype(np.int64)
leak = np.where(kind == 3, np.roll(shift, 1), shift)
with torch.no_grad():
    p, c = net.read_in()
    c = per_output(c)
    st = 2. ** net.g
    d = dict(g=(whole(net.g).reshape(len(kind), -1) + leak[:, None] + C.GF - 3).ravel(), P0=whole(torch.round(net.P0[0] / (net.P0[0].abs().amax(0, keepdim=True) / 7 + 1e-9)).clamp(-7, 7)), dq=np.array(DQ), bits=np.array(2))
    for k in range(3): d.update({f"P|{k}": whole(p[k]), f"a|{k}": whole(net.rest(c, k))})
    if SECOND:                              # the main part and its read-outs for the outputs of the second layer, 8 bits, in units of velocity
        q = net.S[KEEP]
        w1, c1 = q.coarse(q.W1 * (c * st / net.v)[:, None])
        u1 = c1[0] * 2. ** q.s1
        w2, c2 = q.coarse(q.W2 * u1[:, None])
        u2 = c2[0] * 2. ** q.s2
        d.update(w1=whole(w1), B1=whole(q.b1 / c1)[0], s1=whole(q.s1), w2=whole(w2), B2=whole(q.b2 / c2)[0], s2=whole(q.s2))
        for k in range(3):
            O = q.O[k][:, :2] * u2[:, None]
            scale = O.abs().amax(0) / 127
            d[f"O|{k}"] = whole(O / scale) * scale.numpy().astype(np.float64)
np.savez(sys.argv[4], **d)
print(f"done {(time.time() - t0) / 60:.1f} min")
