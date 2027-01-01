"""python order.py <data_dir>: puts the units of every layer into the order in which the fewest product lines of the big adder change from one unit to the
next, because the circuit computes one unit after the other. The output stays exactly the same; only the power changes. The changes are counted on 1,500 bins
of the training block of every session. Writes models/{a,t,ro}.npz anew. NumPy only."""
import os, sys, numpy as np
import common as C
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS, TRIES = (1, 101), 400000                     # of the search
WEIGHTS = [0, 1, -1, 2, -2, 4, -4]
ONES = np.array([bin(i).count("1") for i in range(1 << 16)], np.int8)


def toggles(v):
    """the inputs v (runs, inputs) of a layer -> lines that change on average at every input between two weights of the list: (inputs, 7, 7)"""
    def lines(w):                                   # the product on the 8 lines of the positive or of the negative tree
        m = abs(v) * abs(w)
        return np.where(v * w > 0, m, m << 8)
    c = [lines(w) for w in WEIGHTS]
    return np.stack([np.stack([ONES[a ^ b].mean(0) for b in c], -1) for a in c], -2)


def between(e, A, B):
    """lines that change from every unit of A to every unit of B (units, inputs)"""
    place = np.vectorize(WEIGHTS.index)
    A, B, r = place(A.astype(int)), place(B.astype(int)), np.arange(A.shape[1])
    return np.stack([e[r, a[None], B].sum(1) for a in A])


def search(job):
    """a short way through all units: nearest unit first, then simulated annealing (turning a piece around, moving up to three units)"""
    M, first, last, seed = job
    n, rng = len(M), np.random.default_rng(seed)
    o = [int(np.argmin(first))]
    left = set(range(n)) - set(o)
    while left:
        o.append(min(left, key=lambda q: M[o[-1], q]))
        left.remove(o[-1])
    cost = lambda o: first[o[0]] + M[o[:-1], o[1:]].sum() + last[o[-1]]
    o = np.array(o)
    c = cost(o)
    for i in range(TRIES):
        a, b = sorted(rng.integers(0, n, 2))
        if a == b: continue
        q = o.copy()
        if rng.random() < .5: q[a:b + 1] = q[a:b + 1][::-1]
        else:
            l = rng.integers(1, 4)
            piece = q[a:a + l].copy()
            r = np.delete(q, np.s_[a:a + l])
            q = np.insert(r, rng.integers(0, len(r) + 1), piece)
        z = cost(q)
        if z < c or rng.random() < np.exp((c - z) / (3. * (1 - i / TRIES) + 1e-9)): o, c = q, z
    return o, c


def layer(parts):
    """the job of a layer without its seed. parts: (toggles, weights of the units at the start, weights at the end) of the passes over the layer"""
    M = first = last = 0
    for e, A, B in parts:
        zero = np.zeros((1, A.shape[1]))
        M = M + between(e, A, B)
        first = first + between(e, zero, B)[0]
        last = last + between(e, A, zero)[:, 0]
    return M, first, last


if __name__ == "__main__":
    a, t, ro = (dict(np.load(f"{BASE}/models/{n}.npz")) for n in ("a", "t", "ro"))
    H, H2 = len(t["w"]), a["w2"].shape[1]
    runs, steps = [], []
    for k, s in enumerate(C.SESSIONS):
        x, _, st, _, _ = C.front(C.load(sys.argv[1], s)[0][5000:6500], a[f"P|{k}"], a["g"], C.mean(a, k), k)
        runs.append(x[5:])
        steps.append(x[5:][st[5:]])
    x, xs = np.concatenate(runs), np.concatenate(steps)
    ex = toggles(x)
    e1 = toggles(np.clip(C.half(x @ a["w1"] + a["B1"], a["s1"]), 0, 15))
    ev = toggles(np.clip(C.half(xs @ t["wi"] + t["bi"], t["si"]), 0, 15))
    w1, w2, wi, wr, wc = a["w1"].T, a["w2"].T, t["wi"].T, t["w"][:, :H].T, t["w"][:, 2 * H:].T
    # the counter gives the numbers of the units in Gray code, with a gap in the layers of 160 and of 96 units
    gray = lambda n: np.arange(n) ^ (np.arange(n) >> 1)
    g = gray(160)
    n1 = np.where(g >= 128, g - 64, g)
    g = gray(128)
    g = g[(g < 64) | (g >= 96)]
    nh = np.where(g >= 96, g - 32, g)
    numbers = [n1, gray(64), nh]
    layers = [layer([(ex, w1, w1)]), layer([(e1, w2, w2)]), layer([(ex, wi, wi), (ev, wc, wr)])]      # the gates and the candidate of a unit take turns
    found = C.parallel(search, [(*l, s) for l in layers for s in SEEDS], min(6, os.cpu_count()))
    P = []
    for i, u in enumerate(numbers):
        o, c = min(found[i * len(SEEDS):(i + 1) * len(SEEDS)], key=lambda q: q[1])
        print("changing lines of layer", i, round(c), flush=True)
        q = np.empty(len(u), int)
        q[u] = o
        P.append(q)
    P1, P2, PH = P                                  # unit P[u] gets the number u
    P3 = np.concatenate([PH + i * H for i in range(3)])
    a.update(w1=a["w1"][:, P1], B1=a["B1"][P1], s1=a["s1"][P1], w2=a["w2"][P1][:, P2], B2=a["B2"][P2], s2=a["s2"][P2])
    t.update(wi=t["wi"][:, PH], si=t["si"][PH], bi=t["bi"][PH], w=t["w"][PH][:, P3], r=t["r"][PH][:, P3], sw=t["sw"][P3], sr=t["sr"][P3], B=t["B"][P3], O=t["O"][:, PH])
    for k in range(3):
        a[f"O|{k}"] = a[f"O|{k}"][P2]
        o = ro[f"O|{k}"]
        ro[f"O|{k}"] = np.concatenate([o[:H2][P2], o[H2:][PH]])
    for n, d in (("a", a), ("t", t), ("ro", ro)): np.savez(f"{BASE}/models/{n}.npz", **d)
