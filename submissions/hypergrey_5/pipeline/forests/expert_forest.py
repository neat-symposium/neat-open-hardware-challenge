"""Fit three causal fixed-point forest experts from masked state and teacher features."""

import ctypes
import json

import numpy as np

SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")


def read(path):
    with np.load(path, allow_pickle=False) as arrays:
        return dict(arrays)


def r2(truth, pred):
    return 1 - np.mean(np.square(truth - pred), axis=0) / np.var(truth, axis=0)


REGIMES = ("slow-memory", "steady-mixed", "fast-event")
DEPTH = 3
NODES = 2 ** (DEPTH + 1) - 1
FEATURES = 72
STRIDE = 4
COEFF_SCALE = 1024
FRACTIONS = (0, 1, 2, 4, 6, 8)
CUT_FIT = .38
CUT_CAL = .57
LIB = None


def load_library(path):
    global LIB
    LIB = ctypes.CDLL(str(path))
    LIB.grow_tree.argtypes = [ctypes.c_void_p] * 7 + [ctypes.c_int] * 5 + [ctypes.c_float]
    LIB.grow_tree.restype = None
    LIB.add_int_tree.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int] + [ctypes.c_void_p] * 4
    LIB.add_int_tree.restype = None

def causal_context(base, stride):
    velocity = base[:, :2].astype(np.int16)
    t = np.arange(len(base))
    delta_a = velocity - velocity[np.maximum(t - 8 // stride, 0)]
    delta_b = velocity - velocity[np.maximum(t - 24 // stride, 0)]
    speed = np.abs(velocity).max(axis=1)
    change = np.abs(delta_a).max(axis=1)
    route = speed + 2 * change
    features = np.column_stack((velocity, delta_a, delta_b, speed, change))
    return features, route


def assemble(rates, snn, mem, context):
    # Quantile bins later encode these exact signed state values as split predicates.
    contrasts = np.column_stack((rates[:, 1] - rates[:, 3], rates[:, 2] - rates[:, 4]))
    groups = mem.reshape(len(mem), 46, 8).sum(axis=2, dtype=np.int16)
    return np.column_stack((rates.reshape(len(rates), 480), contrasts, snn, mem, groups, context))


def mask_sources(arm):
    context = np.arange(1246, 1254)
    if arm == 0:
        pool = np.r_[np.arange(288, 480), np.arange(832, 1246)]
    elif arm == 2:
        pool = np.arange(832)
    else:
        pool = np.arange(1246)
    # The physical feature mux has no port for individual spiking units.
    eligible = (pool < 672) | (pool >= 832)
    return pool[eligible], context


def fit_feature_mask(x, target, arm):
    pool, context = mask_sources(arm)
    sample = x[::2, pool].astype(np.float32)
    sample -= sample.mean(axis=0)
    # Include the teacher's two constituent directions in the hardware tap criterion.
    centered = target[::2] - target[::2].mean(axis=0)
    relevance = (sample.T @ centered) / (sample.std(axis=0).clip(1.)[:, None] * len(sample))
    rank = np.sum(np.square(relevance) * [.7, .7, .1, .1, .1, .1, .1, .1], axis=1)
    choose = np.argsort(rank, kind="stable")[-(FEATURES - len(context)):]
    return np.r_[np.sort(pool[choose]), context]


def fit_bins(x):
    # Split a zero-heavy integer feature at level zero, without spending every bin there.
    cuts = np.empty((x.shape[1], 15), dtype=np.int16)
    percentages = np.arange(1, 16) / 16
    for i, column in enumerate(x.T):
        values, counts = np.unique(column, return_counts=True)
        if len(values) == 1:
            cuts[i] = values[0]
            continue
        # Equal mass plus a small equal-value prior makes rare spikes available to the forest.
        mass = counts / len(column) * .85 + .15 / len(values)
        placement = np.searchsorted(np.cumsum(mass), percentages).clip(0, len(values)-2)
        cuts[i] = values[placement]
    return cuts


def bins(x, cuts):
    y = np.empty(x.shape, dtype=np.uint8)
    for i, column in enumerate(x.T):
        y[:, i] = np.searchsorted(cuts[i], column, side="left")
    return y


def pointers(*arrays):
    return [x.ctypes.data for x in arrays]


def train_one(x, y, count, subsample, seed):
    rnd = np.random.default_rng(seed)
    cumulative = np.zeros((len(x), 2), dtype=np.int32)
    columns = np.full((count, NODES), -1, dtype=np.int16)
    thresholds = np.zeros((count, NODES), dtype=np.uint8)
    leaves = np.zeros((count, NODES, 2), dtype=np.int16)
    for i in range(count):
        residual = np.ascontiguousarray(y - cumulative / COEFF_SCALE, dtype=np.float32)
        if subsample < 1.:
            rows = rnd.choice(len(x), int(len(x) * subsample), replace=False).astype(np.int32)
            rows.sort()
        else:
            rows = np.arange(len(x), dtype=np.int32)
        subset = rnd.choice(x.shape[1], 48, replace=False).astype(np.int16)
        floating = np.zeros((NODES, 2), dtype=np.float32)
        LIB.grow_tree(*pointers(x, residual, rows, subset, columns[i], thresholds[i], floating),
                      len(rows), x.shape[1], len(subset), DEPTH, 128, 128.)
        leaves[i] = np.rint(.12 * floating * COEFF_SCALE).astype(np.int16)
        LIB.add_int_tree(x.ctypes.data, x.shape[1], len(x),
                         *pointers(columns[i], thresholds[i], leaves[i], cumulative))
    return dict(columns=columns, thresholds=thresholds, leaves=leaves)


def predict(x, tree, count):
    storage = np.zeros((len(x), 2), dtype=np.int32)
    for i in range(count):
        LIB.add_int_tree(x.ctypes.data, x.shape[1], len(x),
                         *pointers(tree["columns"][i], tree["thresholds"][i], tree["leaves"][i], storage))
    return storage


def reference_tree(x, tree):
    out = np.zeros((len(x), 2), dtype=np.int32)
    for c, t, z in zip(tree["columns"], tree["thresholds"], tree["leaves"], strict=True):
        for k, row in enumerate(x):
            node = 0
            while c[node] >= 0:
                node = 2 * node + 1 + (row[c[node]] > t[node])
            out[k] += z[node]
    return out


def collect(data_dir, part, session):
    if part not in ("train", "val"):
        raise ValueError("Only masked train and validation blocks can be fitted")
    data = read(data_dir / f"{session}-{part}.npz")
    context, route = causal_context(data["base"], STRIDE)
    return assemble(data["rates"], data["snn"], data["mem"], context), route, data["raw"], data["truth"], data["target"]

def code_scale(params):
    return params["target_shift"].astype(int) - 10


def raw_correction(value, shifts, multiplier):
    offset = value.astype(np.int64) * multiplier.astype(np.int64)
    s = shifts - 3
    return (offset << s.clip(0)) >> (-s).clip(0)


def apply_forests(x, regimes, trees, limit):
    prediction = np.empty((len(x), 2), dtype=np.int32)
    for i, tree in enumerate(trees):
        used = np.flatnonzero(regimes == i)
        design = bins(x[used][:, tree["features"]], tree["cuts"])
        prediction[used] = predict(design, tree, limit)
    return prediction


def new_fit(total, x, y, route, cut, count, subsample):
    models = []
    for i in range(total):
        pop = np.flatnonzero(np.searchsorted(cut, route, side="right") == i)
        use_x, use_y = x[pop], y[pop]
        chosen = fit_feature_mask(use_x, use_y, i if total > 1 else 1)
        reduced = use_x[:, chosen]
        pivots = fit_bins(reduced)
        s = bins(reduced, pivots)
        model = train_one(s, use_y[:, :2], count, subsample, 81318 + i)
        np.testing.assert_array_equal(reference_tree(s[:128], model), predict(s[:128].copy(), model, count))
        models.append(dict(**model, features=chosen, cuts=pivots))
        print(REGIMES[i] if total > 1 else "ungated", len(pop),
              "retained nodes", int((model["columns"] >= 0).sum()), flush=True)
    return models


def select(base, truth, context, predictions, params, mask, count):
    gain = np.zeros((count, 2), dtype=np.int64)
    for i in range(count):
        sampled = mask & (context == i)
        if not sampled.any():
            continue
        need = truth[sampled] - base[sampled]
        options = []
        for value in FRACTIONS:
            fix = raw_correction(predictions[sampled], code_scale(params), np.asarray(value)) * params["a"]
            options.append(np.square(need - fix).mean(axis=0))
        gain[i] = np.asarray(FRACTIONS)[np.argmin(options, axis=0)]
    return gain


def fit(data_dir, out, trees=48, subsample=.8):
    out.mkdir(parents=True, exist_ok=False)
    assert json.loads((data_dir / "scope.json").read_text())["splits"] == ["train", "val"]
    x_all, y_all, r_all = [], [], []
    params = {session: read(data_dir / f"{session}-params.npz") for session in SESSIONS}
    validation = {}
    for session in SESSIONS:
        for part in ("train", "val"):
            x, r, raw, y, target = collect(data_dir, part, session)
            m = len(y) if part == "train" else int(CUT_FIT * len(y))
            x_all.append(x[:m:2].copy()); y_all.append(target[:m:2].copy()); r_all.append(r[:m:2].copy())
            if part == "val":
                validation[session] = (x, r, raw, y)
    x, y, route = np.concatenate(x_all), np.concatenate(y_all), np.concatenate(r_all)
    split = np.quantile(route, [.37, .73]).astype(np.int16)
    layouts = {"routed": split, "ungated": np.array([], dtype=np.int16)}
    models = {arch: new_fit(len(cut)+1, x, y, route, cut, trees, subsample) for arch, cut in layouts.items()}
    del x, y, route, x_all, y_all, r_all
    record = {}
    frozen = {}
    for arch, members in models.items():
        for i, model in enumerate(members):
            frozen.update({f"{arch}_{i}_{name}": value for name, value in model.items()})
    np.savez_compressed(out / "forests.npz", **frozen)
    for session in SESSIONS:
        x, context, raw, y = validation[session]
        param = params[session]
        base = raw * param["a"] + param["b"]
        mask = np.zeros(len(y), dtype=bool)
        mask[int(CUT_FIT * len(y)):int(CUT_CAL * len(y))] = True
        late = slice(int(CUT_CAL * len(y)), None)
        choices = []
        for arch, cut in layouts.items():
            route = np.searchsorted(cut, context, side="right")
            for n in ((trees // 2, trees) if trees > 1 else (trees,)):
                delta = apply_forests(x, route, models[arch], n)
                gains = select(base, y, route, delta, param, mask, len(cut) + 1)
                velocity = base + raw_correction(delta, code_scale(param), gains[route]) * param["a"]
                choices.append(dict(arch=arch, trees=n, gains=gains.tolist(), validation=r2(y[late], velocity[late]).tolist()))
        best = {arch: max((row for row in choices if row["arch"] == arch),
                          key=lambda row: np.mean(row["validation"])) for arch in layouts}
        record[session] = dict(baseline=r2(y[late], base[late]).tolist(), choices=choices, selected=best)
        print(session, record[session]["baseline"], best, flush=True)
    summary = {arch: float(np.mean([s["selected"][arch]["validation"] for s in record.values()])) for arch in layouts}
    summary["baseline"] = float(np.mean([s["baseline"] for s in record.values()]))
    (out / "frozen.json").write_text(json.dumps(dict(cuts={k:v.tolist() for k,v in layouts.items()},
                                                   sessions=record, validation_mean=summary), indent=2) + "\n")
