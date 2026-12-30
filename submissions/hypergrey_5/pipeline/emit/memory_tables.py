"""Memory ROM emission from regenerated trained tensors.

The scalar packing and ROM factoring follow the Apache-2.0 upstream
Nahata decoder pipeline (gen_joint.py, factor_rom.py and shared_filter_roms.py).
"""

import re

import numpy as np

BANK_WIDTH = 24
FR = 3
DB = (2, 2, 1)


def factors(codes, bits_per_code=8):
    """Yield shared row sets and their consumers, then any remaining rows."""
    matrix = (codes.astype(np.int64)[:, :, None] & (1 << np.arange(bits_per_code))) != 0
    bits = np.packbits(matrix.reshape(len(codes), -1), axis=1, bitorder="little")
    masks = [int.from_bytes(row, "little") for row in bits]
    while any(masks):
        i = max(range(len(masks)), key=lambda r: masks[r].bit_count())
        rows = [i]
        common = masks[i]
        while len(rows) < 4:
            j = max(range(len(masks)), key=lambda r:
                    -1 if r in rows else (masks[r] & common).bit_count())
            if j in rows:
                break
            shared = masks[j] & common
            n = len(rows)
            if shared.bit_count() < 2 or n * shared.bit_count() < (n - 1) * common.bit_count():
                break
            rows.append(j)
            common = shared
        for row in rows:
            masks[row] ^= common
        yield rows, common

def gate(op, args, name):
    pins = ", ".join(f".{p}({arg})" for p, arg in zip("ABCD", args))
    port = "X" if op == "or" else "Y"
    assert 2 <= len(args) <= 4
    return f"  wire {name}; sky130_fd_sc_hd__{op}{len(args)}_1 u_{name} ({pins}, .{port}({name}));"

def tree(inputs, bit):
    """Balanced alternating NOR/NAND stages finishing at positive polarity."""
    nodes, depth = inputs, 0
    while len(nodes) > 1:
        cells = (len(nodes) + 3) // 4
        op = "nand" if depth % 2 else "or" if cells == 1 else "nor"
        nxt = []
        for k in range(cells):
            # Spread inputs as evenly as possible across same-level gates.
            group = nodes[k * len(nodes) // cells:(k + 1) * len(nodes) // cells]
            name = f"t{bit}_{depth}_{k}"
            yield gate(op, group, name)
            nxt.append(name)
        nodes, depth = nxt, depth + 1
    value = nodes[0] if nodes else "1'b0"
    yield f"  assign w[{bit}] = {value};"

def bank_lines(name, codes, na, bits_per_code=8):
    width = bits_per_code * codes.shape[1]
    yield "(* keep_hierarchy *)"
    yield f"module {name}(input wire [{na-1}:0] ra, input wire [15:0] rb, output wire [{width-1}:0] w);"
    yield f"  wire [{len(codes)-1}:0] row;"
    for r in range(len(codes)):
        value = f"ra[{r//16}] & rb[{r%16}]" if codes[r].any() else "1'b0"
        yield f"  assign row[{r}] = {value};"
    terms = [[] for _ in range(width)]
    used = [set() for _ in range(width)]
    yield "`ifdef NEAT_SYNTH"
    for index, (rows, bits) in enumerate(factors(codes, bits_per_code)):
        wires = [f"row[{r}]" for r in rows]
        wire = wires[0]
        if len(rows) > 1:
            wire = f"shared_{index}"
            yield gate("or", wires, wire)
        while bits:
            pos = (bits & -bits).bit_length() - 1
            bits ^= 1 << pos
            terms[pos].append(wire)
            used[pos].update(rows)
    for bit, inputs in enumerate(terms):
        yield from tree(inputs, bit)
    yield "`else"
    for bit in range(width):
        original = np.flatnonzero(codes[:, bit // bits_per_code] & (1 << (bit % bits_per_code)))
        if set(original) != used[bit]:
            raise ValueError(f"Factoring changed {name} bit {bit}")
        expr = " | ".join(f"row[{r}]" for r in original) or "1'b0"
        yield f"  assign w[{bit}] = {expr};"
    yield "`endif"
    yield "endmodule"

def pot_codes(weights):
    if not np.isin(weights, (-4, -2, -1, 0, 1, 2, 4)).all():
        raise ValueError("The ROM contains a non-power-of-two coefficient")
    magnitudes = np.abs(weights)
    return np.where(magnitudes == 4, 3, magnitudes) + np.where(weights < 0, 4, 0)

def vector(v, w): return f"{w * len(v)}'h%x" % sum((int(x) & ((1 << w) - 1)) << (w * i) for i, x in enumerate(v))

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

def e5_from_model(model):
    with np.load(model, allow_pickle=False) as values:
        config, rom = memory_network(values, 'neat_e5')
    return config + '`define NEAT_E5_CB 5\n', scalar_wires(rom)
