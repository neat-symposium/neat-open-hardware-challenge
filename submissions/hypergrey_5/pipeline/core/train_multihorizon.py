"""Train an event-paced memory network with auxiliary motion prediction.

Based on Nahata's Apache-2.0 mem_train.py at commit
02d9395bb24a683d9e471bf83247420a2b8280c9. The integer circuit and weight
format are unchanged. A disposable training head predicts current velocity,
two forward-average velocities, and a backward velocity difference. Future
velocities are training targets only and stay inside the unmasked prefix.

Usage: train_multihorizon.py <masked data> <out .pt> --E 5 --h 112 --sparse .78 --seed 1729

The network steps once per E mean bins of events. Its inputs are the events of the 96 channels since the last step and
the bins elapsed. They are projected to 32 sums, each sum passes four leaky filters, then comes a rectified layer and a
layer whose units leak at fixed rates (2^0 to 2^-3 per step) and feed back into themselves. No gates, no products.
All weights are shared by the three sessions; only the linear read-out used for the training loss is per session, and
it is thrown away (fit_joint.py fits the read-out of the circuit).

In the second half of the training the forward pass is the circuit's: weights rounded to signed powers of two, signals to
5 bits, and a dead-band of two steps on the features and the first layer. The gradient passes the rounding unchanged.
The test block is never read.
"""
import argparse
from pathlib import Path
import sys
import time

import numpy as np
import torch

REFERENCE = Path(__file__).resolve().parent / "upstream" / "pipeline"
sys.path.insert(0, str(REFERENCE))
from mem_model import SESSIONS, SHIFT, pace, threshold

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); A = p.add_argument
A("data"); A("out"); A("--E", type=float, required=True, help="mean bins per step"); A("--h", type=int, required=True, help="units per layer")
A("--sparse", type=float, required=True, help="share of zero weights in the three weight matrices"); A("--seed", type=int, required=True)
A("--aug", type=float, default=.35, help="a channel keeps 1-aug to 1 of its events, drawn per window"); A("--drop", type=float, default=.05)
A("--steps", type=int, default=2400); A("--lr", type=float, default=4e-3); A("--wd", type=float, default=.01)
A("--recency", type=float, default=120000, help="half-life in bins of the window starts"); A("--pilot", type=int, default=0, help="stop after this many steps")
A("--batch", type=int, default=20, help="training windows per session in one step")
A("--kernels", type=int, nargs=4, default=(0, 1, 3, 6), choices=range(8))
A("--fast-emphasis", type=float, default=0.0, help="extra loss weight on fast training targets")
a = p.parse_args()
if a.fast_emphasis < 0:
    p.error("--fast-emphasis must be nonnegative")
P, KS, SB, SDX, BATCH, DEAD = 32, tuple(a.kernels), 5, .5, a.batch, 2
TARGET_WEIGHTS = torch.tensor([1.0, 1.0, .35, .35, .20, .20, .12, .12])
torch.set_num_threads(1); torch.use_deterministic_algorithms(True); torch.manual_seed(a.seed); rng = np.random.default_rng(a.seed)
H = a.h; T = int(768 / a.E); W = T // 3                                 # steps of a window; the first third only warms up
LV = 2. ** (SB - 2); TOP = (2 ** SB - 1) / LV                           # steps per unit of signal, largest signal

def motion_targets(velocity, step_bins):
    """Construct labels from the allowed prefix, with completed horizons only."""
    index = step_bins[step_bins + 12 < len(velocity)]
    cumulative = np.vstack((np.zeros((1, 2)), np.cumsum(velocity, axis=0, dtype=np.float64)))
    start = np.maximum(index - 6, 0)
    past = (cumulative[index + 1] - cumulative[start]) / (index + 1 - start)[:, None]
    near = (cumulative[index + 5] - cumulative[index + 1]) / 4
    far = (cumulative[index + 13] - cumulative[index + 1]) / 12
    now = velocity[index]
    targets = np.column_stack((now, near, far, now - past))
    return ((targets - targets.mean(0)) / targets.std(0).clip(1e-8)).astype(np.float32)


D = []
for s in SESSIONS:
    with np.load(f"{a.data}/{s}.npz", allow_pickle=False) as d:
        train, validation, test = (d[f"ind_{split}"] for split in ("train", "val", "test"))
        n = int(validation[-1]) + 1
        if not bool(d["test_labels_hidden"]) or test[0] != n or not np.array_equal(np.r_[train, validation], np.arange(n)):
            raise ValueError(f"Expected one masked, chronological prefix in {s}")
        spikes, labels = d["spikes"], d["vel"]
        if spikes[test].any() or not np.isnan(labels[test]).all():
            raise ValueError(f"The test block is not masked in {s}")
        X = (spikes[:n] > 0).astype(np.int32)
        V = labels[:n].astype(np.float64)
    x, e = pace(X, threshold(a.E, X)); x = x.astype(np.float32)
    labels = motion_targets(V, e)
    speed = np.linalg.norm(labels[:, :2], axis=1)
    cutoff = max(float(np.quantile(speed, .75)), 1e-6)
    extra = np.clip((speed - cutoff) / cutoff, 0, 1)
    importance = torch.from_numpy((1 + a.fast_emphasis * extra).astype(np.float32))
    D.append(dict(X=torch.from_numpy(x[:len(labels)]), Z=torch.from_numpy(labels),
                  importance=importance, n=len(labels), mean=x.mean(0)))
    print(f"{s}: {n:,} permitted bins, {len(labels):,} labelled updates", flush=True)
MU = torch.tensor(np.mean([d["mean"] for d in D], 0).astype(np.float32))
SD = SDX * torch.tensor([.5 * 2. ** SHIFT[k] for k in KS])

normal = torch.randn
def uniform(n, *shape): return (torch.rand(*shape) * 2 - 1) * n ** -.5
# one network: the leading axis of size 1 is the batch axis of torch.bmm
PA = {"pr": torch.cat([normal(1, 96, P), torch.zeros(1, 1, P)], 1) * 96 ** -.5,
      "W1": uniform(4 * P, 1, H, 4 * P), "b1": uniform(4 * P, 1, H),
      "Wi": normal(1, H, H) * H ** -.5, "Wr": normal(1, H, H) * .5 * H ** -.5, "b2": torch.zeros(1, H),
      "o": uniform(H, 1, 3, H, len(TARGET_WEIGHTS)), "c": uniform(H, 1, 3, len(TARGET_WEIGHTS))}
PA = {k: v.requires_grad_() for k, v in PA.items()}; EMA = {k: v.detach().clone() for k, v in PA.items()}
RATE = 2. ** -(torch.arange(H) % 4).float()
opt = torch.optim.Adam(PA.values(), lr=a.lr, eps=1e-8)
sch = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, total_steps=a.steps, pct_start=.1)


@torch.jit.script
def recurrent(d, R, g, n: float, top: float):                           # d (1, B, T, H), R (1, H, H)
    u = torch.zeros_like(d[:, :, 0]); h = u; o = []; R = R.transpose(1, 2)
    for x in d.unbind(2):
        u = u + g * (x + torch.bmm(h, R) - u); h = u.clamp(0., top)
        if n > 0.: h = h + ((h * n).round() / n - h).detach()
        o.append(h)
    return torch.stack(o, 2)


@torch.no_grad()
def hold(x, d):                                                         # a value is sent when it is d or more away from the last one sent
    s = torch.zeros_like(x[:, :, 0]); o = []
    for v in x.unbind(2): s = torch.where((v - s).abs() >= d, v, s); o.append(s)
    return torch.stack(o, 2)


def dead_band(x, on): return x + (hold(x.detach(), DEAD / LV - 1e-4) - x).detach() if on else x


def signal(x, lo, on):
    x = x.clamp(lo, TOP); return x + ((x * LV).round() / LV - x).detach() if on else x


def network(p, x, on):                                                  # x (1, B, T, 97) -> units (1, B, T, H)
    _, B, L, _ = x.shape; f = []; n = 2 * L
    for j, k in enumerate(KS):
        ker = 2. ** -k * (1 - 2. ** -k) ** torch.arange(L).float() if k else torch.eye(1, L)[0]
        spectrum = torch.fft.rfft(ker, n)[None, :, None]
        cut = torch.rand(1, B, 1, 97) < a.drop                          # dropout: one draw per window, channel and filter
        z = x * (~cut) / (1 - a.drop); mu = MU * (~cut) / (1 - a.drop)
        s = torch.einsum("kbtc,kcp->kbtp", z, p["pr"])
        s = torch.fft.irfft(torch.fft.rfft(s.flatten(0, 1), n, dim=1) * spectrum, n, dim=1)[:, :L].unflatten(0, (1, B))
        f.append((s - torch.einsum("kbtc,kcp->kbtp", mu, p["pr"]).reshape(1, -1, 1, P)) / SD[j])
    f = dead_band(signal(torch.cat(f, -1), -TOP, on), on)
    h = dead_band(signal(torch.einsum("kbtf,khf->kbth", f, p["W1"]) + p["b1"][:, None, None], 0., on), on)
    return recurrent(torch.einsum("kbtf,khf->kbth", h, p["Wi"]) + p["b2"][:, None, None], p["Wr"], RATE, LV if on else 0., TOP)


def power(x): return 2. ** x.log2().round()


GRID = {}


def rounded(k, w):
    """Projection: 4-bit integers times a power of two per sum. Matrices: 0 and three neighbouring powers of two, the
    unit chosen once, when the rounding starts."""
    if k == "pr":
        s = power(w.abs().amax(1, keepdim=True) / 7 + 1e-9); return (w / s).round().clamp(-7, 7) * s
    if k not in GRID:
        v = w[0].abs().flatten(); nz = v[v > 0]; best = None
        for q in (-2, -1, 0, 1, 2):
            s = power(nz.quantile(.98)) * 2. ** q; grid = torch.stack([s * 0, s, s / 2, s / 4])
            e = ((grid[(v[:, None] - grid).abs().argmin(-1)] - v) ** 2).sum().item()
            if best is None or e < best[0]: best = (e, grid)
        GRID[k] = best[1][None]
    grid = GRID[k].view(1, 1, 1, 4)
    return torch.gather(grid.expand(*w.shape, 4), -1, (w.abs()[..., None] - grid).abs().argmin(-1, keepdim=True))[..., 0] * w.sign()


MATRICES = ("pr", "W1", "Wi", "Wr"); MASK = {}; t0 = time.time()
for step in range(1, a.steps + 1):
    on = step >= int(.5 * a.steps); xs, zs, importance = [], [], []
    for d in D:
        starts = np.arange(0, d["n"] - T, 16); w = .5 ** ((d["n"] - T - starts) / (a.recency / a.E))
        i = torch.tensor(rng.choice(starts, BATCH, p=w / w.sum()) + rng.integers(0, 16, BATCH)).clamp(max=d["n"] - T)[:, None] + torch.arange(T)
        xs.append(d["X"][i]); zs.append(d["Z"][i])
        importance.append(d["importance"][i])
    x = torch.cat(xs); z = torch.cat(zs)[:, W:]
    keep = 1 - a.aug * torch.rand(1, 3 * BATCH, 1, 96)
    x = torch.cat([torch.binomial(x[None, ..., :96], keep.expand(-1, -1, T, -1)) / (1 - a.aug / 2), x[None, ..., 96:]], -1)
    p = {k: v + (rounded(k, v.detach()) - v).detach() if k in MATRICES else v for k, v in PA.items()} if on else PA
    h = network(p, x, on)[:, :, W:]; h = h * (torch.rand_like(h) >= a.drop) / (1 - a.drop)
    y = torch.einsum("ksbth,kshj->ksbtj", h.unflatten(1, (3, BATCH)), p["o"]) + p["c"][:, :, None, None]
    squared = (y.flatten(1, 2) - z).square()
    weighted = (squared * TARGET_WEIGHTS).sum(-1)
    if a.fast_emphasis:
        sample_weight = torch.cat(importance)[:, W:]
        weighted = weighted * (sample_weight / sample_weight.mean())
    L = 3 * weighted.mean((1, 2)) / TARGET_WEIGHTS.sum()
    opt.zero_grad(); L.sum().backward()
    with torch.no_grad():
        norm = sum((v.grad.flatten(1) ** 2).sum(1) for v in PA.values()).sqrt(); c = (1 / (norm + 1e-6)).clamp(max=1.); lr = opt.param_groups[0]["lr"]
        for v in PA.values(): v.grad.mul_(c.view([1] + [1] * (v.dim() - 1))); v.mul_(1 - lr * a.wd)
        opt.step(); sch.step()
        m = min(.998, step / (step + 10)); ramp = min(1., max(0., (step / a.steps - .2) / .5)); share = torch.tensor(a.sparse) * (1 - (1 - ramp) ** 3)  # float32, like the weights
        for k in PA: EMA[k].lerp_(PA[k], 1 - m)
        if share > 0:                                                   # the smallest weights go to zero, their share grows until step .7
            if (step % 20 == 0 or not MASK) and step <= .7 * a.steps + 20:
                for k in ("W1", "Wi", "Wr"):
                    f = PA[k].abs().flatten().sort()[0]; MASK[k] = (PA[k].abs() > f[max(int(share * len(f)), 1) - 1]).float()
            for k, v in MASK.items(): PA[k].mul_(v); EMA[k].mul_(v)
    if step % 100 == 0 or step == a.pilot: print(f"step {step} loss {L.item() / 3:.3f} ({time.time() - t0:.0f}s)", flush=True)
    if step == a.pilot: break
state = {k: (rounded(k, v) if k in MATRICES else v)[0].clone() for k, v in EMA.items() if k not in ("o", "c")}
torch.save(dict(state=state, args=dict(E=a.E, h=H, proj=P, sb=SB, sdx=SDX, kf=list(KS), seed=a.seed,
                                      fast_emphasis=a.fast_emphasis)), a.out)
print("saved", a.out)
