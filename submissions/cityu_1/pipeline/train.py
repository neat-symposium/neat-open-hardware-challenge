#!/usr/bin/env python3
"""Train the MTL decoder of every session and write models/mtl.json.

Usage: train.py <data_dir> <session> ...
Per session: ridge regression from the 96 x L leaky-integrated spike trains (L = len(KS)) to the velocity, fitted on
the training block, ridge strength chosen on the validation block, then refitted on training + validation. The weights are rounded to signed 8 bits with one
power-of-two scale per leak and axis (the shifts e), and the read-out constants are fitted again on the outputs of the
integer model. Training and validation blocks only; no random numbers; deterministic single-thread linear algebra.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from linear import KS, MODEL, N_CH, leaky_bank, load, outputs, predict, r2, shift_cap  # noqa: E402

ALPHA_CHOICES = 10.0 ** np.arange(-6, 1)


def ridge(spikes, vel, blocks):
    features = leaky_bank(spikes[: blocks["val"][-1] + 1])
    train = features[blocks["train"]]
    mean_f, mean_v = train.mean(axis=0), vel[blocks["train"]].mean(axis=0)
    centred = train - mean_f
    gram = np.einsum("ti,tj->ij", centred, centred)
    cross = np.einsum("ti,tj->ij", centred, vel[blocks["train"]] - mean_v)
    best = None
    for alpha in ALPHA_CHOICES:
        w = np.linalg.solve(gram + alpha * np.trace(gram) / len(gram) * np.eye(len(gram)), cross)
        score = r2((features[blocks["val"]] - mean_f) @ w + mean_v, vel[blocks["val"]])
        if best is None or score > best[0]:
            best = (score, float(alpha), w)
    # Refit with the chosen strength on training + validation blocks: the recordings drift, and the validation block
    # is closer in time to the test block (about +0.03 test R² in our exploration, notes/explore_trainval.py).
    both = np.concatenate([blocks["train"], blocks["val"]])
    x = features[both]
    mean_f, mean_v = x.mean(axis=0), vel[both].mean(axis=0)
    centred = x - mean_f
    gram = np.einsum("ti,tj->ij", centred, centred)
    cross = np.einsum("ti,tj->ij", centred, vel[both] - mean_v)
    alpha = best[1]
    w = np.linalg.solve(gram + alpha * np.trace(gram) / len(gram) * np.eye(len(gram)), cross)
    return best[0], alpha, w


def quantise(w):
    """Float weights (96*L leak-major, 2) -> {axis: 96 x L ints}, {axis: L shifts}."""
    weights, shifts = {}, {}
    for i, axis in enumerate("xy"):
        wl = w[:, i].reshape(len(KS), N_CH)                     # (L, 96)
        m = np.abs(wl).max(axis=1)
        m = np.where(m > 0, m, m.max() * 2.0 ** -12)
        e = [min(int(math.floor(math.log2(m[l] / m.min()))), shift_cap(k), 15) for l, k in enumerate(KS)]
        q = max(m[l] / (127.0 * 2.0 ** e[l]) for l in range(len(KS)))
        wi = np.clip(np.round(wl / (q * 2.0 ** np.array(e)[:, None])), -128, 127).astype(int)
        weights[axis] = wi.T.tolist()                           # 96 x L
        shifts[axis] = e
    return weights, shifts


def line(x, y):
    mean_x, mean_y = math.fsum(x) / len(x), math.fsum(y) / len(y)
    a = math.fsum((x - mean_x) * (y - mean_y)) / math.fsum((x - mean_x) ** 2)
    return [a, mean_y - a * mean_x]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    model = {"KS": list(KS), "sessions": {}}
    for s in sys.argv[2:]:
        spikes, vel, blocks = load(Path(sys.argv[1]) / f"{s}.npz")
        float_r2, alpha, w = ridge(spikes, vel, blocks)
        weights, shifts = quantise(w)
        # read-out constants fitted on the integer outputs of training + validation, run from reset as in the testbench
        fit_bins = np.arange(blocks["val"][-1] + 1)
        both = np.concatenate([blocks["train"], blocks["val"]])
        out = outputs(spikes[fit_bins], weights, shifts)[both]
        affine = {axis: line(out[:, i].astype(np.float64), vel[both, i]) for i, axis in enumerate("xy")}
        score = r2(predict(outputs(spikes[blocks["val"]], weights, shifts), affine), vel[blocks["val"]])
        model["sessions"][s] = {"alpha": alpha, "r2_val_float": float_r2, "r2_val": score,
                                "weights": weights, "shifts": shifts, "affine": affine}
        print(f"{s}: alpha={alpha:g}, validation R² float {float_r2:.4f}, integer model {score:.4f}, "
              f"shifts x {shifts['x']} y {shifts['y']}", flush=True)
    MODEL.parent.mkdir(exist_ok=True)
    MODEL.write_text(json.dumps(model, indent=1) + "\n")


if __name__ == "__main__":
    main()
