"""Regenerate the dense state and motion training target from masked recordings."""

import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from correction_fit import SESSIONS

CHANNELS = 96
SIGNALS = 226
SNN = 160
Q_IN = 5
Q_WEIGHT = 7
WIDTH = 8
FAN_IN = 24
WINDOWS = (4, 16, 64)
PER_SESSION = 192
GROUPS = 4
CORRECTION_BITS = 12
HORIZON_SAMPLES = 2
STRIDE = 4
HERE = Path(__file__).resolve().parent


def ste(x, scale, limit, low):
    rounded = (x * scale).round().clamp(low, limit) / scale
    return x + (rounded - x).detach()


class Teacher(nn.Module):
    def __init__(self, inputs, widths=(96, 40), limit=127):
        super().__init__()
        self.limit = limit
        size = (inputs, *widths, 2)
        self.layers = nn.ModuleList([nn.Linear(left, right) for left, right in zip(size, size[1:])])

    def forward(self, x):
        for layer in self.layers[:-1]:
            w = ste(layer.weight, 2**Q_WEIGHT, self.limit, -self.limit)
            b = ste(layer.bias, 2**(Q_IN + Q_WEIGHT), 32767, -32768)
            x = ste(F.linear(x, w, b).relu(), 2**Q_IN, 127, 0)
        layer = self.layers[-1]
        return F.linear(x, ste(layer.weight, 2**Q_WEIGHT, self.limit, -self.limit),
                        ste(layer.bias, 2**(Q_IN + Q_WEIGHT), 32767, -32768))

    def export(self):
        return [dict(w=(layer.weight.detach() * 2**Q_WEIGHT).round().clamp(-self.limit, self.limit).int().tolist(),
                     b=(layer.bias.detach() * 2**(Q_IN + Q_WEIGHT)).round().clamp(-32768, 32767).int().tolist())
                for layer in self.layers]


def teacher_codes(x, fit):
    return ((x.astype(np.int32) - fit["center"]) >> fit["shift"]).clip(-127, 127).astype(np.int8)


def rounded_even(a):
    lo = a >> Q_WEIGHT
    fractional = a - (lo << Q_WEIGHT)
    half = 2 ** (Q_WEIGHT - 1)
    return lo + ((fractional > half) | ((fractional == half) & ((lo & 1) == 1)))


def teacher_output(codes, model):
    x = codes.astype(np.int64)
    for layer in model["layers"][:-1]:
        x = rounded_even(x @ np.asarray(layer["w"]).T + layer["b"]).clip(0, 127)
    layer = model["layers"][-1]
    raw = x @ np.asarray(layer["w"]).T + layer["b"]
    return (raw << model["out_shift"]) >> (Q_IN + Q_WEIGHT)


def fit_teacher(x, y, seed, widths=(96, 40), limit=127):
    norm = dict(center=np.rint(x.mean(0)).astype(int).tolist(),
                shift=np.ceil(np.log2(x.std(0).clip(12) / 12)).astype(int).tolist(),
                out_shift=np.ceil(np.log2(y.std(0).clip(1))).astype(int).tolist())
    codes = teacher_codes(x, norm)
    X = torch.from_numpy(codes.astype(np.float32)) / (2**Q_IN)
    Y = torch.from_numpy((y / np.exp2(norm["out_shift"])).astype(np.float32))
    torch.manual_seed(seed)
    rng = torch.Generator().manual_seed(seed + 2)
    model = Teacher(X.shape[1], widths, limit)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0011, weight_decay=.05)
    for _ in range(1000):
        idx = torch.randint(len(X), (512,), generator=rng)
        optimizer.zero_grad(set_to_none=True)
        loss = (model(X[idx]) - Y[idx]).square().mean()
        loss.backward()
        optimizer.step()
    norm["layers"] = model.export()
    expected = (model(X[:1024]).detach().numpy() * np.exp2(norm["out_shift"])).astype(float)
    np.testing.assert_array_equal(teacher_output(codes[:1024], norm), np.floor(expected).astype(np.int64))
    return norm


def causal_counts(events, stride):
    """Included window endpoints are at the current output bin."""
    cumulative = np.empty((len(events) + 1, CHANNELS), dtype=np.int32)
    cumulative[0] = 0
    np.cumsum(events, axis=0, dtype=np.int32, out=cumulative[1:])
    end = np.arange(1, len(events) + 1, stride)
    result = np.empty((len(end), len(WINDOWS), CHANNELS), np.uint8)
    for i, window in enumerate(WINDOWS):
        result[:, i] = cumulative[end] - cumulative[np.maximum(0, end - window)]
    return result


def straight_through(value, quantized):
    return quantized.detach() + (value - value.detach())


def quantize_projection(value, prune):
    magnitude = value.abs()
    magnitude = torch.where(magnitude < 0.5, 0,
                            torch.where(magnitude < 1.5, 1, torch.where(magnitude < 3, 2, 4))).to(value.dtype)
    if prune:
        largest = value.abs().topk(FAN_IN, dim=0).indices
        active = torch.zeros_like(value).scatter_(0, largest, 1)
        magnitude *= active
    return magnitude * value.sign()


class MotionCode(nn.Module):
    def __init__(self, inputs=CHANNELS, auxiliary=False):
        super().__init__()
        self.projection = nn.Parameter(torch.randn(inputs, WIDTH) * .50)
        outputs = 4 if auxiliary else 2
        self.readout = nn.Parameter(torch.zeros(len(SESSIONS), 5 * WIDTH, outputs))
        self.bias = nn.Parameter(torch.zeros(len(SESSIONS), outputs))

    def forward(self, counts, session, prune):
        projection = straight_through(self.projection, quantize_projection(self.projection, prune))
        accum = counts.float() @ projection
        views = accum * torch.tensor([4., 1., .25], dtype=accum.dtype).view(1, 3, 1)
        views = straight_through(views, views.floor())
        # Acceleration and sustained change are distinct causal band contrasts.
        fast = (views[:, 0] - views[:, 1]).clamp(-63, 63)
        medium = (views[:, 1] - views[:, 2]).clamp(-63, 63)
        steady = views[:, 2].clamp(-63, 63)
        cross = (fast * medium) / 32
        context = (medium * steady) / 32
        cross = straight_through(cross, cross.floor()).clamp(-63, 63)
        context = straight_through(context, context.floor()).clamp(-63, 63)
        expanded = torch.cat((fast, medium, steady, cross, context), dim=1)
        weights = straight_through(self.readout * 128, (self.readout * 128).round().clamp(-127, 127))
        bias = straight_through(self.bias * 4096, (self.bias * 4096).round().clamp(-32768, 32767))
        return (torch.bmm(expanded[:, None, :], weights[session]).squeeze(1) + bias[session]) / 4096

    def freeze(self):
        return {
            "projection": quantize_projection(self.projection.detach(), True).int().tolist(),
            "readout": (self.readout.detach()[:, :, :2] * 128).round().clamp(-127, 127).int().tolist(),
            "bias": (self.bias.detach()[:, :2] * 4096).round().clamp(-32768, 32767).int().tolist(),
        }


def integer_code(counts, params, session):
    proj = np.asarray(params["projection"], dtype=np.int32)
    accumulator = counts.astype(np.int32) @ proj
    recent = accumulator[:, 0] << 2
    middle = accumulator[:, 1]
    older = accumulator[:, 2] >> 2
    fast = (recent - middle).clip(-63, 63)
    medium = (middle - older).clip(-63, 63)
    steady = older.clip(-63, 63)
    cross = ((fast * medium) >> 5).clip(-63, 63)
    context = ((medium * steady) >> 5).clip(-63, 63)
    expanded = np.concatenate((fast, medium, steady, cross, context), axis=1)
    return expanded @ np.asarray(params["readout"][session], dtype=np.int32) + np.asarray(params["bias"][session], np.int32)


def residuals(blocks, anchor):
    y = np.concatenate([b["truth"] for b in blocks])
    raw = np.concatenate([b["baseline"][anchor][0] for b in blocks])
    a, b = blocks[0]["baseline"][anchor][1:]
    scales = np.ceil(np.log2((np.std(y, axis=0) / np.abs(a)).clip(1))).astype(np.int64)
    y = (y - b) / a - raw
    return y.astype(np.float32) / (2 ** scales).astype(np.float32), scales


def auxiliary_targets(blocks, anchor, scale):
    changes = []
    masks = []
    for block in blocks:
        y = block["truth"]
        gain = block["baseline"][anchor][1]
        future_delta = np.zeros_like(y, dtype=np.float32)
        valid = np.zeros(len(y), dtype=np.float32)
        future_delta[:-HORIZON_SAMPLES] = (y[HORIZON_SAMPLES:] - y[:-HORIZON_SAMPLES]) / (gain * 2 ** scale)
        valid[:-HORIZON_SAMPLES] = 1
        changes.append(future_delta)
        masks.append(valid)
    return torch.from_numpy(np.concatenate(changes)), torch.from_numpy(np.concatenate(masks))


def train(blocks, anchor, robust, steps, seed, aux_weight=0):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed + 1)
    model = MotionCode(auxiliary=aux_weight > 0)
    optimizer = torch.optim.AdamW([
        {"params": [model.projection], "lr": 0.012},
        {"params": [model.readout, model.bias], "lr": .007},
    ], weight_decay=.015)
    arrays, outputs, scale_bits, groups, auxiliary = [], [], [], [], []
    for chain in blocks:
        train_y, scale = residuals(chain, anchor)
        arrays.append(torch.from_numpy(np.concatenate([part["count"] for part in chain])))
        outputs.append(torch.from_numpy(train_y))
        scale_bits.append(scale.tolist())
        groups.append(np.array_split(np.arange(len(train_y)), GROUPS))
        if aux_weight:
            auxiliary.append(auxiliary_targets(chain, anchor, scale))
    per_group = PER_SESSION // GROUPS
    losses = torch.zeros((len(SESSIONS), GROUPS))
    ids = torch.arange(len(SESSIONS)).repeat_interleave(PER_SESSION)
    for step in range(steps):
        inputs, y, shifts, masks = [], [], [], []
        for sid, cohort in enumerate(groups):
            indices = np.concatenate([rng.choice(group, per_group) for group in cohort])
            inputs.append(arrays[sid][indices])
            y.append(outputs[sid][indices])
            if aux_weight:
                shifts.append(auxiliary[sid][0][indices])
                masks.append(auxiliary[sid][1][indices])
        y = torch.cat(y)
        yhat = model(torch.cat(inputs), ids, prune=step >= steps // 5)
        # Scale axes by their masked motion variance. Group weights follow excess residual loss,
        # so an intrinsically difficult window does not dominate simply for having a bigger error.
        err = (yhat[:, :2] - y).square().mean(dim=1).reshape(len(SESSIONS), GROUPS, per_group)
        base_err = y.square().mean(dim=1).reshape_as(err)
        delta = (err - base_err).mean(dim=-1)
        losses = .97 * losses + .03 * delta.detach()
        likelihood = torch.softmax((losses * 110).flatten(), dim=0).reshape_as(losses)
        fit = (.5 * err.mean() + .5 * torch.sum(likelihood * err.mean(dim=-1))) if robust else err.mean()
        if aux_weight:
            valid = torch.cat(masks)
            shape_loss = (yhat[:, 2:] - torch.cat(shifts)).square().mean(dim=-1)
            fit = fit + aux_weight * (shape_loss * valid).sum() / valid.sum()
        optimizer.zero_grad()
        fit.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
        optimizer.step()
        with torch.no_grad():
            model.projection.clamp_(-4, 4)
            for group, lr in zip(optimizer.param_groups, (.012, .007)):
                group["lr"] = lr * (0.35 + 0.65 * (.5 + .5 * np.cos(np.pi * step / steps)))
        if (step + 1) % 400 == 0:
            print(f"{anchor} robust={robust}, step {step + 1:4d}, batch normalized MSE {err.mean():.6f}", flush=True)
    fit = model.freeze()
    fit["raw_shift"] = scale_bits
    for i, x in enumerate(arrays):
        codes = x[:1024].numpy()
        with torch.no_grad():
            prediction = model(x[:1024], torch.full((len(codes),), i, dtype=torch.long), prune=True)
        np.testing.assert_array_equal(integer_code(codes, fit, i), (prediction[:, :2].numpy() * 4096).astype(np.int32))
    return fit


def candidate_raw(params, data, anchor, sid, reduction):
    raw, a, b = data["baseline"][anchor]
    count = data["count"]
    corr = np.concatenate([integer_code(count[i:i + 8192], params, sid) for i in range(0, len(count), 8192)])
    if reduction == 2:
        # Clock the motion code every two bins and hold it on the following bin. Fit is unchanged.
        corr[1::2] = corr[0:len(corr) - 1:2]
    correction = (corr.astype(np.int64) << np.asarray(params["raw_shift"][sid])) >> CORRECTION_BITS
    return raw, correction, a, b


def r2(predicted, target):
    return (1 - np.mean((predicted - target) ** 2, axis=0) / np.var(target, axis=0)).tolist()


def build_library(out):
    mac=sys.platform=="darwin"
    filename=out/("innovations.dylib" if mac else "innovations.so")
    flags=["-dynamiclib"] if mac else ["-shared","-fPIC"]
    subprocess.run(["cc","-O3","-std=c11",*flags,str(HERE/"innovations.c"),"-o",str(filename)],check=True)
    library=ctypes.CDLL(str(filename.resolve()))
    library.capture_innovations.argtypes=[ctypes.c_int]*3+[ctypes.c_void_p]*9
    library.capture_innovations.restype=None
    library.innovation_features.argtypes=[ctypes.c_int]*3+[ctypes.c_void_p]*2
    library.innovation_features.restype=None
    return library


def read(path):
    with np.load(path,allow_pickle=False) as archive:
        return dict(archive)


def native_record(session, part, recording, core, model, memory, lib):
    data=recording
    index=data[f"ind_{part}"]
    events=np.ascontiguousarray(data["spikes"][index],dtype=np.uint8)
    truth=data["vel"][index].astype(np.float64)[::STRIDE]
    full=read(core/f"{session}-{part}-add_e5_adapter.npz")
    native=read(core/f"{session}-{part}-states.npz")
    np.testing.assert_array_equal(index, full["index"])
    np.testing.assert_array_equal(index, native["index"])
    arrays=[np.ascontiguousarray(model[x],dtype=np.int8) for x in ("W1","Wr","B","k1")]
    projections=[np.ascontiguousarray(bank.get(f"{session}__Win",bank["Win"]),dtype=np.int8) for bank in memory]
    thresholds=[int(bank[f"{session}__th"]) for bank in memory]
    if [m.shape for m in projections]!=[(97,32),(97,32)]:
        raise ValueError("Dense motion teacher needs the two original 32-input memory projections")
    states=np.empty((len(events),SIGNALS),dtype=np.int8)
    raster=np.empty((len(events),SNN),dtype=np.uint8)
    lib.capture_innovations(len(events),*thresholds,
                            *(m.ctypes.data for m in (events,*arrays,*projections,states,raster)))
    np.testing.assert_array_equal(native["snn"],raster)
    basis=np.empty((len(truth),3*SIGNALS),dtype=np.int16)
    lib.innovation_features(len(events),SIGNALS,STRIDE,states.ctypes.data,basis.ctypes.data)
    return dict(index=index[::STRIDE], events=events, innov=basis, labels=truth,
                full=full["raw"][::STRIDE], full_map=np.column_stack((full["a"],full["b"])))


def native_inputs(masked_data, core, upstream, out):
    helper=build_library(out)
    memory=[read(upstream/f"{bank}.npz") for bank in ("mem_a","mem_b")]
    for s in SESSIONS:
        recording=read(masked_data/f"{s}.npz")
        hidden=recording["ind_test"]
        if recording["spikes"][hidden].any() or not np.isnan(recording["vel"][hidden]).all():
            raise ValueError(f"Unmasked developer evaluation split in {s}")
        model=read(upstream/s/"model.npz")
        yield s, {part:native_record(s,part,recording,core,model,memory,helper)
                  for part in ("train","val")}


def motion_blocks(src, out):
    result=[]
    dense={}
    index={}
    for sid,(session,sets) in enumerate(src):
        tr,va=[sets[k] for k in ("train","val")]
        a,b=tr["full_map"].T
        np.testing.assert_array_equal(tr["full_map"],va["full_map"])
        target=np.concatenate([(p["labels"]-b)/a-p["full"] for p in (tr,va)])
        x=np.concatenate([p["innov"] for p in (tr,va)])
        fit=fit_teacher(x,target,seed=2853+sid)
        dense[session]=fit
        result.append([])
        for part,p in sets.items():
            blocks=p["innov"]
            correction=np.concatenate([teacher_output(teacher_codes(blocks[i:i+8192],fit),fit)
                                       for i in range(0,len(blocks),8192)])
            raw=p["full"]+correction//4
            counts=causal_counts(p["events"],STRIDE)
            result[-1].append(dict(count=counts,truth=p["labels"],baseline={"full":(raw,a,b)}))
            index[(session,part)]=p["index"]
        print(session,"dense native motion readout fitted",flush=True)
    (out/"dense-heads.json").write_text(json.dumps(dense,indent=2)+"\n")
    return result,index


def fit_motion(sources,out):
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    blocks,index=motion_blocks(sources,out)
    model={mode:train(blocks,"full",mode=="robust",1600,seed=4001,aux_weight=.35)
           for mode in ("ordinary","robust")}
    trials=[]
    for mode,params in model.items():
        val=[]
        for sid, chain in enumerate(blocks):
            d=chain[1]
            raw,fix,a,b=candidate_raw(params,d,"full",sid,1)
            val.append((raw,fix,a,b,d["truth"]))
        for gain in (1,2,4):
            votes=[r2((r+f//gain)*a+b,y) for r,f,a,b,y in val]
            trials.append(dict(mode=mode,denominator=gain,mean=float(np.mean(votes))))
    choice=max(trials,key=lambda row:row["mean"])
    (out/"motion-model.json").write_text(json.dumps(dict(selected=choice,all_trials=trials,models=model),indent=2)+"\n")
    for sid,s in enumerate(SESSIONS):
        for phase,data in zip(("train","val"),blocks[sid],strict=True):
            raw,fix,a,b=candidate_raw(model[choice["mode"]],data,"full",sid,1)
            pred=(raw+fix//choice["denominator"])*a+b
            np.savez_compressed(out/f"{s}-{phase}.npz",index=index[(s,phase)],motion=pred)
    print(choice,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked-data",type=Path,required=True)
    parser.add_argument("--core",type=Path,required=True)
    parser.add_argument("--upstream-models",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    fit_motion(native_inputs(args.masked_data,args.core,args.upstream_models,args.out),args.out)
