"""Regenerate the population and scalar fixed-point teacher deltas for the observer."""

import argparse
import ctypes
import json
from pathlib import Path
import sys

import numpy as np

import expert_forest as expert
from fit_forest import build_library
from joint_leaves import model

SESSIONS = expert.SESSIONS
PARTS = ("train", "val")
CUT_FIT, CUT_CAL = expert.CUT_FIT, expert.CUT_CAL
BANKS = ("fb", "mem_a", "mem_b", "e5")
SOURCES = (*BANKS, "snn")
NATIVE = None


def reference(groups, fit, stock):
    units = np.column_stack([groups["fb"], *(groups[b] << stock.MEM_SHIFT for b in BANKS[1:])])
    sliced = np.split(fit["V"], np.cumsum([groups[b].shape[1] for b in BANKS])[:-1], axis=1)
    dots = np.stack([np.column_stack([stock.product(
        groups[b] if b == "fb" else groups[b] << stock.MEM_SHIFT, v)
        for v in slots]) for b, slots in zip(BANKS, sliced, strict=True)], axis=1)
    exact_dots = np.concatenate([stock.product(units, v) for v in fit["V"]], axis=1)
    np.testing.assert_array_equal(dots.sum(1), exact_dots)
    spiking = (stock.highpass(stock.spike_readout(groups["snn"], fit["W2"])) << 2) >> fit["Q"]
    identity = np.eye(6, dtype=np.int64).reshape(6, 3, 2).transpose(1, 0, 2)
    raw = stock.FI.readout(exact_dots, identity, stock.S_UNIT, stock.HP) + spiking
    return raw, dots, spiking


def state(dots, spiking):
    dots = np.ascontiguousarray(dots, dtype=np.int64)
    spiking = np.ascontiguousarray(spiking, dtype=np.int64)
    n = len(dots)
    shape = (n, 5, 2)
    whole, fast, slow = [np.empty(shape, np.int32) for _ in range(3)]
    age = np.empty((n, 4), np.uint8)
    NATIVE.branch_state(n, *(v.ctypes.data for v in (dots, spiking, whole, fast, slow, age)))
    return whole, fast, slow, age


def build(groups, fit, stock, scale, stride):
    raw, dots, snn = reference(groups, fit, stock)
    proxies, fast, slow, age = state(dots, snn)
    raw = raw[::stride]
    proxies, fast, slow, age = (v[::stride] for v in (proxies, fast, slow, age))
    if scale is None:
        limit = np.maximum(np.percentile(np.abs(proxies), 99.5, axis=(0, 1)),
                           np.percentile(np.abs(raw), 99.5, axis=0))
        scale = np.ceil(np.log2(np.maximum(limit / 155, 1))).astype(np.int64)

    def q(x):
        return (x >> scale).clip(-255, 255).astype(np.int32)

    p, f, s, velocity = [q(x) for x in (proxies, fast, slow, raw)]
    impulse = p - f
    trend = f - s
    others = (velocity[:, None] - p).clip(-255, 255)
    # Agreement compares each source with the other four, within the same
    # common velocity units. Axial products also preserve signed disagreement.
    dot = (p * others).sum(axis=2)
    turn = p[:, :, 0] * others[:, :, 1] - p[:, :, 1] * others[:, :, 0]
    agree = dot >= np.abs(turn)
    opposition = dot < -np.abs(turn)
    named = {}

    def add(group, name, value, source_names=None):
        shape = value.shape
        wide = value.reshape(len(value), -1).clip(-2047, 2047).astype(np.int16)
        if source_names is None:
            heads = [f"{name}:{axis}" for axis in (("x", "y") if wide.shape[1] == 2 else range(wide.shape[1]))]
        elif len(shape) == 3:
            heads = [f"{name}:{src}:{axis}" for src in source_names for axis in ("x", "y")]
        else:
            heads = [f"{name}:{src}" for src in source_names]
        named.setdefault(group, []).append((heads, wide))

    add("motion", "velocity", velocity)
    add("motion", "radial", (velocity * np.max(np.abs(velocity), axis=1, keepdims=True)) >> 7)
    add("levels", "source", p, SOURCES)
    add("innovation", "impulse", impulse, SOURCES)
    add("innovation", "trend", trend, SOURCES)
    add("phase", "age", age, BANKS)
    add("phase", "stale", (trend[:, :4] * age[:, :, None]) >> 3, BANKS)
    add("phase", "fresh", np.where(age[:, :, None] == 0, impulse[:, :4], 0), BANKS)
    add("agreement", "cohere", p * agree[:, :, None], SOURCES)
    add("agreement", "oppose", p * opposition[:, :, None], SOURCES)
    add("agreement", "confirmed_trend", trend * agree[:, :, None], SOURCES)
    add("agreement", "inner", dot >> 7, SOURCES)
    add("agreement", "cross", turn >> 7, SOURCES)
    # Sign-qualified innovations distinguish a source racing ahead from a
    # source catching up to the rest of the decoder.
    sign = (impulse >= 0) == (others >= 0)
    add("agreement", "confirm_impulse", impulse * sign, SOURCES)
    return raw, named, scale


def collect(core, stock, session, part, shift):
    block = expert.read(core / f"{session}-{part}-states.npz")
    source = expert.read(core / f"{session}-{part}-add_e5.npz")
    np.testing.assert_array_equal(block["index"], source["index"])
    fitted = expert.read(core / f"{session}-add_e5.npz")
    raw, features, shifts = build(block, fitted, stock, shift, expert.STRIDE)
    np.testing.assert_array_equal(raw, source["raw"][::expert.STRIDE])
    truth = source["truth"]
    chosen = [entry for values in features.values() for entry in values]
    names = [name for columns, _ in chosen for name in columns]
    x = np.column_stack([v for _, v in chosen])
    source = x[:, names.index("source:fb:x"):names.index("source:snn:y")+1].reshape(len(raw), 5, 2)
    impulse = x[:, names.index("impulse:fb:x"):names.index("impulse:snn:y")+1].reshape(len(raw), 5, 2)
    spread = np.abs(source - np.median(source, axis=1, keepdims=True)).sum(axis=(1, 2))
    rate = np.abs(impulse).sum(axis=(1, 2))
    route = (spread + rate).astype(np.int16)
    return x, names, raw, truth[::expert.STRIDE], route, shifts


def train_experts(x, y, route, cut, count):
    forest = []
    for i in range(len(cut) + 1):
        pop = np.flatnonzero(np.searchsorted(cut, route, side="right") == i)
        use_x, use_y = x[pop], y[pop]
        centered = use_x[::2].astype(np.float64)
        centered -= centered.mean(0)
        target = use_y[::2] - use_y[::2].mean(0)
        rank = np.square((centered.T @ target) / centered.std(0).clip(1.)[:, None]).sum(1)
        chosen = np.sort(np.argsort(rank)[-64:])
        reduced = use_x[:, chosen]
        pivots = expert.fit_bins(reduced)
        z = expert.bins(reduced, pivots)
        model = expert.train_one(z, use_y[:, :2], count, .8, 41751 + i)
        np.testing.assert_array_equal(expert.reference_tree(z[:128], model), expert.predict(z[:128].copy(), model, count))
        forest.append(dict(**model, features=chosen, cuts=pivots))
    return forest


def fit(core, data, stock, out, count=48):
    out.mkdir(parents=True, exist_ok=False)
    p = {s: expert.read(data / f"{s}-params.npz") for s in SESSIONS}
    training, labels, gating = [], [], []
    validation, shift_map = {}, {}
    for session in SESSIONS:
        shift = None
        for part in PARTS:
            x, names, raw, truth, route, shift = collect(core, stock, session, part, shift)
            source = expert.read(data / f"{session}-{part}.npz")
            np.testing.assert_array_equal(source["raw"], raw)
            n = len(truth) if part == "train" else int(CUT_FIT * len(truth))
            training.append(x[:n:2]); labels.append(source["target"][:n:2]); gating.append(route[:n:2])
            if part == "val":
                validation[session] = (x, raw, truth, route)
        shift_map[session] = shift.tolist()
    x, y, route = (np.concatenate(v) for v in (training, labels, gating))
    cut = np.quantile(route, (.35, .70)).astype(np.int16)
    controls = {"routed": cut, "ungated": np.zeros(0, np.int16)}
    forests = {name: train_experts(x, y, route, cut, count) for name, cut in controls.items()}
    frozen = {f"{name}_{j}_{key}": value for name, models in forests.items() for j, model in enumerate(models)
              for key, value in model.items()}
    np.savez_compressed(out / "forests.npz", **frozen)
    report = {}
    for session, (x, raw, truth, regime) in validation.items():
        params = p[session]
        base = raw * params["a"] + params["b"]
        valid = np.zeros(len(raw), bool)
        valid[int(CUT_FIT*len(raw)):int(CUT_CAL*len(raw))] = True
        late = slice(int(CUT_CAL*len(raw)), None)
        f = {}
        for name, cut in controls.items():
            r = np.searchsorted(cut, regime, side="right")
            delta = expert.apply_forests(x, r, forests[name], count)
            g = expert.select(base, truth, r, delta, params, valid, len(cut)+1)
            corrected = raw + expert.raw_correction(delta, expert.code_scale(params), g[r])
            f[name] = dict(gains=g.tolist(), validation=expert.r2(truth[late], (corrected*params["a"]+params["b"])[late]).tolist())
        report[session] = dict(baseline=expert.r2(truth[late], base[late]).tolist(), models=f)
        print(session, report[session], flush=True)
    result = dict(shifts=shift_map, features=names, trees=count,
                  cuts={k:v.tolist() for k,v in controls.items()}, sessions=report)
    (out / "frozen.json").write_text(json.dumps(result, indent=2)+"\n")
    return validation, result, forests


def deltas(core, data, forest, out, upstream_code, cc):
    global NATIVE
    sys.path.insert(0, str(upstream_code.resolve()))
    import fit_joint as stock

    out.mkdir(parents=True, exist_ok=False)
    NATIVE = ctypes.CDLL(str(build_library("branches", out, cc)))
    NATIVE.branch_state.argtypes = [ctypes.c_size_t] + [ctypes.c_void_p] * 6
    NATIVE.branch_state.restype = None
    expert.load_library(build_library("tree", out, cc))
    pop_config, pop_trees = model(forest / "expert")
    val, scalar_config, scalar_trees = fit(core, data, stock, out / "scalar")
    for session in SESSIONS:
        params = expert.read(data / f"{session}-params.npz")
        pop_x, pop_score, raw, _, _ = expert.collect(data, "val", session)
        pop_route = np.searchsorted(pop_config["cuts"]["routed"], pop_score, side="right")
        pop_setting = pop_config["sessions"][session]["selected"]["routed"]
        pop_codes = expert.apply_forests(pop_x, pop_route, pop_trees, pop_setting["trees"])
        pop_delta = expert.raw_correction(pop_codes, expert.code_scale(params), np.asarray(pop_setting["gains"])[pop_route])
        scalar_x, scalar_raw, _truth, scalar_score = val[session]
        np.testing.assert_array_equal(raw, scalar_raw)
        scalar_route = np.searchsorted(scalar_config["cuts"]["routed"], scalar_score, side="right")
        scalar_setting = scalar_config["sessions"][session]["models"]["routed"]
        scalar_codes = expert.apply_forests(scalar_x, scalar_route, scalar_trees["routed"], scalar_config["trees"])
        scalar_delta = expert.raw_correction(scalar_codes, expert.code_scale(params), np.asarray(scalar_setting["gains"])[scalar_route])
        index = expert.read(core / f"{session}-val-add_e5.npz")["index"][::expert.STRIDE]
        np.savez_compressed(out / f"{session}-val-deltas.npz", index=index,
                            population_delta=pop_delta * params["a"], scalar_delta=scalar_delta * params["a"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--forest", type=Path, required=True)
    parser.add_argument("--upstream-code", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    args = parser.parse_args()
    deltas(args.core, args.features, args.forest, args.out, args.upstream_code, args.cc)


if __name__ == "__main__":
    main()
