"""Fit one shared read-out of the four parts to the circuit's own signals, and round it to the circuit's codes.

Usage: fit_joint.py <data dir> <models dir>
Reads members.pt (two spiking networks), fb_net.npz (filter bank), mem_a.npz and mem_b.npz (memory networks) and writes
<models dir>/<session>/model.npz. Training and validation blocks only.

The features are the parts' integer signals after the leaky filters and the high-pass of the read-out, every fourth bin.
The fit is a weighted ridge regression: recent bins count more, and the penalty ties the taps of a unit together (after
the covariance penalty of Hyper Grey and KS^2). Rounding: every code starts at its nearest value and then moves, one at
a time, while the error of the fit including the penalty falls; steps finer than the largest weight needs are tried too,
with the largest codes clipped.
"""
import sys
from pathlib import Path

import numpy as np
import torch

import fbs_int as FI
from export import joint_network
from mem_model import SESSIONS
from snn_m2 import M2

K_SPIKE, K_UNIT = (3, 5), (0, 4, 7)                                     # leak shifts of the read-out integrators
S_UNIT, MEM_SHIFT, HP = np.array([0, 2, 4]), 1, 11                      # output shifts; units of the memory networks count double
BITS_SPIKE, BITS_BANK, BITS_MEM = 6, 5, 5                               # bits per read-out code
EVERY, CHUNK = 4, 4096                                                  # the fit uses every fourth bin


def bin_weights(nt, n):
    """Weights of the bins: they grow by exp(1.7) from the oldest to the newest of 12 windows (after KS^2)."""
    edges = [np.linspace(lo, hi, k + 1, dtype=int) for lo, hi, k in ((0, nt, 8), (nt, n, 4))]
    parts = [ab for e in edges for ab in zip(e[:-1], e[1:])]; size = np.array([b - a for a, b in parts], float)
    f = np.exp(1.7 * ((size.cumsum() - size / 2) / size.sum() - .5)); w = np.zeros(n)
    for (a, b), q in zip(parts, f): w[a:b] = q
    return w


def moments(spikes, units, V, nt, w):
    """X' diag(w) X of [features, vx, vy, 1]. Features: the spikes behind each leak of K_SPIKE, then the units behind each
    leak of K_UNIT; the train and the validation block are separate streams from reset."""
    block = lambda lo, hi: np.concatenate([spikes[lo:hi]] * len(K_SPIKE) + [units[lo:hi]] * len(K_UNIT), 1).astype(np.float64)
    gain = np.concatenate([np.full(x.shape[1], 2. ** -k) for x, ks in ((spikes, K_SPIKE), (units, K_UNIT)) for k in ks])
    N = len(gain); G = np.zeros((N + 3, N + 3)); keep, hp = 1 - gain, 2. ** -HP
    for lo, hi in ((0, nt), (nt, len(V))):
        y = np.zeros(N); low = np.zeros(N); B = np.empty((CHUNK, N + 3)); B[:, -1] = 1; q = np.empty(CHUNK); m = 0
        for t in range(lo, hi):
            if (t - lo) % CHUNK == 0: u = block(t, min(t + CHUNK, hi))
            y = y * keep + u[(t - lo) % CHUNK] * gain; o = y - low * hp; low += o
            if (t - lo) % EVERY == 0:
                B[m, :N] = o; B[m, N:N + 2] = V[t]; q[m] = w[t]; m += 1
                if m == CHUNK: G += (B * q[:, None]).T @ B; m = 0
        G += (B[:m] * q[:m, None]).T @ B[:m]
    return G


def ridge(G, groups, n):
    """groups: (kind, indices (taps, units)). Returns weights (features, 2) and the matrix of the penalised error."""
    N = len(G) - 3; W = G[-1, -1]; fm = G[:N, -1]; g = G[:N, :N] - np.outer(fm, fm / W); c = G[:N, N:N + 2] - np.outer(fm, G[-1, N:N + 2] / W)
    dg = g.diagonal().clip(1e-12); P = np.zeros_like(g); rel = 260000 / n
    for kind, ix in groups:
        strength = .3 * np.clip(rel, .5, 4) if kind == "spike" else .42 * np.clip(rel ** 3, .5, 4)
        for i, x in enumerate(ix):
            live = dg[x][dg[x] > 1e-9]; P[x, x] = strength * np.maximum(dg[x], .03 * np.median(live) if len(live) else 0) + 1e-9
            for j, y in enumerate(ix):
                if i != j: P[x, y] = strength * .97 * g[x, y]
    M = g + (P + P.T) / 2 + 1e-7 * dg.mean() * np.eye(N)
    return np.linalg.solve(M, c), M


def refine(M, b, step, lim):
    """Whole-number codes z, |z| <= lim, for the weights b in units of step: coordinate descent on (z - b)' M (z - b)."""
    A = M * step[:, None] * step[None]; want = b / step; z = np.rint(want).clip(-lim, lim); d = A.diagonal(); r = A @ (z - want)
    for sweep in range(60):
        moved = 0
        for i in np.random.default_rng(sweep).permutation(len(z)):
            v = np.clip(np.rint(z[i] - r[i] / d[i]), -lim[i], lim[i]); dz = v - z[i]
            if dz and dz * r[i] + .5 * dz * dz * d[i] < -1e-12 * d[i]: z[i] = v; r += A[i] * dz; moved += 1
        if not moved: break
    return z, float((z - want) @ A @ (z - want))


def product(a, b):
    """The exact integer product of a long table of small values with a weight matrix, in pieces to save memory."""
    return np.concatenate([FI.imm(a[i:i + 65536], b) for i in range(0, len(a), 65536)])


def spike_readout(raster, W2):
    """snn_m2.readout_only without the high-pass (it is applied once to the sum in the circuit). The checks make sure
    that no register can saturate, so that the order of the spikes inside a bin does not matter."""
    out = np.zeros((len(raster), 2), np.int64)
    for r, k in enumerate(K_SPIKE):
        up, dn = (product(raster, f(W2[r], 0)) for f in (np.maximum, np.minimum)); lim = 2 ** (12 + 3 + k) - 1
        for j in range(2):
            o = 0; y = np.empty(len(raster), np.int64)
            for t, (a, b) in enumerate(zip(up[:, j].tolist(), dn[:, j].tolist())):
                o -= o >> k; assert o + a <= lim and o + b >= -lim - 1; o += a + b; y[t] = o
            out[:, j] += y
    return out


def highpass(y):
    out = np.empty_like(y)
    for j in range(2):
        low = 0
        for t, v in enumerate(y[:, j].tolist()): v -= low >> HP; low += v; out[t, j] = v
    return out


def outputs(raster, units, W2, V, Q):
    """The integer outputs of the circuit. units: bank then memory networks, already shifted by MEM_SHIFT."""
    u = np.concatenate([product(units, V[j]) for j in range(3)], 1)         # the products first; FI.readout then only picks them
    stats = {}; y = FI.readout(u, np.eye(6, dtype=np.int64).reshape(6, 3, 2).transpose(1, 0, 2), S_UNIT, HP, stats); FI.check_widths(dict(drive=0, filt=0, a1=0, a2=0, **stats))
    return y + ((highpass(spike_readout(raster, W2)) << 2) >> Q)


def fit_session(raster, bank, mem, V, nt):
    """raster (T, 160) 0/1, bank (T, 48), mem: units of the two memory networks, V (T, 2), nt: bins of the train block."""
    n = len(V); bank = bank.astype(np.uint8); ns, nb = raster.shape[1], bank.shape[1]; units = np.concatenate([bank, *mem], 1); nu = units.shape[1]
    first = 2 * ns + np.arange(3)[:, None] * nu; widths = [nb] + [m.shape[1] for m in mem]; starts = np.cumsum([0] + widths[:-1])
    groups = [("spike", np.arange(2 * ns).reshape(2, ns))] + [("unit", first + a + np.arange(w)) for a, w in zip(starts, widths)]
    b, M = ridge(moments(raster, units, V, nt, bin_weights(nt, n)), groups, n)
    # a weight per code step 1 of the circuit: the filters above have gain 1, the circuit's integrators gain 2^k
    double = np.r_[np.zeros(nb), np.full(nu - nb, MEM_SHIFT)]
    to_code = np.concatenate([np.repeat(2. ** -np.array(K_SPIKE), ns), (2. ** (S_UNIT - np.array(K_UNIT))[:, None] * 2. ** -double).ravel()])
    f = b * to_code[:, None]; spike = np.arange(len(b)) < 2 * ns; is_bank = np.r_[np.zeros(2 * ns, bool), np.tile(np.arange(nu) < nb, 3)]
    top_s, top_u = np.abs(f[spike]).max(0), np.abs(f[~spike]).max(0)
    Q = np.rint(np.log2(top_u / top_s * 2047 / 127) + 2).clip(0, 15).astype(np.int64); gain = np.maximum(top_u / 127, top_s * 2. ** (Q - 2) / 2047)
    coarse = np.where(spike, 2 ** (12 - BITS_SPIKE), np.where(is_bank, 2 ** (8 - BITS_BANK), 2 ** (8 - BITS_MEM)))
    lim = np.where(spike, 2 ** (BITS_SPIKE - 1) - 1, np.where(is_bank, 2 ** (BITS_BANK - 1) - 1, 2 ** (BITS_MEM - 1) - 1)).astype(float)
    codes = np.empty(b.shape, np.int64)
    for j in range(2):
        best = None
        for m in (1., .8, .65, .5, .4, .3):
            unit = gain[j] * m * np.where(spike, 2. ** -(Q[j] - 2), 1.) / to_code * coarse; z, e = refine(M, b[:, j], unit, lim)
            if best is None or e < best[0]: best = (e, m, z)
        gain[j] *= best[1]; codes[:, j] = best[2] * coarse
    W2, Vc = codes[spike].reshape(2, ns, 2), codes[~spike].reshape(3, nu, 2)
    y = outputs(raster, np.concatenate([bank, *(m << MEM_SHIFT for m in mem)], 1), W2, Vc, Q)
    offset = V.mean(0) - y.mean(0) * gain
    return dict(W2=W2, V=Vc, Q=Q, a=gain, b=offset), y


def spiking_network(members):
    """The two members side by side on the circuit's weight grid (multiples of 8)."""
    ck = torch.load(members, weights_only=True, map_location="cpu")
    for k in ("w1", "wr"): ck["params"][k] = (ck["params"][k].clamp(-120, 120) / 8).round() * 8
    return joint_network(ck["params"], ck["k1"])


def rasters(W1, Wr, k1, B, events):
    return [M2(W1, Wr, B[i], np.zeros((2, len(Wr), 2)), k1, K_SPIKE, (0, 0), 256, 14, 0, 12).run(x, True)[2] for i, x in enumerate(events)]


def main():
    data, models = Path(sys.argv[1]), Path(sys.argv[2]); W1, Wr, k1, B = spiking_network(models / "members.pt"); events, speed, train = [], [], []
    for s in SESSIONS:
        with np.load(data / f"{s}.npz") as d:
            n = int(d["ind_val"][-1]) + 1; events.append(d["spikes"][:n] > 0); speed.append(d["vel"][:n].astype(np.float64)); train.append(int(d["ind_train"][-1]) + 1)
    # as in doublemlabs' fit: neurons that never fire and recurrent weights of one grid step are removed, then the network runs again
    idle = sum(r.sum(0) for r in rasters(W1, Wr, k1, B, events)) == 0
    Wr = np.where(np.abs(Wr) <= 8, 0, Wr); W1[:, idle] = 0; Wr[:, idle] = 0; Wr[idle] = 0; B[:, idle] = 0
    bank = np.load(models / "fb_net.npz"); mem = [np.load(models / f"mem_{x}.npz") for x in "ab"]
    for i, (s, raster) in enumerate(zip(SESSIONS, rasters(W1, Wr, k1, B, events))):
        stats = {}; h = FI.replay(events[i], bank["Win"][i], bank["W1"], bank["W2"], int(bank["TH"][i]), stats); FI.check_widths(stats)
        r, y = fit_session(raster.astype(np.uint8), h, [m[f"{s}__units"] for m in mem], speed[i], train[i])
        p = y * r["a"] + r["b"]; v = speed[i]; r2 = np.mean(1 - ((v - p) ** 2).sum(0) / ((v - v.mean(0)) ** 2).sum(0))
        (models / s).mkdir(exist_ok=True)
        np.savez(models / s / "model.npz", W1=W1.astype(np.int8), Wr=Wr.astype(np.int8), B=B[i].astype(np.int8), k1=k1, k2=K_SPIKE, s2=(0, 0),
                 hp=HP, v_bits=14, w_bits=12, **r)
        print(f"{s}: R2 of the circuit's integers on train and validation {r2:.4f}, shifts {r['Q']}", flush=True)


if __name__ == "__main__":
    main()
