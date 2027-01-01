"""Write rtl/gen/<session>/ of the joined decoder and the session's read-out constants.

Usage: gen_joint.py <models dir> <session> <out dir> <submission.json>
neat_config.vh, neat_mem_config.vh, neat_mem2_config.vh and neat_weights.vh hold the shared constants and weights, the same
for all sessions. neat_weights.hex is the session's image: filter bank at 0000, spiking part at 0400, mix shifts at 0800,
memory networks at 0c00 and 1000. The spiking part comes from gen_rtl.py and the bank's weights from shared_filter_roms.py.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

import fbs_int as FI
import gen_rtl
from factor_rom import bank_lines
from fit_joint import BITS_BANK, BITS_MEM, BITS_SPIKE, MEM_SHIFT, S_UNIT
from mem_model import DB, FR
from shared_filter_roms import BANK_WIDTH, fb_roms_ternary as fb_roms, pot_codes
import const_bits  # IrajPatel

SPIKE, MIX, MEM = 0x400, 0x800, (0xC00, 0x1000)


def vector(v, w): return f"{w * len(v)}'h%x" % sum((int(x) & ((1 << w) - 1)) << (w * i) for i, x in enumerate(v))


def pack(values, bits, words=None):
    """Signed values of `bits` bits one after the other, in 32-bit words."""
    x = sum((int(v) & ((1 << bits) - 1)) << (bits * k) for k, v in enumerate(values))
    return [(x >> (32 * j)) & 0xFFFFFFFF for j in range((bits * len(values) + 31) // 32)]


def taps(V):
    """The read-out codes in the order of the circuit: per unit x and y of tap 0, of tap 4, of tap 7."""
    return np.stack([V[t // 2][:, t % 2] for t in range(6)], 1).ravel()


def scalar_wires(text):
    """Inside a module, vector wires that are only used bit by bit become single wires (row[5] -> row_5). The circuit is
    the same; the simulator no longer wakes every reader of a vector when one bit changes."""
    out = []
    for m in re.split(r"(?=^module )", text, flags=re.M):
        for hi, w in re.findall(r"^  wire \[(\d+):0\] (\w+);$", m, flags=re.M):
            line = f"  wire [{hi}:0] {w};\n"; body = m.replace(line, "")
            if re.search(rf"\b{w}\b(?!\[\d+\])", body): continue
            i = m.index(line); body = re.sub(rf"\b{w}\[(\d+)\]", rf"{w}_\1", body)
            used = sorted({int(x) for x in re.findall(rf"\b{w}_(\d+)\b", body)})
            m = body[:i] + "".join("  wire " + ", ".join(f"{w}_{k}" for k in used[j:j + 16]) + ";\n" for j in range(0, len(used), 16)) + body[i:]
        out.append(m)
    return "".join(out)


def memory_network(q, name):
    """The macros and the weight logic of one memory network. Register widths: the largest values over the training and
    validation blocks of the three sessions, plus the sign."""
    P, H = int(q["P"]), int(q["H"]); bits = lambda k: int(q["max_" + k]).bit_length() + 1
    aib, aw1, aw2 = bits("drive"), bits("a1"), bits("a"); zb = max(bits("filt"), aib + FR); uw = max(bits("U"), aw2, int(np.abs(q["B2"]).max()).bit_length() + 1)
    assert uw <= 16 and np.abs(q["B1"]).max() < 2 ** 15 and np.abs(q["off"]).max() < 2 ** 15 and q["m"].max() < 16 and P == 32 and H <= 128
    d = dict(P=P, H1=H, H=H, HB=int(q["top"]).bit_length(), AIB=aib, ZB=zb, AW1=aw1, AW2=aw2, M1=int(q["m1"]), M2=int(q["m2"]), SI=int(q["si"]), SR=int(q["sr"]), UW=uw,
             **{f"DB{j + 1}": v for j, v in enumerate(DB)}, **{f"K{j}": int(k) for j, k in enumerate(q["KS"])})
    config = "".join(f"`define {name.upper()}_{k} {v}\n" for k, v in d.items())
    L = [f"module {name}_rom_in (input wire [6:0] ch, output reg [{4 * P - 1}:0] w);", "  always @* case (ch)"]
    L += [f"    7'd{c}: w = {vector(q['Win'][c], 4)};" for c in range(97)] + [f"    default: w = {4 * P}'d0;", "  endcase", "endmodule"]
    off, m = q["off"].ravel(), q["m"].ravel(); h16 = lambda v: f"16'h{int(v) & 65535:x}"
    L += [f"module {name}_rom_c (input wire [6:0] n, input wire en, output reg signed [15:0] off, output reg [3:0] m, output reg signed [15:0] b1, b2);",
          "  always @* begin off = 16'd0; m = 4'd0; b1 = 16'd0; b2 = 16'd0; if (en) case (n)"]
    L += [f"    7'd{i}: begin off = {h16(off[i])}; m = 4'd{int(m[i])};" + (f" b1 = {h16(q['B1'][i])}; b2 = {h16(q['B2'][i])};" if i < H else "") + " end" for i in range(4 * P)]
    L += ["    default: ;", "  endcase end", "endmodule"]
    for n, W in (("l1", q["W1"]), ("l2", q["Wi"]), ("l3", q["Wr"])):
        c = pot_codes(W); rows, k = c.shape; na = (rows + 15) // 16; use = []
        for s in range(0, k, BANK_WIDTH):
            b = c[:, s:s + BANK_WIDTH]; module = f"{name}_{n}_b{s // BANK_WIDTH}"; L += list(bank_lines(module, b, na, bits_per_code=3))
            use.append(f"  {module} u{s // BANK_WIDTH} (.ra(ra), .rb(rb), .w(w[{3 * (s + b.shape[1]) - 1}:{3 * s}]));")
        L += [f"module {name}_rom_{n} (input wire [{na - 1}:0] ra, input wire [15:0] rb, output wire [{3 * k - 1}:0] w);"] + use + ["endmodule"]
    return config, "\n".join(L) + "\n"


def spiking_part(model):
    with tempfile.TemporaryDirectory() as tmp:
        old = sys.argv; sys.argv = ["gen_rtl.py", str(model), tmp, "--rom", "cells"]
        try: gen_rtl.main()
        finally: sys.argv = old
        return [(Path(tmp) / f).read_text() for f in ("neat_config.vh", "neat_weights.vh", "neat_weights.hex")]


def image_words(models, session, bank, mem):
    """the image of a session: {address: word} (IrajPatel: a function, so that every session's image can be compared)"""
    model = dict(np.load(models / session / "model.npz")); P, H2 = bank["Win"].shape[2], bank["W2"].shape[1]
    i = [str(s) for s in bank["sessions"]].index(session); image = spiking_part(models / session / "model.npz")[2]
    words = {}
    def put(base, values): words.update({base + j: int(v) for j, v in enumerate(values)})
    V = model["V"]; wpr = (4 * P + 31) // 32                             # words per row of the projection
    for r in range(97):
        row = pack(bank["Win"][i][r], 4)
        if r == 96: row[-1] |= int(bank["TH"][i]) << (4 * P - 32 * (wpr - 1))
        put(wpr * r, row)
    put(wpr * 97, pack(taps(V[:, :H2]), 8)); assert max(words) < SPIKE
    for line in image.splitlines():
        if line.startswith("@"): words[SPIKE + int(line[1:5], 16)] = int(line[6:], 16)
    assert max(words) < MIX
    words[MIX] = int(model["Q"][0]) | int(model["Q"][1]) << 8; lo = H2
    for base, q in zip(MEM, mem):
        h = int(q["H"]); codes = taps(V[:, lo:lo + h]); lo += h; assert not (codes % 2 ** (8 - BITS_MEM)).any()
        words[base] = int(q[f"{session}__th"]); put(base + 1, pack(codes >> (8 - BITS_MEM), BITS_MEM))
    assert lo == V.shape[1] and not (V[:, :H2] % 2 ** (8 - BITS_BANK)).any() and not (model["W2"] % 2 ** (12 - BITS_SPIKE)).any()
    return words


def main():
    models, session, out, submission = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
    model = dict(np.load(models / session / "model.npz")); bank = np.load(models / "fb_net.npz"); mem = [np.load(models / f"mem_{x}.npz") for x in "ab"]
    config, weights, image = spiking_part(models / session / "model.npz")

    P, H1, H2 = bank["Win"].shape[2], bank["W1"].shape[1], bank["W2"].shape[1]
    config += "// the filter bank, and the low bits of its and the spiking part's read-out codes that are always zero\n" + "".join(f"`define NEAT_FB_{k} {v}\n" for k, v in (
        ("P", P), ("H1", H1), ("H2", H2), ("S0", S_UNIT[0]), ("S3", S_UNIT[1]), ("S5", S_UNIT[2]), ("KHP", int(model["hp"])), *((f"DB{b}", n) for b, n in enumerate(FI.DB)),
        ("LD", FI.LOG_D), ("LE", FI.LOG_E), ("ACT0", FI.ACT0), ("XS", FI.F_BITS), ("AIB", FI.AIB), ("SB", FI.SB), ("LZ", 8 - BITS_BANK))) + f"`define NEAT_SNN_LZ {12 - BITS_SPIKE}\n"
    weights += fb_roms(bank["W1"], bank["W2"], "neat_fb"); extra = {}
    for name, q in zip(("neat_mem", "neat_mem2"), mem):
        c, rom = memory_network(q, name); weights += rom
        if name == "neat_mem": c += f"`define NEAT_MEM_OUT_SHIFT {MEM_SHIFT}\n`define NEAT_MEM_CB {BITS_MEM}\n"
        extra[f"{name}_config.vh"] = f"`ifndef {name.upper()}_CONFIG_VH\n`define {name.upper()}_CONFIG_VH\n{c}`endif\n"

    words = image_words(models, session, bank, mem)
    # IrajPatel: the bits that are the same in the images of all sessions become constants (pipeline/const_bits.py)
    images = [words if str(s) == session else image_words(models, str(s), bank, mem) for s in bank["sessions"]]
    cb = const_bits.defines(images, P, 4, 97, (48 * H2 + 31) // 32, [6 * BITS_MEM * int(q["H"]) for q in mem])
    config += cb["neat_config.vh"]
    for name in ("neat_mem", "neat_mem2"):
        extra[f"{name}_config.vh"] = extra[f"{name}_config.vh"].replace("`endif\n", cb[f"{name}_config.vh"] + "`endif\n")

    out.mkdir(parents=True, exist_ok=True); write = lambda f, t: (out / f).write_text(t, newline="\n")
    write("neat_config.vh", "// GENERATED by pipeline/gen_joint.py\n`ifndef NEAT_CONFIG_VH\n`define NEAT_CONFIG_VH\n" + config + "`endif\n")
    write("neat_weights.vh", "// GENERATED by pipeline/gen_joint.py: the hardwired weights of the four parts\n" + scalar_wires(weights))
    for f, t in extra.items(): write(f, "// GENERATED by pipeline/gen_joint.py\n" + t)
    write("neat_weights.hex", "// @address data: filter bank at 0000, spiking part at 0400, mix shifts at 0800, memory networks at 0c00 and 1000\n" + "".join(f"@{a:04x} {words[a]:08x}\n" for a in sorted(words)))
    affine = {c: [float(f"{model[k][j]:.9g}") for k in "ab"] for j, c in enumerate("xy")}  # the last digits depend on the order of the sums
    sub = json.loads(submission.read_text(encoding="utf-8")); sub.setdefault("sessions", {}).setdefault(session, {})["affine"] = affine
    submission.write_text(json.dumps(sub, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"); print(f"wrote {out}: {len(words)} words")


if __name__ == "__main__":
    main()
