"""Refit integer forest leaves and screen shorter schedules using masked blocks."""

from fractions import Fraction
from itertools import product
import json

import numpy as np

import expert_forest as rf


def model(run):
    configuration = json.loads((run / "frozen.json").read_text())
    frozen = rf.read(run / "forests.npz")
    fields = ("columns", "thresholds", "leaves", "features", "cuts")
    forest = [{field: frozen[f"routed_{i}_{field}"] for field in fields} for i in range(3)]
    return configuration, forest


NODES = 15
BUDGETS = (16, 24, 32, 48)
REGULARIZATION = (0.03, 0.12, 0.5, 2.0, 8.0)
WINDOWS = (slice(0.57, 0.78), slice(0.78, 1.0))


def active_leaves(features, tree):
    columns, thresholds = (tree[key] for key in ("columns", "thresholds"))
    design = rf.bins(features[:, tree["features"]], tree["cuts"])
    output = np.empty((len(design), len(columns)), dtype=np.int16)
    samples = np.arange(len(design))
    for index, (split, threshold) in enumerate(zip(columns, thresholds, strict=True)):
        position = np.zeros(len(design), dtype=np.int16)
        for _ in range(3):
            feature = split[position]
            branch = design[samples, np.maximum(feature, 0)] > threshold[position]
            position = np.where(feature >= 0, 2 * position + 1 + branch, position)
        if np.any(split[position] >= 0):
            raise ValueError("Traversed a nonterminal forest node")
        output[:, index] = position + NODES * index
    return output


def dataset(data_dir, session, part, config, forest):
    params = rf.read(data_dir / f"{session}-params.npz")
    x, route, raw, truth, extra = rf.collect(data_dir, part, session)
    regime = np.searchsorted(config["cuts"]["routed"], route, side="right")
    gains = np.asarray(config["sessions"][session]["selected"]["routed"]["gains"])
    exact_coefficient = rf.raw_correction(np.ones((1, 2), dtype=np.int64), rf.code_scale(params), gains)
    if not np.array_equal(rf.raw_correction(-np.ones((1, 2), dtype=np.int64), rf.code_scale(params), gains),
                          -exact_coefficient):
        raise ValueError("This snapshot requires a non-fractional scale in the integer output")
    leaves = np.empty((len(x), 48), dtype=np.int16)
    for arm, tree in enumerate(forest):
        take = np.flatnonzero(regime == arm)
        leaves[take] = active_leaves(x[take], tree)
    base = raw * params["a"] + params["b"]
    values = dict(leaves=leaves, regime=regime, raw=raw, base=base, truth=truth, gains=gains,
                  coefficient=exact_coefficient, params=params)
    values["target"] = extra[:, :2] * (params["a"] * np.exp2(params["target_shift"]))
    return values


def fitting_rows(block, count):
    return {key: block[key][:count:2] for key in ("leaves", "regime", "base", "truth", "target")}


def summarize_training(train, val):
    terms = []
    before = fitting_rows(train, len(train["truth"]))
    after = fitting_rows(val, int(.38 * len(val["truth"])))
    pairs = {key: np.concatenate([before[key], after[key]]) for key in before}
    variance = np.maximum(train["truth"].var(axis=0), 1.e-15)
    N = len(pairs["regime"])
    for arm in range(3):
        take = pairs["regime"] == arm
        leaf_rows = pairs["leaves"][take]
        width = leaf_rows.shape[1] * NODES
        design = np.zeros((len(leaf_rows), width), dtype=np.float32)
        design[np.arange(len(leaf_rows))[:, None], leaf_rows] = 1.
        coefs = train["coefficient"][arm] * train["params"]["a"]
        normalization = 1. / (variance * N)
        shared_gram = (design.T @ design).astype(np.float64)
        gram = shared_gram[None, :, :] * (coefs ** 2 * normalization)[:, None, None]
        target = np.column_stack([pairs["truth"][take] - pairs["base"][take], pairs["target"][take]])
        rhs = np.array([np.bincount(leaf_rows.ravel(), np.repeat(z, leaf_rows.shape[1]), minlength=width)
                        for z in target.T]).reshape(2, 2, width)
        rhs *= (coefs * normalization)[None, :, None]
        terms.append((gram, rhs))
    return terms


def optimize(gram, rhs, prior, budget, strength, allow_rescale=False):
    width = budget * NODES
    tables = []
    for arm, reference in enumerate(prior):
        table = np.zeros_like(reference)
        for axis in range(2):
            design = gram[arm, axis, :width, :width]
            penalty = strength * design.diagonal().max()
            if penalty <= 0:
                table[:budget, :, axis] = reference[:budget, :, axis]
                continue
            original = reference[:budget, :, axis].reshape(-1)
            updated = np.linalg.solve(design + penalty * np.eye(width),
                                      rhs[arm, axis, :width] + penalty * original)
            table[:budget, :, axis] = np.rint(updated).clip(-128, 127).astype(np.int16).reshape(budget, NODES)
        bounded = np.abs(table[:budget].astype(int)).max(axis=1).sum(axis=0)
        if not allow_rescale and np.max(bounded) > 4095:
            return None
        tables.append(table)
    return tables


def signed_prefix_bounds(columns, leaves, budget):
    low, high = np.zeros(2, dtype=np.int32), np.zeros(2, dtype=np.int32)
    for split, output in zip(columns[:budget], leaves[:budget], strict=True):
        terminals, pending = [], [0]
        while pending:
            node = pending.pop()
            if split[node] < 0:
                terminals.append(output[node])
            else:
                pending.extend((2 * node + 1, 2 * node + 2))
        low += np.minimum(0, np.min(terminals, axis=0))
        high += np.maximum(0, np.max(terminals, axis=0))
    return low, high


def fit_signed_accumulator(forest, tables, budget):
    # Sum negative and positive extrema independently. This covers every
    # prefix even when the ROM groups trees in a different evaluation order.
    for tree, leaves in zip(forest, tables, strict=True):
        low, high = signed_prefix_bounds(tree["columns"], leaves, budget)
        for axis, (minimum, maximum) in enumerate(zip(low, high, strict=True)):
            scale = min(Fraction(2048, max(2048, -int(minimum))),
                        Fraction(2047, max(2047, int(maximum))))
            if scale < 1:
                original = leaves[:budget, :, axis].astype(np.int32)
                magnitude = np.abs(original) * scale.numerator // scale.denominator
                leaves[:budget, :, axis] = np.sign(original) * magnitude
        low, high = signed_prefix_bounds(tree["columns"], leaves, budget)
        if np.any(low < -2048) or np.any(high > 2047):
            raise ValueError("The computed leaf fallback exceeds the signed twelve-bit accumulator")


def inference(block, tables, budget, gains=None):
    leaf_values = np.zeros_like(block["truth"], dtype=np.int32)
    for arm, table in enumerate(tables):
        take = block["regime"] == arm
        flattened = table.reshape(-1, 2)
        leaf_values[take] = flattened[block["leaves"][take, :budget]].sum(axis=1, dtype=np.int32)
    if gains is None:
        gains = block["gains"]
    pred = block["raw"] + rf.raw_correction(leaf_values, rf.code_scale(block["params"]), gains[block["regime"]])
    return pred, leaf_values


def fold_scores(block, pred):
    velocity = pred * block["params"]["a"] + block["params"]["b"]
    rows = len(velocity)
    return np.asarray([rf.r2(block["truth"][int(fold.start * rows):int(fold.stop * rows)],
                            velocity[int(fold.start * rows):int(fold.stop * rows)]) for fold in WINDOWS])


def calibrate(block, values):
    calibration = np.zeros(len(values), dtype=bool)
    calibration[int(.38 * len(values)):int(.57 * len(values))] = True
    return rf.select(block["base"], block["truth"], block["regime"], values, block["params"], calibration, 3)


def fit(data_dir, expert_fit, out, deploy_trees=None):
    out.mkdir(parents=True, exist_ok=False)
    config, forest = model(expert_fit)
    for session in rf.SESSIONS:
        session_model = config["sessions"][session]
        # The joint refit compares every candidate against the full 48-tree
        # control, with its own masked gains, even if the diagnostic selected 24.
        try:
            full = next(row for row in session_model["choices"]
                        if row["arch"] == "routed" and row["trees"] == 48)
        except StopIteration as exc:
            raise ValueError("Expected a calibrated 48-tree control during joint fitting") from exc
        session_model["selected"]["routed"] = full
    prior = [arm["leaves"].copy() for arm in forest]
    validation = {}
    local_grams, local_rhs = [], []
    for session in rf.SESSIONS:
        train = dataset(data_dir, session, "train", config, forest)
        val = dataset(data_dir, session, "val", config, forest)
        local = summarize_training(train, val)
        local_grams.append([row[0] for row in local])
        local_rhs.append([row[1] for row in local])
        validation[session] = val
        print(session, "masked fit", len(train["truth"]), "validation", len(val["truth"]), flush=True)
    gram, rhs = np.sum(local_grams, axis=0), np.sum(local_rhs, axis=0)
    control = np.asarray([fold_scores(block, inference(block, prior, 48)[0]) for block in validation.values()])
    trials = []
    exact_tables = {}
    for budget, t, penalty in product(BUDGETS, range(2), REGULARIZATION):
        tables = optimize(gram, rhs[:, t], prior, budget, penalty, allow_rescale=budget == deploy_trees)
        if tables is None:
            continue
        if budget == deploy_trees:
            fit_signed_accumulator(forest, tables, budget)
        key = f"n{budget}-{'truth' if t == 0 else 'mixed'}-r{penalty:g}"
        exact_tables[key] = tables
        for refit_gain in (False, True):
            scores, gains = [], {}
            for session, block in validation.items():
                result, sums = inference(block, tables, budget)
                gain = calibrate(block, sums) if refit_gain else block["gains"]
                if refit_gain:
                    result = block["raw"] + rf.raw_correction(sums, rf.code_scale(block["params"]), gain[block["regime"]])
                scores.append(fold_scores(block, result))
                gains[session] = gain.tolist()
            scores = np.asarray(scores)
            fold_gain = (scores - control).mean(axis=(0, 2))
            trials.append(dict(key=key, budget=budget, refit_gain=refit_gain, gains=gains,
                               mean_by_fold=scores.mean(axis=(0, 2)).tolist(),
                               delta_by_fold=fold_gain.tolist(), worst_fold_delta=float(fold_gain.min()),
                               mean_delta=float(fold_gain.mean())))
    ranked = sorted(trials, key=lambda trial: (trial["worst_fold_delta"], trial["mean_delta"]), reverse=True)
    selected = {name: next(row for row in ranked if accept(row)) for name, accept in
                (("best_48", lambda row: row["budget"] == 48),
                 ("best_short", lambda row: row["budget"] < 48 and
                  (deploy_trees is None or row["budget"] == deploy_trees)))}
    for name, settings in selected.items():
        np.save(out / f"{name}-leaves.npy", exact_tables[settings["key"]])
        print(name, settings["key"], settings["delta_by_fold"], flush=True)
    report = dict(scope="Only masked training and validation used. Test is run by a separate action.",
                  control_mean_by_fold=control.mean(axis=(0, 2)).tolist(),
                  selected=selected, all_trials=ranked)
    (out / "frozen.json").write_text(json.dumps(report, indent=2) + "\n")
