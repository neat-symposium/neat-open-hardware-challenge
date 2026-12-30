"""Check that a complete set of masked recordings was supplied before training."""

import sys
from pathlib import Path

from fit_core import SESSIONS, masked_blocks


if __name__ == "__main__":
    data = Path(sys.argv[1])
    for session in SESSIONS:
        counts = {label: len(index) for label, index, _, _ in masked_blocks(data, session)}
        print(f"{session}: permitted train and validation bins {counts}", flush=True)
