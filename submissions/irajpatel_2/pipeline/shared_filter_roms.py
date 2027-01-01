"""Emit exact PoT filter ROMs with one row decoder per group of at most 24 columns."""

import numpy as np
from factor_rom import bank_lines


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
            lines.extend(bank_lines(module, bank, upper_bits, bits_per_code=3))
            groups.append(f"  {module} u{start // BANK_WIDTH} (.ra(ra), .rb(rb), .w(w[{3 * (start + width) - 1}:{3 * start}]));")
        lines.append(f"module {name}_rom_l{layer} ({inputs}, output wire [{3 * columns - 1}:0] w);")
        lines.extend(groups)
        lines.append("endmodule")
    return "\n".join(lines) + "\n"


# IrajPatel, after Mingyu Jeong's neat-decoder-v2 (Apache-2.0): the filter bank's hidden weights are all in {-4, 0, +4},
# so its ROMs hold 2-bit {sign, nz} codes for the shifterless adder cones of rtl/neat_fb.v.
def ternary_codes(weights):
    if not np.isin(weights, (-4, 0, 4)).all():
        raise ValueError("The 2-bit ternary ROM requires coefficients strictly in {-4, 0, +4}")
    return (weights != 0).astype(np.int64) | ((weights < 0).astype(np.int64) << 1)


def fb_roms_ternary(W1, W2, name):
    """fb_roms with two-bit {sign, nz} column codes."""
    lines = [f"// {name}: 2-bit ternary {{-4, 0, +4}} ROMs; layer 1 {W1.shape[0]} x {W1.shape[1]} "
             f"(nnz {int(np.count_nonzero(W1))}) and layer 2 {W2.shape[0]} x {W2.shape[1]} (nnz {int(np.count_nonzero(W2))})"]
    for layer, matrix in enumerate((W1, W2), start=1):
        rows, columns = matrix.shape
        upper_bits = (rows + 15) // 16
        codes = ternary_codes(matrix)
        groups = []
        for start in range(0, columns, BANK_WIDTH):
            bank = codes[:, start:start + BANK_WIDTH]
            width = bank.shape[1]
            module = f"{name}_shared_l{layer}_b{start // BANK_WIDTH}"
            lines.extend(bank_lines(module, bank, upper_bits, bits_per_code=2))
            groups.append(f"  {module} u{start // BANK_WIDTH} (.ra(ra), .rb(rb), .w(w[{2 * (start + width) - 1}:{2 * start}]));")
        lines.append(f"module {name}_rom_l{layer} (input wire [{upper_bits - 1}:0] ra, input wire [15:0] rb, output wire [{2 * columns - 1}:0] w);")
        lines.extend(groups)
        lines.append("endmodule")
    return "\n".join(lines) + "\n"
