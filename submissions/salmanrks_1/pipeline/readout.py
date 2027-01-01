"""python readout.py <data_dir>: models/{main,recurrent}.npz -> models/{a,t,ro}.npz, everything that generate.py needs. NumPy only.
1. The output is the sum of both parts with the weights MIX (common.py), widened by GAIN around its mean.
2. The read-outs become whole numbers of 5 bits with one scale per axis. Every weight is rounded so that the output of the circuit stays as close as
   possible to the output with exact weights, given how the units vary together. A second pass prefers whole numbers whose bits are equal in all
   sessions, because the circuit wires such bits instead of storing them.
3. The offsets make the mean error zero.
4. The largest and smallest value of every sum gives the widths of the words.
All of this is measured on the training and validation blocks, at the pace S of the fit below. The test block is never read."""
import sys, os, numpy as np
import common as C
GAIN = [[1.05, 1.09], [1.07, 1.], [1., 1.]]         # a setting per session and axis, chosen on the validation block with networks trained without it
S, RS = [24, 6, 6], [24, 20, 16]                    # pace of the fit; the circuit runs at the one in common.py
PRICE = 2e-6                                        # of a stored bit, as a share of the output
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def one(k):
    """session k: whole numbers (units of both parts, axis), scale per axis, exact read-outs, covariance and mean of the units, mean velocity, ranges"""
    a, t = (dict(np.load(f"{BASE}/models/{n}.npz")) for n in ("main", "recurrent"))
    X, Y = C.load(sys.argv[1], C.SESSIONS[k])
    x, b, s, sums, states = C.front(X, a[f"P|{k}"], a["g"], C.mean(a, k), k, S, RS)
    lm, lr = [], []
    n = np.cumsum(s) - 1
    w = np.diff(np.append(b, len(X))).astype(float)         # bins that a run's output is held
    w /= w.sum()
    F = np.concatenate([4 * C.main(a, x, lm), C.gru(t, x[s], lr)[n]], 1).astype(np.float32)
    mu = w @ F
    G = (F - mu).T @ ((F - mu) * w[:, None])
    t["O"][k] *= np.array(GAIN[k])
    O = np.concatenate([a[f"O|{k}"] * np.array(GAIN[k]) * C.MIX[0] / 4, t["O"][k] * C.MIX[1]])
    R, scale, d = np.zeros(O.shape, np.int64), np.zeros(2), np.diag(G)
    for i in range(2):
        o, best = O[:, i], None
        for q in np.arange(1, .45, -.05):                   # a smaller scale limits the few largest weights and makes all others finer
            sc = abs(o).max() / 15 * q
            r = np.clip(np.round(o / sc), -15, 15)
            e = G @ (o - sc * r)
            moved = True
            while moved:
                moved = False
                for u in np.argsort(-d, kind="stable"):
                    v = np.clip(np.round(r[u] + e[u] / (sc * d[u])), -15, 15) if d[u] > 0 else 0
                    if v != r[u]:
                        e -= G[:, u] * sc * (v - r[u])
                        r[u] = v
                        moved = True
            z = G @ r
            f = (o @ z) / (r @ z)
            er = (o - f * r) @ G @ (o - f * r) / (o @ G @ o)
            if best is None or er < best[0]: best = er, f, r
        R[:, i], scale[i] = best[2], best[1]
        print(C.SESSIONS[k], "axis", i, "share of the output changed by rounding %.1e" % best[0], flush=True)
    lim = np.array([sums] + [(v.min(), v.max()) for v in lm + lr[:2]] + lr[2:])
    return R, scale, O, G, mu, Y.astype(np.float64).mean(0), lim, states


def equal(r, i):
    """axis i of the three sessions together: numbers near the best ones with more equal bits"""
    R, scale, O, G = ([x[j] for x in r] for j in range(4))
    w = [scale[k][i] ** 2 / (O[k][:, i] @ G[k] @ O[k][:, i]) for k in range(3)]
    e = [G[k] @ (O[k][:, i] / scale[k][i] - R[k][:, i]) for k in range(3)]
    D = np.stack(np.meshgrid(*[np.arange(-3, 4)] * 3, indexing="ij"), -1).reshape(-1, 3)
    for _ in range(8):
        for u in range(len(R[0])):
            v = np.array([R[k][u, i] for k in range(3)]) + D
            b = v[..., None] >> np.arange(5) & 1
            stored = (b != b[:, :1]).any(1).sum(1)
            c = sum(w[k] * (D[:, k] ** 2 * G[k][u, u] - 2 * D[:, k] * e[k][u]) for k in range(3)) + PRICE * stored
            c[(abs(v) > 15).any(1)] = 1e9
            j = np.argmin(c)
            for k in range(3):
                if D[j, k]:
                    e[k] -= G[k][:, u] * D[j, k]
                    R[k][u, i] += D[j, k]
    for k in range(3):
        o, z = O[k][:, i], G[k] @ R[k][:, i]
        scale[k][i] = (o @ z) / (R[k][:, i] @ z)
        d = o - scale[k][i] * R[k][:, i]
        print(C.SESSIONS[k], "axis", i, "with equal bits %.1e" % (d @ G[k] @ d / (o @ G[k] @ o)))


if __name__ == "__main__":
    r = C.parallel(one, range(3), 3)
    for i in range(2): equal(r, i)
    b = np.stack([x[0] for x in r])[..., None] >> np.arange(5) & 1
    print("stored bits of the read-outs", int((b != b[0]).any(0).sum()), "of", b[0].size)
    ro = {}
    for k, (R, scale, O, G, mu, vel, lim, states) in enumerate(r): ro.update({f"O|{k}": R, f"scale|{k}": scale, f"off|{k}": vel - mu @ (R * scale)})
    lim = np.stack([x[6] for x in r])
    a, t = (dict(np.load(f"{BASE}/models/{n}.npz")) for n in ("main", "recurrent"))
    a.update(range=np.stack([lim[..., 0].min(0), lim[..., 1].max(0)]), state=np.max([x[7] for x in r], 0))
    for n, d in (("a", a), ("t", t), ("ro", ro)): np.savez(f"{BASE}/models/{n}.npz", **d)
