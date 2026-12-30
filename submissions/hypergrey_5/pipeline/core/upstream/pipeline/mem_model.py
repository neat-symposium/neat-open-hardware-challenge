"""Integer model of a memory network (rtl/neat_mem.v), step by step as the circuit computes it (numpy, int64 only).

Per bin:   acc[c] += Win[ch][c] for every event and Win[96][c] for the tick; act += events.
           A step comes when act >= th; then act -= th.
Per step:  Z_k += (acc << FR) - (Z_k >> k), S_k = Z_k >> k, for the filters k of KS; acc = 0
           F  = clamp((S_k + off) >> m, -top, top)                 off, m: constants per feature
           h1 = clamp((F @ W1 + B1) >> m1, 0, top)
           a  = ((h1 @ Wi) << si) + ((h @ Wr) << sr) + B2          h: the output of the step before
           U += a - (U >> k), h = clamp(((U >> k) + round) >> m2, 0, top)       k = 0..3, fixed per unit
Dead-band: a feature or a unit of layer 1 is sent only when it moved at least two steps from the value last sent.
"""
import numpy as np

SESSIONS = ["indy_20160622_01", "indy_20160630_01", "indy_20170131_02"]
FR = 3                                                                  # fraction bits of the filters
SHIFT = {0: 1, 1: 1, 2: 1, 3: 0, 4: 0, 5: -1, 6: -1, 7: -2}             # scale of the features of a filter, as in training
DB = (2, 2, 1)                                                          # dead-band of features, layer 1, memory units


def exponent(x):
    e = np.log2(x); r = np.rint(e).astype(int)
    assert np.allclose(e, r, atol=1e-4), x
    return r


def power_of_two_codes(w):
    """Rounded float weights -> integers in {0, +-1, +-2, +-4} and the exponent of their unit."""
    top = exponent(np.abs(w).max()); q = np.rint(w / 2.0 ** (top - 2)).astype(np.int64)
    assert np.isin(np.abs(q), (0, 1, 2, 4)).all() and np.allclose(q * 2.0 ** (top - 2), w, atol=1e-6)
    return q, int(top - 2)


def pace(X, th):
    """X (T, 96) binary spikes -> (steps, 97): events per channel and bins since the last step; and the bin of each step."""
    c = 0; e = []
    for t, v in enumerate(X.sum(1).tolist()):
        c += v
        if c >= th: c -= th; e.append(t)
    e = np.array(e, dtype=np.int64)
    C = np.concatenate([np.zeros((1, 96), np.int32), X.cumsum(0, dtype=np.int32)])[np.r_[0, e + 1]]
    return np.c_[np.diff(C, axis=0), np.diff(np.r_[-1, e])].astype(np.int64), e


def threshold(E, X):
    """Events per step of a session: E times the mean number of events per bin on train and validation."""
    return int(round(E * X.sum(1).mean()))


def convert(state, args, mean_input):
    """The trained network -> its integers. mean_input: the mean of the 97 inputs per step over the three sessions."""
    sd = {k: np.asarray(v, dtype=np.float64) for k, v in state.items()}
    KS = tuple(args["kf"]); ls = args["sb"] - 2; top = 2 ** args["sb"] - 1; P, H = args["proj"], args["h"]
    pr = sd["pr"]; unit = np.zeros(P, int); Win = np.zeros((97, P), np.int64)
    for c in range(P):                                                  # the largest unit that holds the weights exactly
        for e in range(4, -20, -1):
            q = pr[:, c] / 2.0 ** e
            if np.allclose(q, np.rint(q), atol=1e-4): break
        unit[c] = e; Win[:, c] = np.rint(q)
    assert np.abs(Win).max() <= 7
    off = np.zeros((len(KS), P), np.int64); m = np.zeros((len(KS), P), int); mean = mean_input @ Win
    for j, k in enumerate(KS):
        for c in range(P):
            g = unit[c] + 1 - SHIFT[k] - int(exponent(np.array(args["sdx"]))) + ls - FR
            assert g <= 0
            m[j, c] = -g; off[j, c] = np.rint(-mean[c] * 2 ** FR + 2.0 ** (m[j, c] - 1))
    W1, e1 = power_of_two_codes(sd["W1"].T); Wi, ei = power_of_two_codes(sd["Wi"].T); Wr, er = power_of_two_codes(sd["Wr"].T)
    m1 = -e1; lo = min(ei, er); m2 = -lo
    assert m1 >= 1 and m2 >= 1
    B1 = np.rint(sd["b1"] * 2.0 ** (ls + m1) + 2.0 ** (m1 - 1)).astype(np.int64)
    B2 = np.rint(sd["b2"] * 2.0 ** (ls + m2)).astype(np.int64)
    return dict(E=float(args["E"]), KS=np.array(KS), top=top, Win=Win, off=off, m=m, W1=W1, B1=B1, m1=m1, Wi=Wi, Wr=Wr,
                si=ei - lo, sr=er - lo, B2=B2, m2=m2, k=np.arange(H) % 4, H=H, P=P)


def band(x, d):
    if d < 2: return x
    o = np.empty_like(x); s = np.zeros(x.shape[1], np.int64)
    for t in range(len(x)): s = np.where(np.abs(x[t] - s) >= d, x[t], s); o[t] = s
    return o


def replay(q, A, stats=None):
    """A (steps, 97) from pace -> h (steps, H), from reset. stats: receives the largest register values."""
    d = A @ q["Win"]; T = len(d); top = int(q["top"]); F = []; filt = 0
    for j, k in enumerate(q["KS"].tolist()):
        z = np.zeros(d.shape[1], np.int64); o = np.empty_like(d)
        for t in range(T):
            z += (d[t] << FR) - (z >> k); o[t] = z >> k
        filt = max(filt, int(np.abs(o).max(initial=0))); F.append(np.clip((o + q["off"][j]) >> q["m"][j], -top, top))
    F = band(np.concatenate(F, 1), DB[0]); a1 = F @ q["W1"]
    h1 = band(np.clip((a1 + q["B1"]) >> int(q["m1"]), 0, top), DB[1])
    ff = (h1 @ q["Wi"]) << int(q["si"]); ai = ff + q["B2"]; Wr = q["Wr"] << int(q["sr"]); k = q["k"]; m2 = int(q["m2"]); r = 1 << (m2 - 1)
    U = np.zeros(int(q["H"]), np.int64); h = np.zeros_like(U); out = np.empty((T, len(U)), np.int64); Um = 0
    for t in range(T):
        U += ai[t] + h @ Wr - (U >> k); h = np.clip(((U >> k) + r) >> m2, 0, top); out[t] = h; Um = max(Um, int(np.abs(U).max()))
    if stats is not None and T:
        before = np.r_[np.zeros((1, len(U)), np.int64), out[:-1]]       # the circuit's sum holds either the old or the new units
        a = max(int(np.abs(ff + x @ Wr).max()) for x in (before, out))
        for n, v in dict(drive=int(np.abs(d).max()), filt=filt, a1=int(np.abs(a1).max()), a=a, U=Um).items(): stats[n] = max(stats.get(n, 0), v)
    return out


def per_bin(h, e, n):
    """The units in every one of n bins: those of the last step, zeros before the first one."""
    ix = np.searchsorted(e, np.arange(n), side="right") - 1
    return np.where(ix[:, None] >= 0, h[ix.clip(0)], 0).astype(np.uint8)
