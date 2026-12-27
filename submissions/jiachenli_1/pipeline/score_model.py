#!/usr/bin/env python3
"""Score the integer model of models/model.json on the test block of every session: the R² that the circuit gets there.

Usage: score_model.py <data_dir>            (data_dir: data/prepared)
The test block runs from reset, as in the testbench. There is no validation score here: the model that is shipped was
trained on the validation block too (train.py fit=train scores the validation block).
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import SESSIONS, load, outputs, predict, r2, read_model  # noqa: E402


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    model, scores = read_model(), []
    for session in SESSIONS:
        spikes, vel, blocks = load(Path(sys.argv[1]) / f"{session}.npz")
        bins = blocks["test"]
        out = outputs(spikes[bins], model, session)
        scores.append(r2(predict(out, model["sessions"][session]["affine"]), vel[bins]))
        print(f"{session}: test R² {scores[-1]:.4f} ({len(bins)} bins)")
    print(f"mean test R² {np.mean(scores):.4f}")


if __name__ == "__main__":
    main()
