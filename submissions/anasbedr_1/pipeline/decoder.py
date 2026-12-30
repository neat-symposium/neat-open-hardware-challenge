"""TwinTrace, deterministic dual-filter regression for binned neural events."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "fit.json"
SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")
PAIRS = ((3, 4), (4, 4), (4, 5), (5, 5), (5, 6), (3, 5))
RIDGES = (0.0001, 0.001, 0.01, 0.1, 1.0)


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False, sort_keys=True) + "\n")
    tmp.replace(path)


def design(spikes, kf, ks):
    """Continuous surrogate with the same unit delay as the RTL, reset at block start."""
    fs, ss = 2.0**-kf, 2.0**-ks
    f, s, z = np.zeros((3, 96))
    x = np.empty((len(spikes), 192))
    for i, row in enumerate(spikes):
        z = (1-ss)*z + ss*s
        s = (1-ss)*s + row
        f = (1-fs)*f + row
        x[i, :96], x[i, 96:] = f, z
    return x


def integer(spikes, w, kf, ks):
    """Exact integer prediction for a matrix of coefficient columns."""
    x = np.asarray(spikes, dtype=np.int32)
    a = x @ np.asarray(w[:96], dtype=np.int32)
    b = x @ np.asarray(w[96:], dtype=np.int32)
    result = np.empty_like(a, dtype=np.int64)
    for j in range(a.shape[1]):
        f = s = z = 0
        col = []
        for u, v in zip(a[:, j].tolist(), b[:, j].tolist()):
            f += u - (f >> kf)
            z += s - (z >> ks)
            s += v - (s >> ks)
            col.append(f + (z >> ks))
        result[:, j] = col
    return result


def fit(train, valid, pair):
    sp, y = train
    sv, target = valid
    x = design(sp, *pair)
    xv = design(sv, *pair)
    center = x.mean(0)
    x -= center
    xv -= center
    # Equalize the two banks' mean feature energy before regularization.
    scale = np.repeat(np.sqrt(np.mean((x*x).reshape(-1, 2, 96), axis=(0, 2))), 96)
    scale = np.maximum(scale, 1e-10)
    x /= scale
    xv /= scale
    gram = x.T @ x
    cross = x.T @ (y-y.mean(0))
    unit = max(1e-12, float(gram.trace()/192))
    weights, errors = [], []
    for lam in RIDGES:
        w = np.linalg.solve(gram + lam*unit*np.eye(192), cross)
        errors.append(np.mean((xv @ w + y.mean(0) - target)**2, axis=0))
        weights.append(w / scale[:, None])
    indices = np.argmin(errors, axis=0)
    w = np.column_stack([weights[i][:, j] for j, i in enumerate(indices)])
    # Compare full range with mild clipping. Both paths must share a scale per axis.
    peak = np.maximum(1e-14, np.max(np.abs(w), axis=0))
    levels = (1.0, 0.90, 0.75)
    qi = np.hstack([np.clip(np.rint(w*127/(peak*r)), -127, 127) for r in levels]).astype(int)
    out = integer(sp, qi, *pair).astype(float)
    val = integer(sv, qi, *pair).astype(float)
    dc = out.mean(0)
    out -= dc
    gain = np.sum(out*np.tile(y-y.mean(0), len(levels)), axis=0) / np.maximum(1e-20, (out*out).sum(0))
    bias = np.tile(y.mean(0), len(levels)) - dc*gain
    err = (val*gain+bias-np.tile(target, len(levels)))**2
    cols = 2*np.argmin(err.mean(0).reshape(-1, 2), axis=0)+np.arange(2)
    score = 1-err[:, cols].mean(0)/target.var(0)
    return dict(weights=qi[:, cols].tolist(), affine={a:[float(gain[c]),float(bias[c])]
                for a,c in zip("xy", cols)}, validation=float(score.mean()),
                alpha=[RIDGES[i] for i in indices], clip=[levels[c//2] for c in cols])


def train(folder):
    grid = {p:{} for p in PAIRS}
    for name in SESSIONS:
        with np.load(Path(folder)/(name+".npz")) as data:
            sp, y = data["spikes"], data["vel"]
            blocks = []
            for block in ("train", "val"):
                idx = data["ind_"+block]
                if not len(idx) or not np.all(np.diff(idx)==1) or not np.isfinite(y[idx]).all():
                    raise ValueError("invalid block "+block)
                blocks.append((sp[idx] > 0, y[idx].astype(np.float64)))
            if data["ind_train"][-1] >= data["ind_val"][0]:
                raise ValueError("overlapping blocks")
        for p in PAIRS:
            grid[p][name] = fit(*blocks, p)
            print(name, p, "validation", round(grid[p][name]["validation"], 6), flush=True)
    scores = [float(np.mean([v["validation"] for v in grid[p].values()])) for p in PAIRS]
    best = PAIRS[int(np.argmax(scores))]
    write(MODEL, dict(pair=best, sessions=grid[best], grid=list(zip(PAIRS, scores))))
    print("Shared shifts", best, "validation", max(scores))


def generate(name):
    if name not in SESSIONS:
        raise ValueError(name)
    fit_data = json.loads(MODEL.read_text())
    kf, ks = fit_data["pair"]
    session = fit_data["sessions"][name]
    path = ROOT/"rtl"/"gen"/name
    path.mkdir(parents=True, exist_ok=True)
    (path/"neat_config.vh").write_text(f"`define FAST_SHIFT {kf}\n`define SLOW_SHIFT {ks}\n")
    w = session["weights"]
    with (path/"neat_weights.hex").open("w") as fh:
        for i in range(96):
            word = sum((v & 255) << (8*j) for j, v in enumerate(w[i]+w[96+i]))
            print(f"@{i:02x} {word:08x}", file=fh)
    meta = ROOT/"submission.json"
    obj = json.loads(meta.read_text())
    obj.setdefault("sessions", {})[name] = {"affine": session["affine"]}
    write(meta, obj)


if __name__ == "__main__":
    {"train": train, "generate": generate}[sys.argv[1]](sys.argv[2])
