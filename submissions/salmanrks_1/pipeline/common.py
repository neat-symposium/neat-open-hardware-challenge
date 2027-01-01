"""Data, filters and the exact whole-number model of the circuit (rtl/fbn.v). NumPy only.
Front: 120 values x of 5 bits from filters on 96 read-in columns. Main part: two hidden layers behind x. Recurrent part: an input layer and
gated units behind the same x. One engine computes all layers, one unit after the other."""

import multiprocessing
import numpy as np

SESSIONS = ["indy_20160622_01", "indy_20160630_01", "indy_20170131_02"]
GF, YB = 3, 20  # fraction bits beyond the shift; output bits
S, RS = [20, 10, 6], [28, 20, 16]  # loaded per session: input spikes per run of the main part, per step of the recurrent part, which steps with a run
SM = [1, 0, 0]  # smoothing of the output, z += (y - z) >> SM
#   filters: one per block of read-in columns, all blocks of the same size
#   ("L", k) leak 2^-k; ("D", k) two of them in series; ("R", k, r) leak 2^-k with a rotation of 2^-r per bin, two outputs
K, FILTERS = 96, [("L", k) for k in range(2, 9)] + [("D", k) for k in range(2, 7)] + [("R", 5, 4), ("R", 6, 4), ("R", 6, 5), ("R", 7, 6)]
MIX = (0.6, 0.4)  # weight of the main part and of the recurrent part in the output
V1, V2 = 4, 5  # bits of the outputs of the main part's layers
half = lambda y, n: (y + ((1 << n) >> 1)) >> n  # y / 2^n, to the nearest whole number, n >= 0
SIG = np.round(32 / (1 + np.exp(np.arange(25) / 4))).astype(np.int64)  # 1 - sigmoid of i / 4, times 32
TANH = np.round(8 * np.tanh(np.arange(25) / 4)).astype(np.int64)  # tanh of i / 4, times 8
INV = np.round(256 / (8.5 + np.arange(8)) / 4).astype(np.int64)  # 1 / t with three bits behind the leading one: 8 .. 4


def kinds():
    """per filter output: kind (0 leak, 1 double leak, 2 and 3 the two outputs of a rotation), shift and block of read-in columns"""
    kd, k, g = [], [], []
    for i, f in enumerate(FILTERS):
        if f[0] == "R":
            kd += [2, 3]
            k += [f[1], f[2]]
            g += [i, i]
        else:
            kd.append(0 if f[0] == "L" else 1)
            k.append(f[1])
            g.append(i)
    return np.array(kd), np.array(k), np.array(g)


def mean(d, k):
    """the means of the filter outputs for session k: common to all sessions, or a|0, a|1, a|2"""
    return d["a"] if "a" in d else d[f"a|{k}"]


def front(X, P, g, a, k, S=S, RS=RS, low=-15, gain=None, hold=0):
    """x at every run of the main part on the spikes X of session k (runs, 120), the bins of the runs, which of them are steps of the recurrent part,
    and the ranges of the column sums and of the states. S, RS: pace; low: smallest x; gain: a factor per electrode, a new row every `hold` bins (training only)
    """
    kind, shift, block = kinds()
    F, B = len(kind), K // len(FILTERS)
    P, g, a = P.astype(np.int64), g.astype(np.int64).reshape(F, B), a.reshape(F, B)
    if gain is not None:
        PG = np.round(P[None] * gain[..., None] * 2**GF).astype(np.int64)
    up, dn = np.maximum(-g, 0), np.maximum(g, 0)
    l = np.where(kind == 3, np.roll(shift, 1), shift)[:, None].astype(np.int64)
    r = shift[np.flatnonzero(kind == 3)][:, None].astype(np.int64)
    one, two, re = np.flatnonzero(kind <= 1), np.flatnonzero(kind == 1), np.flatnonzero(kind == 2)
    im = re + 1
    s = np.zeros((F, B), np.int64)
    q = s.copy()
    x, bins, step = [], [], []
    n = b = 31  # input spikes since the last run, since the last step
    sums, states = [0, 0], np.zeros(F, np.int64)
    for t in range(len(X)):
        i = np.flatnonzero(X[t])
        n += len(i)
        b += len(i)
        if gain is None:
            u = P[i].sum(0)
            sums = min(sums[0], u.min()), max(sums[1], u.max())
            u = u << GF
        else:
            u = PG[t // hold][i].sum(0)
        u = u.reshape(-1, B)[block]
        s[one] += u[one] - (s[one] >> l[one])
        q[two] += (s[two] >> l[two]) - (q[two] >> l[two])
        z = s[re] + u[re] - (s[re] >> l[re])
        z -= s[im] >> r
        s[im] += (z >> r) - (s[im] >> l[re])
        s[re] = z
        states = np.maximum(states, np.maximum(abs(s).max(1), abs(q).max(1)))
        if n >= S[k]:
            n = 0
            st = b >= RS[k]
            if st:
                b = 0
            z = s.copy()
            z[two] = q[two]
            bins.append(t)
            step.append(st)
            x.append(np.clip((((z << up) >> dn) + 4 >> 3) - a, low, 15).ravel())
    return np.array(x), np.array(bins), np.array(step), sums, states


def main(d, x, lim=None):
    """outputs of the second hidden layer for every row of x"""
    A = x @ d["w1"]
    v = np.clip(half(A + d["B1"], d["s1"]), 0, 2**V1 - 1)
    B = v @ d["w2"]
    if lim is not None:
        lim += [A, B]
    return np.clip(half(B + d["B2"], d["s2"]), 0, 2**V2 - 1)


def layer(d, x):
    """the input layer of the recurrent part: v (0 .. 15) for every row of x"""
    return np.clip(half(np.clip(x, -15, 15) @ d["wi"] + d["bi"], d["si"]), 0, 15).astype(np.int8)


def gru(d, x, lim=None):
    """the recurrent part step by step -> 2 v + q of the units"""
    wi, bi, si, w, sw, r, sr, B = (d[n].astype(np.int64) for n in ("wi", "bi", "si", "w", "sw", "r", "sr", "B"))
    H = len(w)
    q = np.zeros(H, np.int64)
    h = q.copy()
    o = np.empty((len(x), H), np.int64)
    X = x @ wi
    V = np.clip(half(X + bi, si), 0, 15)
    tab = lambda T, y: T[np.minimum(half(abs(y), 3), 24)]
    sig = lambda y: np.where(y < 0, tab(SIG, y), 32 - tab(SIG, y))
    A = V @ w
    L = np.zeros((2, 2), np.int64)
    for j, v in enumerate(V):
        t = int(v.sum()) + 6
        k = t.bit_length() - 1
        m = int(INV[(t << 3 >> k) - 8])
        U = np.maximum(q, -7) @ r
        P = half((A[j] * m) << 4, sw + k - 5) + B
        R = half(U, sr)  # in 1/32
        if lim is not None:
            L = np.stack([np.minimum(L[0], [U.min(), P.min()]), np.maximum(L[1], [U.max(), P.max()])])
        g = sig(P[: 2 * H] + R[: 2 * H])
        y = P[2 * H :] + half(R[2 * H :] * g[:H], 5)
        c = 32 * np.sign(y) * tab(TANH, y)
        h = np.clip(c + half((h - c) * g[H:], 5), -256, 239)
        q = half(h, 5)
        o[j] = 2 * v + q
    if lim is not None:
        lim += [X, A, L[:, 0], L[:, 1]]
    return o


def nets(d):
    """the trained networks in the folder d: main part, list of the recurrent parts"""
    import os

    return np.load(f"{d}/a.npz"), [np.load(f"{d}/{n}.npz") for n in ("t", "t2", "t3") if os.path.exists(f"{d}/{n}.npz")]


def decode(X, a, T, O, k):
    """output of the circuit in every bin of the spikes X, with the whole-number read-outs O of all parts"""
    x, b, s, _, _ = front(X, a[f"P|{k}"], a["g"], mean(a, k), k)
    y = 4 * main(a, x) @ O[0]
    n = np.cumsum(s) - 1
    r = sum(gru(t, x[s]) @ o for t, o in zip(T, O[1:]))
    y = y + np.where(n[:, None] >= 0, r[np.maximum(n, 0)], 0)
    out = np.zeros((len(X), 2), np.int64)
    out[b[0] :] = np.repeat(y, np.diff(np.append(b, len(X))), 0)
    return smooth(out, SM[k])


def smooth(y, k):
    """the summed output after the smoothing, times 2^k"""
    if k == 0:
        return y
    z = np.empty_like(y)
    a = np.zeros(y.shape[1], y.dtype)
    for t in range(len(y)):
        a = a - (a >> k) + y[t]
        z[t] = a
    return z


def parallel(f, jobs, n):
    """[f(j) for j in jobs] in n processes. Not a multiprocessing.Pool: that needs /dev/shm, which the sandbox of the evaluation does not give"""
    fork = multiprocessing.get_context("fork")
    workers = []
    for i in range(n):
        r, w = fork.Pipe(duplex=False)
        p = fork.Process(target=lambda: w.send([f(j) for j in jobs[i::n]]))
        p.start()
        w.close()
        workers.append((p, r))
    out = [None] * len(jobs)
    for i, (p, r) in enumerate(workers):
        out[i::n] = r.recv()  # an EOFError here: the worker failed, its message is above
        p.join()
    return out


def load(data_dir, s):
    """spikes and velocities of the training and validation blocks, one after the other; the test block is never read"""
    z = np.load(f"{data_dir}/{s}.npz")
    i = np.concatenate([z["ind_train"], z["ind_val"]])
    return z["spikes"][i], z["vel"][i].astype(np.float32)


def r2(p, y):
    return float(np.mean(1 - ((y - p) ** 2).sum(0) / (len(y) * y.var(0))))
