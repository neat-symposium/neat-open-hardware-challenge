#!/usr/bin/env python3
"""Compare the outputs of a simulation with the integer model, bin by bin, and report the R² of both.

Usage: check_bitexact.py <session> <prepared .npz> <out.txt>
out.txt is written by tb/run_rtl.sh: one line per bin, <bin> <x> <y> <latency_ns> <t_out_ns>, from the first test bin.
Exit status 1 when any bin differs. After the script of the same name in the challenge's starter design (Apache-2.0).
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import load, outputs, predict, r2, read_model  # noqa: E402


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    session, npz, out_txt = sys.argv[1:4]
    model = read_model()
    affine = model["sessions"][session]["affine"]
    spikes, vel, blocks = load(npz)
    circuit = np.loadtxt(out_txt, dtype=np.int64, ndmin=2, usecols=(1, 2))
    bins = blocks["test"][: len(circuit)]
    reference = outputs(spikes[bins], model, session)
    differ = np.flatnonzero((reference != circuit).any(axis=1))
    print(f"{len(circuit)} bins, {len(differ)} differ; R² of the integer model "
          f"{r2(predict(reference, affine), vel[bins]):.4f}, of the circuit {r2(predict(circuit, affine), vel[bins]):.4f}")
    if len(differ):
        i = differ[0]
        sys.exit(f"first difference at bin {i}: circuit {circuit[i].tolist()}, integer model {reference[i].tolist()}")
    print("BIT-EXACT")


if __name__ == "__main__":
    main()
