#!/usr/bin/env python3
"""Write the files of one session for the circuit, and its read-out constants into submission.json.

Usage: generate.py <session>
From models/mtl.json (train.py):
  rtl/gen/<session>/neat_config.vh    `define NEAT_K0..NEAT_K3, the leaks: the same file for every session
  rtl/gen/<session>/neat_weights.hex  the configuration image:
        word 2c   : the x weights of channel c, leak l in bits 8l+7:8l (two's complement)
        word 2c+1 : the y weights of channel c, same layout
        word 0xC0 : the shifts, x leak l in bits 4l+3:4l, y leak l in bits 16+4l+3:16+4l
  submission.json                     sessions.<session>.affine
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from linear import KS, MODEL  # noqa: E402

BASE = Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    session = sys.argv[1]
    model = json.loads(MODEL.read_text())
    params = model["sessions"][session]
    out = BASE / "rtl" / "gen" / session
    out.mkdir(parents=True, exist_ok=True)
    (out / "neat_config.vh").write_text("".join(f"`define NEAT_K{l} {k}\n" for l, k in enumerate(KS)))
    image = ["// word 2c: x weights of channel c (leak l in bits 8l+7:8l); word 2c+1: y weights; word c0: shifts"]
    for c in range(96):
        for j, axis in enumerate("xy"):
            word = 0
            for l, w in enumerate(params["weights"][axis][c]):
                word |= (w & 0xFF) << (8 * l)
            image.append(f"@{2 * c + j:02x} {word:08x}")
    sh = 0
    for l in range(len(KS)):
        sh |= (params["shifts"]["x"][l] & 0xF) << (4 * l)
        sh |= (params["shifts"]["y"][l] & 0xF) << (16 + 4 * l)
    image.append(f"@c0 {sh:08x}")
    (out / "neat_weights.hex").write_text("\n".join(image) + "\n")
    path = BASE / "submission.json"
    submission = json.loads(path.read_text())
    submission.setdefault("sessions", {}).setdefault(session, {})["affine"] = params["affine"]
    path.write_text(json.dumps(submission, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out}/ ({len(image) - 1} words) and the read-out constants of {session}")


if __name__ == "__main__":
    main()
