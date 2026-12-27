#!/usr/bin/env python3
"""Write the files of one session for the circuit, and its read-out constants into submission.json.

Usage: generate.py <session>
From models/model.json (train.py) it writes:
  rtl/gen/<session>/neat_config.vh    the leaks and the sizes of the fixed layers: the same file for every session
  rtl/gen/<session>/neat_weights.vh   the weights of the fixed layers: the same file for every session
  rtl/gen/<session>/neat_weights.hex  the configuration image: word c holds the 8 weights of channel c, a 4-bit code
                                      each, signal p at bit 4 p; word 96 the offsets, 4 bits each in two's complement
  submission.json                     sessions.<session>.affine, the read-out constants
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import SIZES, read_model  # noqa: E402

BASE = Path(__file__).resolve().parent.parent


def constant(fields, bits):
    """A Verilog constant that holds the fields, field 0 at the lowest bits, each cut to `bits` bits."""
    value = sum((int(x) & ((1 << bits) - 1)) << (bits * i) for i, x in enumerate(fields))
    return f"{bits * len(fields)}'h{value:x}"


def codes(weights):
    """The 4-bit codes of the weights: bit 3 is the sign, bits 2:0 the number of the magnitude in SIZES."""
    return [SIZES.index(abs(w)) | (8 if w < 0 else 0) for w in np.asarray(weights).ravel().tolist()]


def width(largest):
    """The bits of a signed number that holds -largest .. largest."""
    return int(largest).bit_length() + 1


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    session, model = sys.argv[1], read_model()
    u, b, a = (np.array(model[k], dtype=np.int64) for k in "UbA")
    params = model["sessions"][session]
    out = BASE / "rtl" / "gen" / session
    out.mkdir(parents=True, exist_ok=True)

    # the widths of the sums: their largest values for any filtered signals, -128 .. 127 each, and h = 0 .. 255
    z_bits = max(13, width((128 * np.abs(u).sum(axis=1) + np.abs(b)).max()))
    y_bits = width(255 * np.abs(a).sum(axis=1).max())
    below, above = np.clip(-u, 0, None).sum(axis=1), np.clip(u, 0, None).sum(axis=1)
    z_constant = b - 128 * above - 127 * below                               # neat_fixed.v explains them
    y_constant = -255 * np.clip(-a, 0, None).sum(axis=1)
    leaks = "".join(f"{k:x}" for k in reversed(model["KS"]))
    (out / "neat_config.vh").write_text(
        f"`define NEAT_NL {len(model['KS'])}         // integrators for each projected signal\n"
        f"`define NEAT_KS 32'h{leaks}  // their leaks, 4 bits each: s = s - (s >>> K) + sum\n"
        f"`define NEAT_H {len(b)}         // hidden units\n"
        f"`define NEAT_ZB {z_bits}        // bits of a hidden sum\n"
        f"`define NEAT_YB {y_bits}        // bits of an output\n")
    (out / "neat_weights.vh").write_text(
        "// the fixed layers, the same for every session (neat_fixed.v)\n"
        f"`define NEAT_U {constant(codes(u), 4)}\n"
        f"`define NEAT_ZC {constant(z_constant, z_bits)}\n"
        f"`define NEAT_A {constant(codes(a), 4)}\n"
        f"`define NEAT_YC {constant(y_constant, y_bits)}\n")
    rows = [codes(row) for row in params["W"]] + [params["o"]]
    if len(rows) != 97 or min(params["o"]) < -8 or max(params["o"]) > 7:
        sys.exit("the image does not fit the circuit")
    (out / "neat_weights.hex").write_text(
        "// word c: the 8 weights of channel c, a 4-bit code each; word 60 (96): the offsets\n" +
        "".join(f"@{c:02x} {constant(row, 4).split('h')[1]:0>8}\n" for c, row in enumerate(rows)))

    path = BASE / "submission.json"
    submission = json.loads(path.read_text())
    submission.setdefault("sessions", {}).setdefault(session, {})["affine"] = params["affine"]
    path.write_text(json.dumps(submission, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out.relative_to(BASE)}/ and the read-out constants of {session}")


if __name__ == "__main__":
    main()
