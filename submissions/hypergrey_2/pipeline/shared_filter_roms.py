"""Emit exact PoT filter ROMs with one row decoder per group of at most 24 columns."""

import numpy as np


BANK_WIDTH = 24


def pot_codes(weights):
    if not np.isin(weights, (-4, -2, -1, 0, 1, 2, 4)).all():
        raise ValueError("The ROM contains a non-power-of-two coefficient")
    magnitudes = np.abs(weights)
    return np.where(magnitudes == 4, 3, magnitudes) + np.where(weights < 0, 4, 0)


def fb_roms(W1, W2, name):
    """Preserve the existing paired row-address wires and three-bit column codes."""
    lines = [f"// {name}: layer 1 {W1.shape[0]} x {W1.shape[1]} and layer 2 {W2.shape[0]} x {W2.shape[1]} weight codes; "
             f"non-zero {np.count_nonzero(W1)} and {np.count_nonzero(W2)}"]
    for layer, matrix in enumerate((W1, W2), start=1):
        rows, columns = matrix.shape
        upper_bits = (rows + 15) // 16
        inputs = f"input wire [{upper_bits - 1}:0] ra, input wire [15:0] rb"
        codes = pot_codes(matrix)
        groups = []
        for start in range(0, columns, BANK_WIDTH):
            bank = codes[:, start:start + BANK_WIDTH]
            width = bank.shape[1]
            module = f"{name}_shared_l{layer}_b{start // BANK_WIDTH}"
            lines.extend(("(* keep_hierarchy *)", f"module {module} ({inputs}, output wire [{3 * width - 1}:0] w);",
                          f"  wire [{rows - 1}:0] row;"))
            for index in range(rows):
                select = f"ra[{index // 16}] & rb[{index % 16}]" if bank[index].any() else "1'b0"
                lines.append(f"  assign row[{index}] = {select};")
            for column in range(width):
                for bit in range(3):
                    chosen = np.flatnonzero(bank[:, column] & (1 << bit))
                    value = " | ".join(f"row[{row}]" for row in chosen) if len(chosen) else "1'b0"
                    lines.append(f"  assign w[{3 * column + bit}] = {value};")
            lines.append("endmodule")
            groups.append(f"  {module} u{start // BANK_WIDTH} (.ra(ra), .rb(rb), .w(w[{3 * (start + width) - 1}:{3 * start}]));")
        lines.append(f"module {name}_rom_l{layer} ({inputs}, output wire [{3 * columns - 1}:0] w);")
        lines.extend(groups)
        lines.append("endmodule")
    return "\n".join(lines) + "\n"
