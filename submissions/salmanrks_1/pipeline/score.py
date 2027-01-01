"""The decoder as the circuit computes it, from the trained networks and the generated numbers, on the test block:
python score.py <data_dir> [<folder with <session>/out.txt of a simulation>] [<bins>]: R2 per session, and the bins where the Verilog differs."""

import sys
import json
import numpy as np
import common as C
import generate as G


def one(k):
    s = C.SESSIONS[k]
    a, t = C.nets(f"{G.BASE}/models")
    d = np.load(f"{sys.argv[1]}/{s}.npz")
    i = d["ind_test"][: int(sys.argv[3]) if len(sys.argv) > 3 else None]
    f = json.load(open(G.BASE + "/submission.json"))["sessions"][s]["affine"]
    y = C.decode(d["spikes"][i], a, t, G.readouts(a, t, k)[0], k)
    r = C.r2(y * [f["x"][0], f["y"][0]] + [f["x"][1], f["y"][1]], d["vel"][i])
    o = np.loadtxt(f"{sys.argv[2]}/{s}/out.txt") if len(sys.argv) > 2 else None
    return r, "" if o is None else f"simulated bins {len(o)} different {int((o[:len(y), 1:3] != y[:len(o)]).any(1).sum())}"


if __name__ == "__main__":
    R = C.parallel(one, range(3), 3)
    for s, r in zip(C.SESSIONS, R):
        print(s, "R2 %.4f" % r[0], r[1])
    print("mean R2 %.4f" % np.mean([r[0] for r in R]))
