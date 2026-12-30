"""Build forest training features from masked recordings and fresh upstream replays."""

import argparse
import ctypes
import json
from pathlib import Path

import numpy as np

from expert_forest import SESSIONS, STRIDE, read
from fit_forest import build_library


def forest_params(raw, truth, a, b):
    error = (truth - b) / a - raw
    # The compact RTL image carries one selector bit for each input and correction shift.
    target_shift = np.rint(np.log2(error.std(0).clip(32))).astype(np.int32).clip(13, 14)
    source = raw[::16]
    center = np.rint(np.median(source, 0)).astype(np.int64)
    shift = np.rint(np.log2(source.std(0).clip(.5) / 12)).clip(11, 12).astype(np.int32)
    return dict(a=a, b=b, base_center=center, base_shift=shift, target_shift=target_shift)


def base_codes(raw, params):
    shifted = raw.astype(np.int64) - params["base_center"]
    shift = params["base_shift"]
    code = np.where(shift >= 0, shifted >> shift.clip(0), shifted << (-shift).clip(0)).clip(-63, 63)
    return np.column_stack((code, np.abs(code).max(1))).astype(np.int8)


def filter_rates(events, library):
    drive = np.ascontiguousarray(events, dtype=np.int16) * 256
    output = np.empty(((len(drive) + STRIDE - 1) // STRIDE, 5, 96), dtype=np.int16)
    library.leak_features(drive.ctypes.data, output.ctypes.data, len(drive), 96, STRIDE)
    return output


def verify_arrays(recording, native, teacher, part):
    index = recording[f"ind_{part}"]
    np.testing.assert_array_equal(native["index"], index)
    np.testing.assert_array_equal(teacher["index"], index[::STRIDE])
    for name, shape in (("raw", (len(index), 2)), ("snn", (len(index), 160)), ("mem", (len(index), 368))):
        field = native[name]
        if field.shape != shape or not np.issubdtype(field.dtype, np.integer):
            raise ValueError(f"Native {name} must be an integer array of shape {shape}")
    for name in ("composite", "hybrid", "direct", "motion"):
        field = teacher[name]
        if field.shape != (len(index[::STRIDE]), 2) or not np.isfinite(field).all():
            raise ValueError(f"Teacher {name} must contain one finite pair per sampled bin")
    if not np.isfinite(recording["vel"][index]).all():
        raise ValueError(f"Missing velocity targets in permitted block {part}")
    return index


def output_fields(native, teacher, truth, events, params, library, part):
    raw, snn, mem = (native[name][::STRIDE] for name in ("raw", "snn", "mem"))
    truth = truth[::STRIDE].astype(np.float64)
    a, b = params["a"], params["b"]
    baseline = raw * a + b
    corrected = .55 * (truth - baseline) + .45 * (teacher["composite"] - baseline)
    head_columns = (corrected, teacher["hybrid"], teacher["direct"] - baseline, teacher["motion"] - baseline)
    target = np.column_stack(head_columns) / np.tile(a * np.exp2(params["target_shift"]), 4)
    return dict(rates=filter_rates(events, library), snn=snn, mem=mem, raw=raw, truth=truth,
                base=base_codes(raw, params), target=target.astype(np.float32),
                input_events=events if part == "val" else np.empty((0, 96), dtype=bool))


def load_core(core, session, part):
    states = read(core / f"{session}-{part}-states.npz")
    head = read(core / f"{session}-{part}-add_e5.npz")
    np.testing.assert_array_equal(states["index"], head["index"])
    memory = np.column_stack([states[name] for name in ("fb", "mem_a", "mem_b", "e5")])
    return dict(index=head["index"], raw=head["raw"], a=head["a"], b=head["b"], snn=states["snn"], mem=memory)


def prepare(recordings, core, teachers, out, cc):
    out.mkdir(parents=True, exist_ok=False)
    library = ctypes.CDLL(str(build_library("leak", out, cc)))
    library.leak_features.argtypes = [ctypes.c_void_p] * 2 + [ctypes.c_size_t] * 3
    library.leak_features.restype = None
    for session in SESSIONS:
        recording = read(recordings / f"{session}.npz")
        hidden = recording["ind_test"]
        if recording["spikes"][hidden].any() or not np.isnan(recording["vel"][hidden]).all():
            raise ValueError(f"The recording contains unmasked held-out data: {session}")
        params = None
        for part in ("train", "val"):
            native = load_core(core, session, part)
            teacher = read(teachers / f"{session}-{part}.npz")
            index = verify_arrays(recording, native, teacher, part)
            truth = recording["vel"][index].astype(np.float64)
            events = recording["spikes"][index] != 0
            if part == "train":
                a, b = native["a"], native["b"]
                if np.shape(a) != (2,) or np.shape(b) != (2,) or not np.isfinite(np.r_[a, b]).all() or (a == 0).any():
                    raise ValueError(f"Invalid native affine calibration: {session}")
                params = forest_params(native["raw"], truth, a, b)
                np.savez(out / f"{session}-params.npz", **params)
            result = output_fields(native, teacher, truth, events, params, library, part)
            np.savez(out / f"{session}-{part}.npz", **result)
            print(session, part, len(index), flush=True)
    scope = dict(splits=["train", "val"], sample_period_bins=STRIDE,
                 streams=["mixed_truth", "hybrid", "direct", "motion"])
    (out / "scope.json").write_text(json.dumps(scope, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recordings", type=Path, required=True)
    parser.add_argument("--core", type=Path, required=True, help="Fresh masked outputs from fit_core.py")
    parser.add_argument("--teachers", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    args = parser.parse_args()
    prepare(args.recordings, args.core, args.teachers, args.out, args.cc)


if __name__ == "__main__":
    main()
