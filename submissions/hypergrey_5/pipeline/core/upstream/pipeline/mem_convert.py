"""Trained memory network -> its integer model and its units on train and validation.

Usage: mem_convert.py <network .pt> <data dir> <out .npz>
Also stores the largest register values over train and validation: they set the register widths of the circuit.
"""
import sys
from pathlib import Path

import numpy as np
import torch

from mem_model import SESSIONS, convert, pace, per_bin, replay, threshold

ck = torch.load(sys.argv[1], map_location="cpu", weights_only=True); data = Path(sys.argv[2]); steps = []
for s in SESSIONS:
    with np.load(data / f"{s}.npz") as d: X = (d["spikes"][:int(d["ind_val"][-1]) + 1] > 0).astype(np.int32)
    th = threshold(ck["args"]["E"], X); steps.append((s, len(X), th, *pace(X, th)))
q = convert({k: v.double().numpy() for k, v in ck["state"].items()}, ck["args"], np.mean([A.mean(0) for _, _, _, A, _ in steps], 0))
out, top = {}, {}
for s, n, th, A, e in steps:
    out[f"{s}__units"] = per_bin(replay(q, A, top), e, n); out[f"{s}__th"] = th
    print(s, "events per step", th, "steps", len(e), flush=True)
print("largest register values", top)
np.savez_compressed(sys.argv[3], **q, **{"max_" + k: v for k, v in top.items()}, **out)
