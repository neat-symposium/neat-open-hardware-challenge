"""Regenerate masked dense-teacher models and outputs using explicit local inputs."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from correction_fit import SESSIONS, load_recording

EVENT_EDGES = (0, 8, 19, 36, 60, 93, 145, 225)
SPIKE_EDGES = (0, 16, 44)
PRED_LAGS = (0, 3, 7, 15, 31, 63, 127)
DIMS = (96 * (len(EVENT_EDGES) - 1), 160 * (len(SPIKE_EDGES) - 1), 456, len(PRED_LAGS) * 2)
RECENT = .55
CPU = "cpu"
CADENCE = 4
MODES = ("speed", "change", "disagreement")
QUANTILES = (.45, .7, .85)


def lagged_counts(values, edges):
    # The prefix for bin t ends after including events in that bin.
    m = len(values)
    result = np.empty((m, (len(edges) - 1) * values.shape[1]), dtype=np.float32)
    n = values.shape[1]
    for start in range(0, m, 16384):
        stop = min(start + 16384, m)
        first = max(0, start - edges[-1])
        prefix = np.empty((1 + stop - first, n), dtype=np.int32)
        prefix[0] = 0
        np.cumsum(values[first:stop], dtype=np.int32, axis=0, out=prefix[1:])
        times = np.arange(start + 1 - first, stop + 1 - first)
        for j, (a, b) in enumerate(zip(edges[:-1], edges[1:])):
            result[start:stop, j*n:(j+1)*n] = prefix[np.maximum(times-a, 0)] - prefix[np.maximum(times-b, 0)]
    return result


def normalize(parts, fit=None):
    if fit is None:
        mean = np.concatenate([a[::4].mean(0, dtype=np.float64) for a in parts]).astype(np.float32)
        std = np.concatenate([a[::4].std(0, dtype=np.float64) for a in parts]).astype(np.float32)
        floors = np.repeat([.8, .6, 2., .25], DIMS).astype(np.float32)
        fit = {"mean": mean, "std": np.maximum(std, floors)}
    result = np.empty((len(parts[0]), sum(DIMS)), dtype=np.int8)
    offset = 0
    for part, width in zip(parts, DIMS, strict=True):
        sl = slice(offset, offset + width)
        part -= fit["mean"][sl]
        part *= 20 / fit["std"][sl]
        np.rint(part, out=part)
        np.clip(part, -127, 127, out=part)
        result[:, sl] = part
        offset += width
    return result, fit


class Hybrid(nn.Module):
    def __init__(self, width, mode):
        super().__init__()
        self.mode = mode
        hidden = (width, width // 2, width, width // 4)
        self.encoders = nn.ModuleList(nn.ModuleList(nn.Linear(a, b) for a, b in zip(DIMS, hidden, strict=True)) for _ in SESSIONS)
        self.in_linear = nn.Linear(sum(hidden), 2 * width)
        self.gate = nn.Linear(sum(hidden), 2 * width)
        self.mix = nn.Linear(2 * width, width)
        self.decode = nn.ModuleList(nn.Linear(width, 4) for _ in SESSIONS)
        for decoder in self.decode:
            decoder.weight.data.mul_(.1)
            decoder.bias.data.zero_()

    def forward(self, x, index):
        x = x.split(DIMS, dim=-1)
        streams = []
        for j, (layer, group) in enumerate(zip(self.encoders[index], x, strict=True)):
            if (self.mode == "input" and j in (1, 2)) or (self.mode == "standalone" and j == 3):
                group = torch.zeros_like(group)
            group = F.dropout(group, .08 if j < 3 else .03, self.training)
            streams.append(F.silu(layer(group)))
        h = torch.cat(streams, 1)
        h = F.silu(self.in_linear(h)) * (2 * torch.sigmoid(self.gate(h)))
        h = F.dropout(h, .22, self.training)
        h = F.silu(self.mix(h))
        h = F.dropout(h, .12, self.training)
        return self.decode[index](h)


def blocks(out):
    result = []
    for session in SESSIONS:
        session_blocks = []
        for split in ("train", "val"):
            x = np.load(out / f"{session}-{split}-x.npy", mmap_mode="r")
            with np.load(out / f"{session}-{split}-yz.npz", allow_pickle=False) as d:
                y, b = d["target"], d["base"]
            with np.load(out / f"{session}-scale.npz", allow_pickle=False) as d:
                scale = d["yscale"]
            session_blocks.append((x, y / scale, b / scale))
        result.append(session_blocks)
    return result


def r2(target, prediction):
    return 1. - np.mean(np.square(target-prediction), axis=0, dtype=np.float64) / np.var(target, axis=0, dtype=np.float64)


def predict(net, x, session_index, device, stride=1):
    net.eval()
    result = []
    with torch.inference_mode():
        for first in range(0, len(x), 2048 * stride):
            batch = x[first:first + 2048 * stride:stride].astype(np.float32) / 20.
            result.append(net(torch.from_numpy(batch).to(device), session_index).cpu().numpy()[:, :2])
    return np.concatenate(result, axis=0)


def masked(net, data, device, stride):
    score, alpha, change, direct_score = [], [], [], []
    for i, (_, (x, y, b)) in enumerate(data):
        cutoff = int(len(y) * RECENT)
        blend_start = int(len(y) * .38)
        res = predict(net, x[blend_start:], i, device, stride)
        n = (cutoff-blend_start) // stride
        by, bb = y[blend_start::stride], b[blend_start::stride]
        if net.mode == "standalone":
            res -= bb
        direct_score.append(r2(by[n:], (bb + res)[n:]))
        wanted = by - bb
        a = (np.sum(wanted[:n] * res[:n], 0) / np.maximum(np.sum(res[:n] ** 2, 0), 1e-8)).clip(0, 1.2)
        late = r2(by[n:], bb[n:] + res[n:] * a)
        score.append(late)
        alpha.append(a)
        change.append(late - r2(by[n:], bb[n:]))
    return np.asarray(score), np.asarray(alpha), np.asarray(change), np.asarray(direct_score)


def training(out, run, seed, width, steps, batch, device, mode, patience, select_direct=False, augment=False):
    if run.exists():
        raise ValueError(f"Run already exists: {run}")
    run.mkdir(parents=True)
    np.random.seed(seed)
    rng = np.random.default_rng(seed + 1)
    torch.manual_seed(seed)
    net = Hybrid(width, mode).to(device)
    ema = deepcopy(net).requires_grad_(False)
    opt = torch.optim.AdamW(net.parameters(), lr=.002, weight_decay=.12)
    schedule = torch.optim.lr_scheduler.OneCycleLR(opt, .002, steps, pct_start=.12)
    data = blocks(out)
    history, best = [], -np.inf
    for step in range(1, steps + 1):
        net.train()
        opt.zero_grad(set_to_none=True)
        for i, ((tx, ty, tb), (vx, vy, vb)) in enumerate(data):
            x, y, b, stop = (tx, ty, tb, len(ty)) if rng.random() < .72 else (vx, vy, vb, int(len(vy) * .38))
            # Bias sampling modestly toward recent training without dropping earlier movement patterns.
            idx = (rng.random(batch) ** .82 * (stop - 12)).astype(np.int64)
            target_velocity = y[idx] if mode == "standalone" else y[idx] - b[idx]
            target = np.column_stack((target_velocity, y[idx + 8] - y[idx]))
            xs = torch.from_numpy(x[idx].astype(np.float32) / 20).to(device)
            ys = torch.from_numpy(target).to(device)
            if augment:
                fraction = float(rng.beta(.4, .4))
                fraction = max(fraction, 1 - fraction)
                xs = xs.lerp(xs.flip(0), 1 - fraction)
                ys = ys.lerp(ys.flip(0), 1 - fraction)
                xs = torch.nn.functional.dropout(xs, p=.08, training=True)
            residual = net(xs, i) - ys
            main = residual[:, :2].square().mean()
            auxiliary = residual[:, 2:].square().mean()
            (main + .18 * auxiliary).backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.)
        opt.step()
        schedule.step()
        with torch.no_grad():
            for dest, src in zip(ema.parameters(), net.parameters(), strict=True):
                dest.lerp_(src, .035)
        if step % max(steps // 8, 1) == 0 or step == steps:
            result, alpha, gain, direct_score = masked(ema, data, device, 5)
            record = {"step": step, "late_validation": float(result.mean()), "gain": float(gain.mean()),
                      "unblended_validation": float(direct_score.mean()), "by_axis": result.tolist(),
                      "alpha": alpha.tolist()}
            history.append(record)
            print(json.dumps(record), flush=True)
            criterion = record["unblended_validation"] if select_direct else record["gain"]
            if criterion > best:
                best = criterion
                torch.save({"width": width, "mode": mode, "weights": ema.cpu().state_dict(), "alpha": alpha,
                            "record": record}, run / "frozen.pt")
                ema.to(device)
            (run / "validation.json").write_text(json.dumps(history, indent=2) + "\n")
            if not select_direct and patience > 0 and len(history) == patience and best < .001:
                stop = {"stop_after_step": step, "criterion": "Below +0.001 mean gain in initial masked checkpoints."}
                (run / "stop.json").write_text(json.dumps(stop, indent=2) + "\n")
                break


def fit_nonnegative(x, y):
    # Exact two-variable constrained least squares under weights >= 0 and sum <= 1.
    solutions = [np.zeros(2)]
    method, *_ = np.linalg.lstsq(x, y, rcond=None)
    if np.min(method) >= 0 and np.sum(method) <= 1:
        solutions.append(method)
    for col in range(2):
        factor = np.dot(x[:, col], y) / max(np.dot(x[:, col], x[:, col]), 1e-14)
        axis = np.zeros(2)
        axis[col] = np.clip(factor, 0, 1)
        solutions.append(axis)
    difference = x[:, 0] - x[:, 1]
    factor = np.dot(difference, y - x[:, 1]) / max(np.dot(difference, difference), 1e-14)
    edge = np.clip(factor, 0, 1)
    solutions.append(np.array([edge, 1 - edge]))
    return min(solutions, key=lambda z: np.sum((x @ z - y) ** 2))


def context(base, d, mode):
    if mode == "disagreement":
        return np.linalg.norm(d[:, :, 0] - d[:, :, 1], axis=1)
    if mode == "change":
        past = base[np.maximum(0, np.arange(len(base)) - 8)]
        return np.linalg.norm(base - past, axis=1)
    return np.linalg.norm(base, axis=1)


def build(d, error, signal, quantile, prior, interval):
    current = signal[interval]
    threshold = float(np.quantile(current, quantile))
    flags = current >= threshold
    weights = []
    for high in (False, True):
        x, y = d[interval][flags == high], error[interval][flags == high]
        w = fit_nonnegative(x, y)
        weights.append(((w + prior) * .5).tolist())
    return dict(threshold=threshold, weights=weights)


def apply(d, signal, fit):
    w = np.asarray(fit["weights"])
    return np.sum(d * w[(signal >= fit["threshold"]).astype(np.int8)], axis=1)


def error_gain(base, correction, truth, interval):
    error = truth[interval] - base[interval]
    return float((np.square(error) - np.square(error - correction[interval])).mean())


def select(base, truth, d, features, prior, axis):
    length = len(base)
    begin, middle, end = (int(p * length) for p in (.38, .465, .55))
    choices = []
    for mode, signal in features.items():
        for quantile in QUANTILES:
            small_fit = build(d, truth - base, signal, quantile, prior, slice(begin, middle))
            large_fit = build(d, truth - base, signal, quantile, prior, slice(middle, end))
            gain = error_gain(base, apply(d, signal, small_fit), truth, slice(middle, end))
            gain += error_gain(base, apply(d, signal, large_fit), truth, slice(begin, middle))
            choices.append((gain, mode, quantile))
    _, mode, quantile = max(choices)
    fit = build(d, truth - base, features[mode], quantile, prior, slice(begin, end))
    varied = apply(d, features[mode], fit)
    global_fix = d @ prior
    late = (slice(end, (end + length) // 2), slice((end + length) // 2, None))
    repeat = [error_gain(base + global_fix, varied - global_fix, truth, s) for s in late]
    return dict(mode=mode, axis=axis, accepted=bool(min(repeat) > 0), repeats=repeat, **fit)


def read(path, fields):
    with np.load(path,allow_pickle=False) as data:
        return tuple(data[k] for k in fields)


def prepare_cache(out, masked_data, adapter):
    out.mkdir(parents=True,exist_ok=False)
    for s in SESSIONS:
        for part, (index, events, truth) in load_recording(masked_data/f"{s}.npz").items():
            idx,snn,state,base = read(adapter/f"{s}-{part}.npz",("index","snn","state","base"))
            np.testing.assert_array_equal(idx,index)
            if snn.shape!=(len(idx),160) or state.shape!=(len(idx),456) or base.shape!=(len(idx),2):
                raise ValueError(f"Invalid expanded native arrays for {s} {part}")
            base = base.astype(np.float32)
            truth = truth.astype(np.float32)
            recent = lagged_counts(state,(0,8))
            recent += 4*state
            timeline = np.arange(len(base))
            history = np.column_stack([base[np.maximum(0,timeline-lag)] for lag in PRED_LAGS])
            features = (lagged_counts(events,EVENT_EDGES),lagged_counts(snn,SPIKE_EDGES),recent,history)
            x,fit = normalize(features,None if part=="train" else fit)
            if part=="train":
                yscale=np.maximum(truth.std(0),.25)
            np.save(out/f"{s}-{part}-x.npy",x)
            np.savez(out/f"{s}-{part}-yz.npz",target=truth,base=base)
        np.savez(out/f"{s}-scale.npz",**fit,yscale=yscale)


def fit_checkpoint(cache, out, name):
    out.mkdir(parents=True,exist_ok=True)
    profiles = {
        "first": (135, 96, 2400, 384, "hybrid", 4, 2),
        "direct": (984, 64, 1650, 384, "standalone", 5, 1),
    }
    seed, width, steps, batch, mode, patience, threads = profiles[name]
    torch.set_num_threads(threads)
    training(cache, out/name, seed, width, steps, batch, CPU, mode, patience)


def model(path, device):
    # This file is the output from this program's own newly executed fitting stage.
    weights=torch.load(path/"frozen.pt",map_location="cpu",weights_only=False)
    result=Hybrid(weights["width"],weights["mode"]).to(device)
    result.load_state_dict(weights["weights"])
    return result


def project(model_pair, x, sid, yscale, stride=1):
    return tuple(predict(net, x, sid, CPU, stride) * yscale for net in model_pair)


def paired_coefficients(paired, base, truth, hybrid, direct):
    base = base.astype(np.float64)
    h = hybrid-base
    d = direct.astype(np.float64)
    paired_features = np.stack((h,d-paired),axis=2)
    full_features = np.stack((h,d-base),axis=2)
    pick = slice(int(.38*len(truth)),int(.55*len(truth)))
    prior = np.stack([fit_nonnegative(paired_features[pick,i],err) for i,err in enumerate((truth[pick]-paired[pick]).T)])
    features = {mode:context(paired,paired_features,mode) for mode in MODES}
    fit = [select(paired[:,i],truth[:,i],paired_features[:,i],features,prior[i],i) for i in range(2)]
    return apply_regimes(base, full_features, prior, fit), prior, fit


def apply_regimes(base, features, prior, gates):
    output = base + (features * prior).sum(2)
    for axis, gate in enumerate(gates):
        if gate["accepted"]:
            current = context(base, features, gate["mode"])
            output[:, axis] = base[:, axis] + apply(features[:, axis], current, gate)
    return output


def cadence_comparison(model_pair, x, sid, yscale, full):
    reduced = project(model_pair, x, sid, yscale, stride=CADENCE)
    report = {}
    for name, samples, dense in zip(("hybrid", "direct"), reduced, full, strict=True):
        reference = dense[::CADENCE]
        np.testing.assert_allclose(samples, reference, atol=2e-6, rtol=2e-6)
        diff = np.abs(samples-reference)
        report[name] = dict(rows=len(reference), max_abs=float(diff.max()), changed=int(np.count_nonzero(diff)))
    return report


def assemble(out, data, cache, checkpoints, adapter, motion, teacher_forest=None, check_cadence=False):
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(2)
    model_pair = tuple(model(checkpoints/name, CPU) for name in ("first", "direct"))
    evidence = {}
    for sid, s in enumerate(SESSIONS):
        rec = load_recording(data/f"{s}.npz")
        yscale, = read(cache/f"{s}-scale.npz", ("yscale",))
        vi, _, vy = rec["val"]
        vbase, paired = read(adapter/f"{s}-val.npz", ("base", "paired"))
        vcache, = read(cache/f"{s}-val-yz.npz", ("base",))
        np.testing.assert_array_equal(vbase.astype(np.float32), vcache)
        if any(a.shape != (len(vi), 2) for a in (vbase, paired)):
            raise ValueError(f"Teacher anchor must have one pair per validation bin in {s}")
        vx = np.load(cache/f"{s}-val-x.npy", mmap_mode="r")
        vh, vd = project(model_pair, vx, sid, yscale)
        # Keep the integer-reference calibration's float32 add/subtract order.
        full, prior, gates = paired_coefficients(paired, vcache, vy, vh+vcache, (vd-vcache)+vcache)
        policy = dict(prior=prior.tolist(), gates=gates)
        (out/f"{s}-regime.json").write_text(json.dumps(policy, indent=2)+"\n")
        subsets = {}
        for part, (index, _, _) in rec.items():
            x = vx if part=="val" else np.load(cache/f"{s}-{part}-x.npy", mmap_mode="r")
            base, = read(cache/f"{s}-{part}-yz.npz", ("base",))
            mi, earlier = read(motion/f"{s}-{part}.npz", ("index", "motion"))
            sample_index = index[::CADENCE]
            np.testing.assert_array_equal(sample_index, mi)
            if len(x) != len(index) or base.shape != (len(index), 2):
                raise ValueError(f"Teacher cache and masked recording differ for {s} {part}")
            h, d = (vh, vd) if part=="val" else project(model_pair, x, sid, yscale)
            if check_cadence:
                subsets[part] = cadence_comparison(model_pair, x, sid, yscale, (h, d))
            baseline = base.astype(np.float64)
            features = np.stack((h, d-baseline), axis=2)
            # Gate causality is defined in native bins. Sample the complete causal
            # gate stream only after applying its native-bin history.
            network = apply_regimes(baseline, features, prior, gates)
            composite = network[::CADENCE] + (earlier-baseline[::CADENCE])
            if part=="train":
                np.savez_compressed(out/f"{s}-observer-train.npz", index=sample_index, teacher=composite)
            else:
                residual = full[::CADENCE]-vbase[::CADENCE]
                exact = full[::CADENCE]+(earlier-vbase[::CADENCE])
                np.testing.assert_allclose(composite, exact, atol=3e-5, rtol=1e-5)
                if teacher_forest is not None:
                    indices, pop, scalar = read(teacher_forest/f"{s}-val-deltas.npz",
                                                ("index", "population_delta", "scalar_delta"))
                    np.testing.assert_array_equal(sample_index, indices)
                    exact = exact + .5*np.stack((pop, scalar), axis=2).sum(2) + .125*residual
                    np.savez_compressed(out/f"{s}-observer-val.npz", index=sample_index, teacher=exact)
            np.savez_compressed(out/f"{s}-{part}.npz", index=sample_index, composite=composite,
                                hybrid=h[::CADENCE], direct=d[::CADENCE], motion=earlier)
        if check_cadence:
            evidence[s] = subsets
        print(s, "masked CPU teacher predictions generated", flush=True)
    if evidence:
        (out/"cadence-check.json").write_text(json.dumps(evidence, indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="phase",required=True)
    prepare=sub.add_parser("prepare")
    train=sub.add_parser("train")
    run=sub.add_parser("assemble")
    for s in (prepare,train,run):
        s.add_argument("--out",type=Path,required=True)
    for s in (prepare,run):
        s.add_argument("--masked-data",type=Path,required=True)
        s.add_argument("--adapter",type=Path,required=True)
    for s in (train,run):
        s.add_argument("--cache",type=Path,required=True)
    train.add_argument("--kind",choices=("first","direct"),required=True)
    run.add_argument("--checkpoints",type=Path,required=True)
    run.add_argument("--motion",type=Path,required=True)
    run.add_argument("--teacher-forests",type=Path)
    run.add_argument("--check-cadence",action="store_true")
    args=parser.parse_args()
    if args.phase=="prepare":
        prepare_cache(args.out,args.masked_data,args.adapter)
    elif args.phase=="train":
        fit_checkpoint(args.cache,args.out,args.kind)
    else:
        assemble(args.out,args.masked_data,args.cache,args.checkpoints,args.adapter,args.motion,args.teacher_forests,args.check_cadence)
