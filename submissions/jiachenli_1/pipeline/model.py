"""The decoder in integers, bit for bit as rtl/ computes it.

Per 4 ms bin, with the weights W (96 x 8) and the offsets o (8) of the session, and the fixed layers U, b, A of the
network, which are the same for every session:
  sum_p  = o_p + the sum of W[c][p] over the channels c that fired in the bin     (the first bin has no o)
  s_lp   = s_lp - (s_lp >> K_l) + sum_p                                           (>> rounds down)
  q_lp   = s_lp >> (K_l - 4), limited to -128 .. 127                              (16 times the mean of sum_p)
  z_j    = b_j + the sum of U[j][lp] q_lp;    h_j = z_j >> 3, limited to 0 .. 255
  out_a  = the sum of A[a][j] h_j
The host computes velocity = a * out + b per axis (the read-out constants of submission.json). The weights W, U and A
are signed numbers with the magnitudes SIZES, o is a 4-bit integer.
"""
import json
import sys
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent.parent / "models" / "model.json"
SIZES = [0, 1, 2, 3, 4, 6, 8, 12]           # the magnitudes of the 4-bit weights
SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")


def load(npz):
    """Spikes (bins x 96, 0 or 1), velocity (bins x 2, float64) and the bins of each block."""
    if not Path(npz).is_file():
        sys.exit(f"{npz} does not exist: prepare the data first (data/download.sh, data/make_all.sh)")
    data = np.load(npz)
    blocks = {name: data["ind_" + name] for name in ("train", "val", "test")}
    return data["spikes"].astype(np.uint8), data["vel"].astype(np.float64), blocks


def filtered(spikes, w, o, ks):
    """q for a block of bins from reset: (bins x len(ks) * 8) integers, leak l and signal p at column l * 8 + p."""
    w, k = np.asarray(w, dtype=np.int64), np.asarray(ks, dtype=np.int64)[:, None]
    sums = spikes.astype(np.int64) @ w
    sums[1:] += np.asarray(o, dtype=np.int64)
    s = np.zeros((len(ks), w.shape[1]), dtype=np.int64)
    q = np.empty((len(spikes), len(ks), w.shape[1]), dtype=np.int64)
    for t in range(len(spikes)):
        s += sums[t] - (s >> k)
        q[t] = s
    q = np.where(k >= 4, q >> np.maximum(k - 4, 0), q << np.maximum(4 - k, 0))
    return np.clip(q, -128, 127).reshape(len(spikes), -1)


def fixed(q, u, b, a):
    """The fixed layers: the outputs (bins x 2) of the filtered signals q."""
    z = q @ np.asarray(u, dtype=np.int64).T + np.asarray(b, dtype=np.int64)
    return np.clip(z >> 3, 0, 255) @ np.asarray(a, dtype=np.int64).T


def outputs(spikes, model, session):
    """The outputs of the circuit for a block of bins from reset, bit for bit."""
    p = model["sessions"][session]
    return fixed(filtered(spikes, p["W"], p["o"], model["KS"]), model["U"], model["b"], model["A"])


def predict(out, affine):
    """The velocity that the host computes from the outputs."""
    return np.stack([affine[axis][0] * out[:, i] + affine[axis][1] for i, axis in enumerate("xy")], axis=1)


def r2(prediction, label):
    """R² of NeuroBench: the mean over the two axes of 1 - SSres / (N var(label))."""
    return float(np.mean([1.0 - np.sum((label[:, i] - prediction[:, i]) ** 2) / (label[:, i].var() * len(label))
                          for i in range(2)]))


def read_model(path=MODEL):
    return json.loads(Path(path).read_text())
