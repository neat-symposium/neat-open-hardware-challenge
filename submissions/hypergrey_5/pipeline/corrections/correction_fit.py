"""Regenerate the two Hyper Grey correction heads from masked intermediate arrays."""

import argparse
import ctypes as ct
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")
MODES = {"instantaneous": 0, "change-paced": 2}
TERMS = 8
AXES = 2
SELECT = (.38, .57, .78, 1.)
GAIN_CODE = np.array([0, 2, 4, 6, 8, 10, 12, 16])
MODE = "change-paced-agreement"
BUDGETS = (12, 20, 28)
WINDOW_WIDTHS = (3, 6, 12)
DELAYS = (0, 2, 4, 6, 8, 12, 16)
FOLDS = ((.57, .78), (.78, 1.0))
FRACTIONAL = 0
LANES = (0, 1, 4, 5)
TAPS = (20, 21, 40, 1)
OUTPUT_AXIS = (0, 1, 1, 1)
EVENT_TERMS = 12
EVENT_WIDTHS = (3, 12)
LIB = None


def build_observer(out):
    suffix = ".dylib" if sys.platform == "darwin" else ".so"
    binary = out / ("observer" + suffix)
    option = ["-dynamiclib"] if sys.platform == "darwin" else ["-shared", "-fPIC"]
    subprocess.run(["cc", "-O3", "-std=c11", *option, str(HERE/"observer.c"), "-o", str(binary)], check=True)
    helper = ct.CDLL(str(binary.resolve()))
    helper.causal_observer.argtypes = (ct.c_void_p, ct.c_size_t, ct.c_size_t, ct.c_int, ct.c_void_p, ct.c_void_p)
    helper.causal_observer.restype = None
    return helper


def correction(y, params, gain):
    offset = np.asarray(y, dtype=np.int64) * np.asarray(gain, dtype=np.int64)
    shift = np.asarray(params["target_shift"], dtype=np.int64) - 13
    return (offset << np.maximum(shift, 0)) >> np.maximum(-shift, 0)


def r2(truth, pred):
    return 1 - np.square(truth - pred).mean(0) / truth.var(0)


def velocity(raw, params):
    return raw * params["a"] + params["b"]


def normalization(x):
    # The RTL would subtract a single shared center and arithmetically shift.
    lo, center, hi = np.percentile(x[::4], [3, 50, 97], axis=0).round().astype(np.int64)
    distance = np.maximum(np.maximum(center - lo, hi - center), 1)
    left_shift = np.floor(np.log2(80 / distance)).astype(np.int64).clip(-8, 6)
    return center, left_shift


def encode(x, center, shift):
    q = x.astype(np.int32) - center.astype(np.int32)
    return ((q << shift.clip(0)) >> (-shift).clip(0)).clip(-127, 127).astype(np.int8)


def fit_gain(truth, base, model_y, params, route):
    gain = np.zeros((3, 2), dtype=np.int64)
    # Gain is restricted to the shared causal switch already in the decoder.
    for arm in range(len(gain)):
        select = (route == arm)
        errors = [np.square(truth[select] - velocity(base[select] + correction(model_y[select], params, n), params))
                  .sum(axis=0) for n in GAIN_CODE]
        gain[arm] = GAIN_CODE[np.argmin(errors, axis=0)]
    return gain


def features(code, stride, mode):
    value = np.ascontiguousarray(code, dtype=np.int8)
    buf = np.empty(((len(value) + stride - 1)//stride,24), dtype=np.int16)
    counts = np.zeros(8, dtype=np.uint64)
    LIB.causal_observer(value.ctypes.data,len(value),stride,MODES[mode],buf.ctypes.data,counts.ctypes.data)
    return buf, counts


def event_oracle(code):
    history = []
    fast = np.zeros(8, dtype=int)
    slow = np.zeros(8, dtype=int)
    age = np.zeros(8, dtype=int)
    old = np.zeros(8, dtype=int)
    def cut(x, q):
        return np.sign(x) * (np.abs(x) >> q)
    for current in code.astype(int):
        d = current - old
        active = d != 0
        fast_d = cut(fast, sum((age >= b).astype(int) for b in (2,6,14,28))) * (age < 48)
        slow_d = cut(slow, sum((age >= b).astype(int) for b in (6,16,32,48))) * (age < 63)
        fast[active] = (cut(fast_d[active],1) + 2*d[active]).clip(-255,255)
        slow[active] = (slow_d[active] - cut(slow_d[active],2) + d[active]).clip(-255,255)
        fast_d[active] = fast[active]
        slow_d[active] = slow[active]
        age = np.where(active,0,np.minimum(age+1,63))
        old = current
        history.append(np.r_[current,fast_d,slow_d])
    return np.asarray(history,dtype=np.int16)


def verify():
    rng = np.random.default_rng(6004)
    x = rng.integers(-127,128,(432,8),dtype=np.int8)
    x[100:240] = x[99]
    base, _ = features(x,1,"change-paced")
    np.testing.assert_array_equal(base,event_oracle(x))
    changed = x.copy()
    changed[317:] = 0
    replay, _ = features(changed,1,"change-paced")
    np.testing.assert_array_equal(base[:317],replay[:317])


def design(row, model, mode):
    x = encode(row["source"],model["dot_center"],model["dot_shift"])
    operation = mode.removesuffix("-agreement")
    vals, cnt = features(x, row["stride"], operation)
    if operation != mode:
        level, fast, slow = (a.reshape(len(vals),4,2) for a in np.split(vals.astype(np.int32),3,axis=1))
        peers = fast.sum(axis=1,keepdims=True) - fast
        baseline_direction = row["control"][:,None,:] >= 0
        agree = (fast >= 0) == (peers >= 0)
        follows_motion = (fast >= 0) == baseline_direction
        # These are conditional gates of existing terms. Runtime uses a sign comparison and a mux.
        extras = (np.where(agree,fast,0), np.where(agree,0,fast),
                  np.where(follows_motion,slow,0), np.where(follows_motion,0,slow))
        vals = np.column_stack((vals, *(v.reshape(len(vals),8) for v in extras))).astype(np.int16)
    return vals,cnt


def normalize(train, val, mode):
    # Only the original masked training block calibrates feature scales.
    dc, ds = normalization(np.concatenate([t["source"][::16] for t in train]))
    fit = dict(dot_center=dc,dot_shift=ds)
    history = [design(t,fit,mode)[0] for t in (*train,*val)]
    center, shift = normalization(np.concatenate([h[::8] for h in history[:len(train)]]))
    fit |= dict(center=center, shift=shift)
    for r,x in zip((*train,*val),history,strict=True):
        r["norm"] = encode(x,center,shift)
    return fit


def observer_target(row, mixing):
    p = row["params"]
    prior = velocity(row["control"],p)
    data = mixing*row["truth"] + (1-mixing)*row["teacher"]
    return (data-prior) * (1024/(p["a"]*np.exp2(p["target_shift"])))


def choose_support(train, mixing, alpha):
    width = train[0]["norm"].shape[1]
    combined = np.zeros((width,AXES))
    for r in train:
        x = r["norm"][::3].astype(np.float64)
        y = observer_target(r,mixing)[::3]
        x -= x.mean(0)
        y -= y.mean(0)
        scale = np.maximum(1.,x.std(0))
        x /= scale
        M = x.T@x/len(x) + alpha*np.eye(width)
        rhs = x.T@y/len(x)
        beta = np.linalg.solve(M,rhs)
        combined += np.abs(beta) / np.maximum(1.,np.abs(beta).max(0))
    return np.argsort(combined,axis=0,kind="stable")[-TERMS:]


def fit_weights(train, val, mixing, alpha, support, fractional, weight_limit=127):
    w, b = [], []
    n = len(val["truth"])
    all_inputs = np.concatenate((train["norm"][::2],val["norm"][:int(SELECT[0]*n):2])).astype(np.float64)
    soft = np.concatenate((observer_target(train,mixing)[::2],observer_target(val,mixing)[:int(SELECT[0]*n):2]))
    for axis, chosen in enumerate(support.T):
        active = chosen >= 0
        x = all_inputs[:,chosen[active]]
        avg = x.mean(0)
        y = soft[:,axis]
        xx, yy = x-avg, y-y.mean()
        gram = xx.T @ xx
        gram.flat[::len(avg)+1] += alpha * np.maximum(gram.diagonal(),1.e-4)
        beta = np.linalg.solve(gram,xx.T @ yy)
        weights = np.rint(beta * (1 << fractional)).clip(-weight_limit,weight_limit).astype(np.int8)
        offset = np.rint(y.mean() * (1 << fractional) - avg @ weights).clip(-32768,32767).astype(np.int32)
        padded = np.zeros(len(chosen), dtype=np.int8)
        padded[active] = weights
        w.append(padded)
        b.append(offset)
    return dict(w=np.asarray(w),b=np.asarray(b),support=support,fractional=np.asarray(fractional,dtype=np.int32))


def integer(values, model):
    levels = []
    for axis, columns in enumerate(model['support'].T):
        active = columns >= 0
        levels.append(values[:, columns[active]].astype(np.int32) @ model['w'][axis, active] + model['b'][axis])
    return np.column_stack(levels) >> model.get('fractional', 0)


def masked_scores(r, code):
    base, p, y, regime = (r[key] for key in ("control","params","truth","regime"))
    a,b,c,d = [int(f*len(y)) for f in SELECT]
    gain = fit_gain(y[a:b],base[a:b],code[a:b],p,regime[a:b])
    out = base + correction(code,p,gain[regime])
    scores = [r2(y[f],velocity(out[f],p)) - r2(y[f],velocity(base[f],p))
              for f in (slice(b,c),slice(c,d))]
    return np.asarray(scores), gain


def prefix(events):
    summed=np.empty((len(events)+1,events.shape[1]),dtype=np.int32)
    summed[0]=0
    np.cumsum(events,axis=0,dtype=np.int32,out=summed[1:])
    return summed


def lobe(P, rows, delay, width):
    end=np.maximum(rows+1-delay,0)
    boundary=np.maximum(end-width,0)
    start=np.maximum(boundary-width,0)
    return P[end] - 2 * P[boundary] + P[start]


def atoms(P, samples, current):
    rows=np.broadcast_to(samples[:,None],(len(samples),len(current)))
    addresses=np.asarray([q["ch"] for q in current])
    delay=np.asarray([q["lag"] for q in current])
    width=np.asarray([q["width"] for q in current])
    end=np.maximum(rows+1-delay,0)
    boundary=np.maximum(end-width,0)
    start=np.maximum(boundary-width,0)
    return (P[end,addresses] - 2*P[boundary,addresses] + P[start,addresses]).astype(np.int16)


def target(block,which):
    a,b=block["params"]["a"],block["params"]["b"]
    current=block["raw"]*a+b
    if which=="observed":
        return (block["truth"]-current)/a
    elif which=="mixed":
        return (.55*block["truth"]+.45*block["teacher"]-current)/a
    elif which=="teacher":
        return (block["teacher"]-current)/a
    raise ValueError(which)


def rank(data, widths=WINDOW_WIDTHS, count=None, delayed=True):
    delays = DELAYS[1:] if delayed else (0,)
    count = max(BUDGETS) if count is None else count
    support=[]
    for s,b in data.items():
        P=prefix(b["spikes"])
        n=len(b["truth"])
        r1=target(b,"observed")
        r2=target(b,"mixed")
        different=[]
        for region in np.array_split(np.arange(n),4):
            srows=region[::2]
            bins=srows*b["stride"]
            actual=np.column_stack((r1[srows],r2[srows])).astype(np.float32)
            actual-=actual.mean(axis=0)
            actual/=actual.std(axis=0).clip(.1)
            parts=[]
            for width in widths:
                same=lobe(P,bins,0,width).astype(np.float32)
                same-=same.mean(axis=0)
                zero_norm=(same**2).mean(axis=0).clip(.01)
                for delay in delays:
                    sample=lobe(P,bins,delay,width).astype(np.float32)
                    sample-=sample.mean(axis=0)
                    if delayed:
                        slope=(sample*same).mean(axis=0)/zero_norm
                        sample-=same*slope
                    sample/=np.sqrt((sample**2).mean(axis=0)).clip(.18)
                    parts.append(sample.T@actual/len(bins))
            different.append(np.stack(parts))
        support.extend(different)
        print(s,"masked coefficients gathered for whole lag population",flush=True)
    cross=np.asarray(support)
    med=np.median(cross,axis=0)
    strength=(np.abs(med)+.45*np.min(cross*np.sign(med),axis=0)).clip(0.)
    scores=strength.max(axis=2)
    shape=list(product(widths,delays))
    chosen=[]
    used=set()
    for key in np.argsort(-scores.ravel(),kind="stable"):
        atom,ch=np.unravel_index(key,scores.shape)
        objective=scores[atom,ch]
        if ch in used or objective <= 0.:
            continue
        w,l=shape[atom]
        used.add(ch)
        chosen.append(dict(ch=int(ch),lag=int(l),width=int(w),priority=float(objective)))
        if len(chosen)==count:
            break
    return chosen


def refit(x, goal, alpha, portable=False):
    features=x.astype(np.float64)
    mean=features.mean(axis=0)
    scale=features.std(axis=0).clip(.35)
    norm=(features-mean)/scale
    gram=norm.T@norm
    gram+=len(x)*alpha*np.eye(len(scale))
    beta=np.linalg.solve(gram,norm.T@(goal-goal.mean(axis=0)))/scale[:,None]
    shift=np.floor(np.log2(31/np.abs(beta).max(axis=0).clip(1e-8))).clip(-7 if portable else -15,
                                                                    0 if portable else 15).astype(np.int64)
    code=np.rint(beta*np.exp2(shift)).clip(-31,31).astype(np.int64)
    approx=adjust(x,dict(code=code,shift=shift,bias=0))
    bias=np.rint((goal-approx).mean(axis=0)).astype(np.int64)
    if portable:
        bias = bias.clip(-32768, 32767)
    return dict(code=code.tolist(),shift=shift.tolist(),bias=bias.tolist())


def adjust(x,p):
    sum_=x.astype(np.int64)@np.asarray(p["code"],dtype=np.int64)
    sh=np.asarray(p["shift"],dtype=np.int64)
    return ((sum_<<np.maximum(-sh,0))>>np.maximum(sh,0))+p["bias"]


def tune(block,update):
    n=len(update)
    s=slice(int(.38*n),int(.57*n))
    residual=target(block,"observed")[s]
    col=update[s].astype(np.float64)
    alpha=(col*residual).sum(axis=0)/(col**2).sum(axis=0).clip(1.)
    return np.rint(alpha.clip(0.,1.25)*8).astype(np.int64)


def return_score(b,change,gain,keep):
    raw=b["raw"]+((change*np.asarray(gain,dtype=np.int64))>>3)
    result=raw*b["params"]["a"]+b["params"]["b"]
    return np.stack([r2(b["truth"][sel],result[sel]) for sel in keep])


def masked_slices(n):
    return [slice(int(p*n),int(q*n)) for p,q in FOLDS]


def complexity(chosen,states,mode):
    count=len(chosen)
    span=sum(1+a["lag"]+2*a["width"] for a in chosen)
    taps=[2+a["width"].bit_length() for a in chosen]
    offset=max(a["lag"]+2*a["width"] for a in chosen)
    return dict(mode=mode,electrodes=count,max_event_history_bins=offset,history_bits_per_lane_implementation=span,
                ring_bits_equal_depth=count*(offset+1),difference_accumulator_bits=sum(taps),
                signed_coefficient_bits_per_session=count*2*6,maximum_projection_terms=2*count,
                busy_serial_cycles_per_bin=3*count+2*count+4,
                max_readout_nonzeros=max(np.count_nonzero(e["weight"]["code"]) for e in states.values()))


def fit_event(out, A, B):
    chosen=rank(A)
    assert len(chosen)>=max(BUDGETS)
    previous={s:return_score(b,np.zeros_like(b["raw"]),[0,0],masked_slices(len(b["raw"]))) for s,b in B.items()}
    plans={}
    results=[]
    for mode in ("delayed","zero_delay"):
        shape=chosen if mode=="delayed" else [{**a,"lag":0} for a in chosen]
        storage={}
        for s in SESSIONS:
            rows=[]
            for split in (A[s],B[s]):
                idx=np.arange(len(split["raw"]))*split["stride"]
                rows.append(atoms(prefix(split["spikes"]),idx,shape))
            storage[s]=rows
        for n,forms,alpha in product(BUDGETS,("observed","mixed","teacher"),(.08,.38)):
            fit_controls={}
            for s,(x,y) in storage.items():
                tr, va=A[s],B[s]
                begin=int(.38*len(y))
                joined=np.concatenate((x[::2,:n],y[:begin:2,:n]))
                desired=np.concatenate((target(tr,forms)[::2],target(va,forms)[:begin:2]))
                result=refit(joined,desired,alpha)
                applied=adjust(y[:,:n],result)
                fit_controls[s]=(result,applied,tune(va,applied))
            for policy in ("half","masked"):
                scores=[]
                local={}
                for s,(result,applied,gain) in fit_controls.items():
                    g=np.array([4,4]) if policy=="half" else gain
                    local[s]=dict(weight=result,gain=g.tolist())
                    scores.append(return_score(B[s],applied,g,masked_slices(len(applied)))-previous[s])
                outcomes=np.mean(scores,axis=(0,2))
                label=f"{mode}-n{n}-{forms}-{alpha:g}-{policy}"
                plans[label]=dict(atoms=shape[:n],coefficients=local,mode=mode,
                                  resource=complexity(shape[:n],local,mode),key=label)
                results.append(dict(key=label,replay=str(mode),masked_mean_gain=outcomes.tolist(),
                                    minimum=float(outcomes.min()),mean=float(outcomes.mean())))
        print(mode,"masked search completed",flush=True)
    ranked=sorted(results,key=lambda a:(a["minimum"],a["mean"]),reverse=True)
    picked=ranked[0]
    fixed_active=next(x for x in ranked if x["replay"]=="delayed" and x["key"].endswith("-half"))
    same=next(x for x in ranked if x["key"]==fixed_active["key"].replace("delayed","zero_delay",1))
    best_fixed=dict(active_delayed=fixed_active, same_address_zero_delay=same)
    for name in ("delayed","zero_delay"):
        best_fixed[f"best_{name}"]=next(a for a in ranked if a["replay"]==name)
    if picked["minimum"]>0:
        best_fixed["masked_selected"]=picked
    output=dict(protocol="Masked train selects causal ages and widths. 38% val refit, 19% gain calibration, later two folds screen.",
                tested={k:dict(**plans[v["key"]],masked=v) for k,v in best_fixed.items()},
                masked_selected=picked["key"] if picked["minimum"]>0 else None,ranked_atoms=chosen,screen=ranked)
    (out/"frozen.json").write_text(json.dumps(output,indent=2)+"\n")
    print({k:v["masked"] for k,v in output["tested"].items()},flush=True)


def pack(images,sid):
    w = np.zeros((2,56),dtype=np.int16)
    for axis, taps in enumerate(images[f"{sid}_support"].T):
        present = taps >= 0
        w[axis,taps[present]] = images[f"{sid}_w"][axis,present]
    active = set(zip(*np.nonzero(w)))
    assert active.issubset(set(zip(OUTPUT_AXIS,TAPS)))
    assert np.abs(w).max() <= 1
    ctrl = sum((int(w[axis,index]) & 3) << (2*i) for i,(axis,index) in enumerate(zip(OUTPUT_AXIS,TAPS)))
    return [ctrl, *(int(q)&65535 for q in images[f"{sid}_b"])]


def load_recording(path):
    with np.load(path, allow_pickle=False) as recording:
        spikes, truth, hidden = (recording[k] for k in ("spikes", "vel", "ind_test"))
        if np.any(spikes[hidden]) or not np.isnan(truth[hidden]).all():
            raise ValueError(f"Test samples are visible in {path}")
        return {part: (recording[f"ind_{part}"].copy(), spikes[recording[f"ind_{part}"]] != 0,
                       truth[recording[f"ind_{part}"]].astype(np.float64))
                for part in ("train", "val")}


def records(data_dir, cache_dir):
    result = {"train":{}, "val":{}}
    for session in SESSIONS:
        recording = load_recording(data_dir/f"{session}.npz")
        for part, (index, spikes, truth) in recording.items():
            path = cache_dir/f"{session}-{part}.npz"
            with np.load(path, allow_pickle=False) as npz:
                data = {k: npz[k] for k in ("index", "source", "control", "regime", "teacher", "a", "b", "target_shift")}
            stride = 4
            np.testing.assert_array_equal(data["index"], index[::stride])
            n = len(data["index"])
            if (data["source"].shape!=(len(index), 8) or
                data["regime"].shape!=(n,) or np.any((data["regime"]<0)|(data["regime"]>2)) or
                data["teacher"].shape!=(n, 2) or data["control"].shape!=(n, 2) or
                not np.isfinite(data["teacher"]).all() or not np.isfinite(truth).all()):
                raise ValueError(f"Unexpected correction cache dimensions or values in {path}")
            if any(data[k].shape!=(2,) for k in ("a", "b", "target_shift")) or not np.all(data["a"]):
                raise ValueError(f"Unexpected calibration dimensions or values in {path}")
            result[part][session] = dict(source=data["source"], control=data["control"], regime=data["regime"],
                                         teacher=data["teacher"], params={k:data[k] for k in ("a","b","target_shift")},
                                         index=index, spikes=spikes, truth=truth[::stride], stride=stride)
    return result


def compact_support():
    support = np.full((3, AXES), -1, dtype=np.int64)
    for axis in range(AXES):
        taps = [tap for tap_axis, tap in zip(OUTPUT_AXIS, TAPS) if tap_axis == axis]
        support[:len(taps),axis] = taps
    return support


def legal_observer(head):
    choices = set(zip(OUTPUT_AXIS, TAPS))
    for axis, taps in enumerate(head['support'].T):
        for tap, weight in zip(taps, head['w'][axis], strict=True):
            if weight and ((axis, int(tap)) not in choices or abs(int(weight)) > 1):
                return False
    return True


def fit_observer(out, train, val, portable=False):
    train, val = ([r[s] for s in SESSIONS] for r in (train,val))
    verify()
    scalers = normalize(train, val, MODE)
    trials = []
    for mixing, alpha in product((0., .4, .85), (.07, .32)):
        variants = [('unrestricted', choose_support(train, mixing, alpha), 127)]
        if portable:
            variants.append(('compact', compact_support(), 1))
        for layout, support, limit in variants:
            heads = [fit_weights(tr, va, mixing, alpha, support, FRACTIONAL, weight_limit=limit)
                     for tr, va in zip(train, val, strict=True)]
            if portable and not all(legal_observer(head) for head in heads):
                continue
            results = [masked_scores(va, integer(va['norm'], head)) for va, head in zip(val, heads, strict=True)]
            delta = np.asarray([scores for scores, _ in results]).mean(axis=(0, 2))
            summary = dict(mixing=mixing, alpha=alpha, fractional=FRACTIONAL, masked_delta=delta.tolist(),
                           gains=[gain.tolist() for _, gain in results])
            if portable:
                summary['layout'] = layout
            trials.append((summary, heads))
    spec, heads = max(trials, key=lambda x:(min(x[0]["masked_delta"]), np.mean(x[0]["masked_delta"])))
    if portable and min(spec['masked_delta']) <= 0:
        support = compact_support()
        spec = {'layout': 'bypass', 'fractional': FRACTIONAL, 'masked_delta': [0.0, 0.0],
                'gains': [[[0, 0] for _ in range(3)] for _ in SESSIONS]}
        heads = [{'support': support, 'w': np.zeros_like(support.T, dtype=np.int8),
                  'b': np.zeros(2, dtype=np.int32), 'fractional': np.asarray(0, dtype=np.int32)} for _ in SESSIONS]
    model = dict(**scalers, **{f"{sid}_{k}": v for sid, cfg in enumerate(heads) for k,v in cfg.items()})
    np.savez_compressed(out/"observer.npz", **model)
    (out/"observer.json").write_text(json.dumps(dict(selected=spec, trials=[p[0] for p in trials]),indent=2)+"\n")
    return model, spec


def after_observer(data, observer, spec):
    after = {}
    for sid, session in enumerate(SESSIONS):
        b = data[session]
        code = encode(design(b, observer, MODE)[0], observer["center"], observer["shift"])
        head = {k:observer[f"{sid}_{k}"] for k in ("w","b","support","fractional")}
        pulse = integer(code, head)
        gain = np.asarray(spec["gains"][sid])[b["regime"]]
        after[session] = {**b, "raw": b["control"] + correction(pulse, b["params"], gain)}
    return after


def image_words(observer, spec, plan):
    result = {}
    for sid, session in enumerate(SESSIONS):
        fixed = plan["coefficients"][session]
        w = fixed["weight"]
        gain = np.asarray(spec["gains"][sid]).reshape(-1)
        observer_words = [*pack(observer,sid),sum(int(v)<<(5*i) for i,v in enumerate(gain))]
        x, y = (-np.asarray(w["shift"], dtype=int)).tolist()
        if fixed["gain"] != [4, 4] or not 0 <= x <= 7 or not 0 <= y <= 7:
            raise ValueError(f"Biphasic shifts or gains outside the deployed format for {session}")
        event_words = [*((a&63)|((b&63)<<6) for a,b in w["code"]),
                       x | (y << 3), w["bias"][0]&65535, w["bias"][1]&65535]
        result[session] = {f"{start+i:04x}":f"{word:08x}" for start,words in
                           ((0x1D00,observer_words),(0x1E00,event_words)) for i,word in enumerate(words)}
    return result


def rank_portable(data, delayed):
    ranked = rank(data, widths=EVENT_WIDTHS, count=EVENT_TERMS, delayed=delayed)
    chosen = [{**atom, 'lag': 0} for atom in ranked]
    present = {atom['ch'] for atom in chosen}
    # Well-defined zero-data support for the bypass path and deterministic ties.
    for channel in range(96):
        if len(chosen) >= EVENT_TERMS:
            break
        if channel not in present:
            chosen.append({'ch': channel, 'lag': 0, 'width': EVENT_WIDTHS[0], 'priority': 0.0})
    return chosen


def fit_event_portable(out, train, val):
    previous = {sid: return_score(row, np.zeros_like(row['raw']), [0, 0], masked_slices(len(row['raw'])))
                for sid, row in val.items()}
    supports = [(name, rank_portable(train, delayed)) for name, delayed in (('direct', False), ('lag-ranked', True))]
    plans, masked = {}, []
    for ranking, support in supports:
        inputs = {}
        for sid in SESSIONS:
            inputs[sid] = [atoms(prefix(block['spikes']), np.arange(len(block['raw'])) * block['stride'], support)
                           for block in (train[sid], val[sid])]
        for target_name, alpha in product(('observed', 'mixed', 'teacher'), (.08, .38)):
            heads, scores = {}, []
            for sid in SESSIONS:
                tr, va = train[sid], val[sid]
                train_acts, val_acts = inputs[sid]
                end = int(.38 * len(val_acts))
                fit_inputs = np.concatenate((train_acts[::2], val_acts[:end:2]))
                training_target = np.concatenate((target(tr, target_name)[::2], target(va, target_name)[:end:2]))
                weights = refit(fit_inputs, training_target, alpha, portable=True)
                heads[sid] = {'weight': weights, 'gain': [4, 4]}
                prediction = adjust(val_acts, weights)
                scores.append(return_score(va, prediction, [4, 4], masked_slices(len(prediction))) - previous[sid])
            delta = np.mean(scores, axis=(0, 2))
            name = f'zero_delay-n{EVENT_TERMS}-{ranking}-{target_name}-{alpha:g}-half'
            masked_score = dict(key=name, replay='zero_delay', masked_mean_gain=delta.tolist(),
                                minimum=float(delta.min()), mean=float(delta.mean()))
            plans[name] = dict(atoms=support, coefficients=heads, mode='zero_delay', key=name,
                               masked=masked_score, resource=complexity(support, heads, 'zero_delay'))
            masked.append(masked_score)
    best = max(masked, key=lambda row: (row['minimum'], row['mean']))
    if best['minimum'] > 0:
        selected = plans[best['key']]
    else:
        support = plans[best['key']]['atoms']
        heads = {sid: {'weight': {'code': [[0, 0] for _ in range(EVENT_TERMS)], 'shift': [0, 0], 'bias': [0, 0]},
                       'gain': [4, 4]} for sid in SESSIONS}
        selected = dict(atoms=support, coefficients=heads, mode='zero_delay', key='bypass', bypass=True,
                        masked=dict(masked_mean_gain=[0.0, 0.0], minimum=0.0, mean=0.0),
                        resource=complexity(support, heads, 'zero_delay'))
    report = {'protocol': 'Fixed twelve-atom, zero-delay architecture; fit and selection use masked data only.',
              'tested': {'masked_selected': selected, 'best_active': plans[best['key']]},
              'masked_selected': selected['key'], 'screen': masked}
    (out / 'frozen.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Portable event selection', selected['key'], selected['masked'], flush=True)


def fit(out, data_dir, cache_dir, portable=False):
    global LIB
    out.mkdir(parents=True, exist_ok=False)
    LIB = build_observer(out)
    data = records(data_dir, cache_dir)
    observer, spec = fit_observer(out, data["train"], data["val"], portable=portable)
    event_fitter = fit_event_portable if portable else fit_event
    event_fitter(out, *(after_observer(data[k],observer,spec) for k in ("train","val")))
    selection = json.loads((out/"frozen.json").read_text())
    plan = selection["tested"].get("masked_selected")
    if plan is None or len(plan["atoms"]) != 12 or any(a["lag"] or a["width"] not in (3, 12) for a in plan["atoms"]):
        raise ValueError("Masked selection changed the biphasic RTL topology")
    words = image_words(observer, spec, plan)
    (out/"correction-images.json").write_text(json.dumps(words,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--masked-data", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument('--portable', action='store_true', help='Fit and select only the deployed CPU-eligible correction geometry')
    args = parser.parse_args()
    fit(args.out,args.masked_data,args.cache, portable=args.portable)
