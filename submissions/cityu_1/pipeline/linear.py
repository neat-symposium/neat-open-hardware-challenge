"""MTL decoder (multi-timescale linear filter bank) in Python: training features and the integer model of the circuit.

Per 4 ms bin, for each axis a in (x, y) and each leak l in 0..L-1 (K = KS[l]):
  acc[l,a] = sum of w[c,l,a] over the channels c that fired in the bin     (w: signed 8-bit)
  s[l,a]   = s[l,a] - (s[l,a] >> K) + acc[l,a]                             (>> rounds down, like >>> in the circuit)
  out[a]   = sum_l (s[l,a] << e[l,a])                                      (e: 4-bit shift per leak and axis)
The host computes velocity = A * out + B. Since the integrator is linear, this equals a ridge regression on the
96 x L leaky-integrated spike trains, implemented with 2L accumulators and no multipliers.
Derived from the NEAT starter design (submission_template/pipeline/linear.py).
"""
import sys
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent.parent / "models" / "mtl.json"
KS = (2, 4, 6, 8)                          # leaks: memories of about 16, 64, 256, 1024 ms; fixed in the netlist
N_CH = 96
ACC_LOG2 = 14                              # |acc| <= 96 * 128 < 2^14
OUT_LOG2 = 28                              # each shifted term below 2^28: the sum of 4 fits in 32 signed bits


def shift_cap(k):
    """Largest shift e such that |s << e| < 2^OUT_LOG2 for every input (|s| < 2^(ACC_LOG2 + k))."""
    return OUT_LOG2 - ACC_LOG2 - k


def load(npz):
    if not Path(npz).is_file():
        sys.exit(f"{npz} does not exist. Prepare the data first: data/download.sh, then data/make_all.sh.")
    data = np.load(npz)
    blocks = {name: data["ind_" + name] for name in ("train", "val", "test")}
    return data["spikes"] > 0, data["vel"].astype(np.float64), blocks


def leaky_bank(spikes, ks=KS):
    """Float features: each channel through each leak, (bins x 96*L), leak-major."""
    T, C = spikes.shape
    feats = np.empty((T, C * len(ks)))
    x = spikes.astype(np.float64)
    for j, k in enumerate(ks):
        r = 1.0 - 2.0 ** -k
        s = np.zeros(C)
        for t in range(T):
            s = r * s + x[t]
            feats[t, j * C:(j + 1) * C] = s
    return feats


def outputs(spikes, weights, shifts):
    """The circuit's outputs from reset, bit for bit. weights: {axis: [[w per leak] per channel]}, shifts: {axis: [e]}."""
    out = np.zeros((len(spikes), 2), dtype=np.int64)
    sp = spikes.astype(np.int64)
    for i, axis in enumerate("xy"):
        w = np.array(weights[axis], dtype=np.int64)              # (96, L)
        acc = sp @ w                                              # (bins, L), exact integers
        total = [0] * len(spikes)
        for l, k in enumerate(KS):
            e = int(shifts[axis][l])
            s, col = 0, acc[:, l].tolist()
            for t, a in enumerate(col):
                s = s - (s >> k) + a
                total[t] += s << e
        out[:, i] = total
    return out


def predict(out, affine):
    return np.stack([affine[axis][0] * out[:, i] + affine[axis][1] for i, axis in enumerate("xy")], axis=1)


def r2(prediction, label):
    """NeuroBench R²: the mean over the two axes of 1 - SSres / (N var(label))."""
    return float(np.mean([1.0 - np.sum((label[:, i] - prediction[:, i]) ** 2) / (label[:, i].var() * len(label))
                          for i in range(2)]))
