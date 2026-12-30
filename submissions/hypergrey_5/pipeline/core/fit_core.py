#!/usr/bin/env python3
"""Generate native fixed-point state streams and joint heads from training outputs."""

import argparse
from collections import ChainMap
import ctypes
from pathlib import Path
import subprocess
import sys

import numpy as np


HERE = Path(__file__).resolve().parent
SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")


def read(path):
    with np.load(path, allow_pickle=False) as archive:
        return dict(archive)


def masked_blocks(data, session):
    row = read(data / f"{session}.npz")
    train, val, test = (row[f"ind_{name}"] for name in ("train", "val", "test"))
    if (not bool(row.get("test_labels_hidden", False))
            or not np.array_equal(np.r_[train, val, test], np.arange(len(row["spikes"])))
            or np.any(row["spikes"][test]) or not np.all(np.isnan(row["vel"][test]))):
        raise ValueError(f"Expected masked contiguous test block in {session}")
    for label, index in (("train", train), ("val", val)):
        yield label, index, np.ascontiguousarray(row["spikes"][index] > 0, dtype=np.uint8), row["vel"][index].astype(np.float64)


def memory_states(model, session, events, memory):
    threshold = int(model[f"{session}__th"])
    overrides = {key: model[f"{session}__{key}"] for key in ("Win", "off", "m") if f"{session}__{key}" in model}
    data, step = memory.pace(events, threshold)
    return memory.per_bin(memory.replay(ChainMap(overrides, model), data), step, len(events))


def spiking_kernel(out):
    library = out / "snn_history.so"
    subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-o", library, HERE / "snn_hidden.c"], check=True)
    kernel = ctypes.CDLL(str(library)).snn_hidden
    kernel.argtypes = [ctypes.c_int, *([ctypes.c_void_p] * 6)]
    kernel.restype = None
    return kernel


def spiking_states(kernel, events, model):
    arrays = [np.ascontiguousarray(model[name], dtype=np.int8) for name in ("W1", "Wr", "B", "k1")]
    if [a.shape for a in arrays] != [(96, 160), (160, 160), (160,), (160,)]:
        raise ValueError("Expected two 80-neuron upstream populations")
    raster = np.empty((len(events), 160), dtype=np.uint8)
    kernel(len(events), *(z.ctypes.data for z in (events, *arrays, raster)))
    return raster


def run(args):
    sys.path.insert(0, str(args.upstream_code))
    import fbs_int as filterbank
    import fit_joint as stock
    import mem_model as memory
    from joint_accelerator import configure

    args.out.mkdir()
    models = args.upstream_models
    bank = read(models / "fb_net.npz")
    memory_a = read(models / "mem_a.npz")
    memory_b = read(models / "mem_b.npz")
    kernel = spiking_kernel(args.out)
    e5 = read(args.e5)
    adapter = read(args.adapter) if args.adapter else None
    configure(stock, args.out)
    for i, session in enumerate(SESSIONS):
        model = read(models / session / "model.npz")
        variants = {"add_e5": ("mem_a", "mem_b", "e5")}
        if adapter is not None:
            variants["add_e5_adapter"] = ("mem_a", "mem_b", "e5", "adapter")
        parts = []
        for label, index, events, velocity in masked_blocks(args.data, session):
            states = {
                "snn": spiking_states(kernel, events, model),
                "fb": filterbank.replay(events, bank["Win"][i], bank["W1"], bank["W2"],
                                        int(bank["TH"][i])).astype(np.uint8),
                "mem_a": memory_states(memory_a, session, events, memory),
                "mem_b": memory_states(memory_b, session, events, memory),
            }
            states["e5"] = memory_states(e5, session, events, memory)
            if adapter is not None:
                states["adapter"] = memory_states(adapter, session, events, memory)
            parts.append((label, index, velocity, states))
            np.savez_compressed(args.out / f"{session}-{label}-states.npz", index=index, **states)
        train_n = len(parts[0][1])
        truth = np.concatenate([part[2] for part in parts])
        merged = {key: np.concatenate([part[3][key] for part in parts]) for key in parts[0][3]}
        for variant, memories in variants.items():
            fitted, _ = stock.fit_session(merged["snn"], merged["fb"], [merged[k] for k in memories], truth, train_n)
            np.savez_compressed(args.out / f"{session}-{variant}.npz", **fitted)
            for label, index, velocity, states in parts:
                units = np.column_stack([states["fb"], *(states[k] << stock.MEM_SHIFT for k in memories)])
                raw = stock.outputs(states["snn"], units, fitted["W2"], fitted["V"], fitted["Q"])
                np.savez_compressed(args.out / f"{session}-{label}-{variant}.npz", index=index,
                                    raw=raw, truth=velocity, a=fitted["a"], b=fitted["b"])
            print(f"{session}: generated {variant} from {len(truth):,} permitted bins", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--upstream-code", type=Path, required=True)
    parser.add_argument("--upstream-models", type=Path, required=True)
    parser.add_argument("--e5", type=Path, required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
