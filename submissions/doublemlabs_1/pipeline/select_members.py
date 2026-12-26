#!/usr/bin/env python3
"""Join chosen members of several snn_train.py runs into one checkpoint for fit.py.

Usage: select_members.py <out.pt> <model.pt>:<member> <model.pt>:<member> ...
"""
import sys

import torch

parts = [p.rsplit(":", 1) for p in sys.argv[2:]]
source = {p: torch.load(p, map_location="cpu", weights_only=True) for p, _ in parts}
params = {k: torch.stack([source[p]["params"][k][int(m)] for p, m in parts]) for k in ("w1", "wr", "bias")}
torch.save({"params": params, "k1": torch.stack([source[p]["k1"][int(m)] for p, m in parts])}, sys.argv[1])
print("members", " ".join(sys.argv[2:]))
