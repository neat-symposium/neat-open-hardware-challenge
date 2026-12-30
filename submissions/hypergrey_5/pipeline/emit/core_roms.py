"""Apply verified shared decoding and projection factoring to regenerated ROMs.

Transforms are from the earlier Hyper Grey spiking, filter and memory ROM work.
They transform the freshly emitted source and do not include weights or tables.
"""

import argparse
from pathlib import Path
import re

import numpy as np


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one exact RTL match: {old}')
    return source.replace(old, new)

def snn_only(weights):
    marker = '\n// neat_fb: layer 1'
    return weights[:weights.index(marker)]

def patch_rom(source):
    original = snn_only(source)
    bank_refs = []

    def change_bank(match):
        name, width, body = match.groups()
        bank_refs.append(name)

        def change_row(row):
            i, high, low = map(int, row.groups())
            if i != high * 16 + low:
                raise ValueError(f'Malformed SNN decode in {name}, row {i}')
            return f'  assign row_{i} = decoded_rows[{i}];'

        body = re.sub(r'^  assign row_(\d+) = ra\[(\d+)\] & rb\[(\d+)\];$', change_row, body, flags=re.M)
        if re.search(r'\b(?:ra|rb)\b', body):
            raise ValueError(f'Address still present in {name}')
        return f'module {name}(input wire [175:0] decoded_rows, output wire [{width}:0] w);{body}endmodule'

    updated = re.sub(r'^module (neat_rom_bank_\d_\d)\(input wire \[10:0\] ra, input wire \[15:0\] rb, '
                     r'output wire \[(\d+):0\] w\);(.*?)^endmodule', change_bank, original, flags=re.M | re.S)
    if len(bank_refs) != 8:
        raise ValueError('SNN ROM bank count changed')
    header = 'module neat_rom (input wire [21:0] ra, input wire [31:0] rb, output wire [1279:0] w);'
    updated = replace_once(updated, header, header + '''
  wire [175:0] rows_0, rows_1;
  for (genvar row = 0; row < 176; row = row + 1) begin : g_rows
    assign rows_0[row] = ra[row / 16] & rb[row % 16];
    assign rows_1[row] = ra[11 + row / 16] & rb[16 + row % 16];
  end''')
    for name in bank_refs:
        variant = int(name.split('_')[-2])
        address = 'ra[10:0], rb[15:0]' if variant == 0 else 'ra[21:11], rb[31:16]'
        updated, num = re.subn(rf'(\b{name} u\d+\(){re.escape(address)}(, w\[)',
                               rf'\g<1>rows_{variant}\g<2>', updated)
        if num != 1:
            raise ValueError(f'Failed to connect new decoder to {name}')
    return updated + source[len(original):]

def share_filter_roms(source):
    for layer in (1, 2):
        banks = []
        prefix = f'neat_fb_shared_l{layer}_b'

        def patch_bank(match):
            name, high, output, body = match.groups()
            depth = (int(high) + 1) * 16
            banks.append(name)

            def patch_row(row):
                i, hi, lo = map(int, row.groups())
                if i != hi * 16 + lo or i >= depth:
                    raise ValueError(f'ROM row mapping changed in {name}')
                return f'  assign row_{i} = decoded_rows[{i}];'

            body = re.sub(r'^  assign row_(\d+) = ra\[(\d+)\] & rb\[(\d+)\];$', patch_row, body, flags=re.M)
            if re.search(r'\b(?:ra|rb)\b', body):
                raise ValueError(f'ROM address references remain in {name}')
            return f'module {name}(input wire [{depth-1}:0] decoded_rows,{output});{body}endmodule'

        pattern = rf'^module ({prefix}\d+)\(input wire \[(\d+):0\] ra, input wire \[15:0\] rb,([^\n]+)\);(.*?)^endmodule'
        source = re.sub(pattern, patch_bank, source, flags=re.M | re.S)
        if len(banks) != (4 if layer == 1 else 2):
            raise ValueError(f'Unexpected bank count for filter layer {layer}')
        pattern = rf'^(module neat_fb_rom_l{layer} \(input wire \[(\d+):0\] ra,[^\n]+\);)(.*?)^endmodule'
        found = re.search(pattern, source, re.M | re.S)
        header, high, body = found.groups()
        depth = (int(high) + 1) * 16
        head = (f'\n  wire [{depth-1}:0] decoded_rows;\n'
                f'  for (genvar row = 0; row < {depth}; row = row + 1) begin : g_row\n'
                '    assign decoded_rows[row] = ra[row / 16] & rb[row % 16];\n'
                '  end\n')
        for bank in banks:
            body, n = re.subn(rf'(\b{bank} u\d+ \()\.ra\(ra\), \.rb\(rb\),',
                              r'\1.decoded_rows(decoded_rows),', body)
            if n != 1:
                raise ValueError(f'Expected one instantiation of {bank}')
        source = source[:found.start()] + header + head.rstrip('\n') + body + 'endmodule' + source[found.end():]
    return source

def share_stage_decoder(source, prefix, stage, isolate_low):
    stage_name = f"{prefix}_rom_l{stage}"
    block_pattern = rf"(?m)^module ({prefix}_l{stage}_b\d+)\(input wire \[(\d+):0\] ra, input wire \[15:0\] rb,(.*?)^endmodule"
    banks = []

    def change_bank(match):
        name, max_high_selector, remainder = match.groups()
        banks.append(name)
        rows = 16 * (int(max_high_selector) + 1)
        remainder = re.sub(
            r"(?m)^(  assign row_(\d+) = )ra\[(\d+)\] & rb\[(\d+)\];$",
            lambda m: checked_row(m, rows), remainder)
        if re.search(r"\b(?:ra|rb)\b", remainder):
            raise ValueError(f"An address reference remains inside {name}")
        return f"module {name}(input wire [{rows - 1}:0] decoded_rows,{remainder}endmodule"

    source = re.sub(block_pattern, change_bank, source, flags=re.S)
    if not banks:
        raise ValueError(f"Missing banks in {stage_name}")
    stage_pattern = rf"(?m)^module {stage_name} \(input wire \[(\d+):0\] ra, input wire \[15:0\] rb,([^\n]*)\n(.*?)^endmodule"
    match, = re.finditer(stage_pattern, source, re.S)
    high_bits, outputs, body = match.groups()
    rows = 16 * (int(high_bits) + 1)
    decoder = f"  wire [{rows - 1}:0] decoded_rows;\n"
    if isolate_low:
        decoder += "  wire [15:0] low_address = rb & {16{|ra}};\n"
    selected_low = "low_address" if isolate_low else "rb"
    decoder += (
        f"  for (genvar row = 0; row < {rows}; row = row + 1) begin : g_decode\n"
        f"    assign decoded_rows[row] = ra[row / 16] & {selected_low}[row % 16];\n"
        "  end\n"
    )
    for bank in banks:
        pattern = rf"(\b{bank} u\d+ \()\.ra\(ra\), \.rb\(rb\),"
        body, count = re.subn(pattern, r"\1.decoded_rows(decoded_rows),", body)
        if count != 1:
            raise ValueError(f"Expected one instance of {bank}")
    result = f"module {stage_name} (input wire [{high_bits}:0] ra, input wire [15:0] rb,{outputs}\n{decoder}{body}endmodule"
    return source[:match.start()] + result + source[match.end():]

def checked_row(match, rows):
    assignment, index, high, low = match.groups()
    if int(index) >= rows or int(index) != 16 * int(high) + int(low):
        raise ValueError(f"Unexpected row encoding {match[0]}")
    return f"{assignment}decoded_rows[{index}];"

def rows_from(module, source):
    matcher = re.compile(rf"^module {module}\b.*?^endmodule", re.M | re.S)
    match, = matcher.finditer(source)
    pairs = re.findall(r"7'd(\d+): w = 128'h([0-9a-f]+);", match[0])
    rows = {int(row): int(value, 16) for row, value in pairs}
    if len(rows) != len(pairs) or set(rows) != set(range(97)):
        raise ValueError(f"Unexpected projection ROM rows in {module}")
    return match, [rows.get(row, 0) for row in range(128)]

def factored_rom(module, rows):
    prelude = [f"module {module} (input wire [6:0] ch, output wire [127:0] w);",
               "  wire [15:0] lo;", "  wire [7:0] hi;",
               "  for (genvar n = 0; n < 16; n = n + 1) begin : g_lo",
               "    assign lo[n] = ch[3:0] == n;", "  end",
               "  for (genvar n = 0; n < 8; n = n + 1) begin : g_hi",
               "    assign hi[n] = ch[6:4] == n;", "  end"]
    bank_terms = {}
    assigns = []
    decode = np.zeros((128, 128), dtype=np.uint8)
    for bit in range(128):
        groups = []
        for bank in range(8):
            mask = sum(((word >> bit) & 1) << offset
                       for offset, word in enumerate(rows[bank*16:(bank+1)*16]))
            if mask:
                bank_terms.setdefault(mask, f"mask_{mask:04x}")
                groups.append(f"(hi[{bank}] & {bank_terms[mask]})")
                for offset in range(16):
                    decode[bank*16+offset, bit] = (mask >> offset) & 1
        assigns.append(f"  assign w[{bit}] = {' | '.join(groups) if groups else '1\'b0'};")
    expected = np.asarray([[(word >> bit) & 1 for bit in range(128)] for word in rows])
    np.testing.assert_array_equal(decode, expected)
    wires = [f"  wire {sig} = |(lo & 16'h{mask:04x});" for mask, sig in bank_terms.items()]
    return "\n".join([*prelude, *wires, *assigns, "endmodule"]), len(bank_terms)

FIELDS = {"off": 16, "m": 4, "b1": 16, "b2": 16}


def split_table(text, module, alias_first_poles):
    pattern = re.compile(rf"^module {module}\b.*?^endmodule", re.S | re.M)
    match, = pattern.finditer(text)
    original = match.group()
    rows = {}
    for number, payload in re.findall(r"7'd(\d+): begin (.*?) end", original):
        rows[int(number)] = dict(re.findall(r"(off|m|b1|b2) = ([^;]+);", payload))
    if sorted(rows) != list(range(128)) or any("off" not in row or "m" not in row for row in rows.values()):
        raise ValueError(f"Unexpected frozen constants in {module}")
    # Share the two pole address ranges only when the current generated
    # table proves their fitted offsets and shifts equal entry by entry.
    alias_first_poles = alias_first_poles and all(rows[addr][key] == rows[addr + 32][key]
                                                for addr in range(32) for key in ("off", "m"))
    top = f"""module {module} (
  input wire [6:0] n, input wire p1, p2, pu,
  output reg signed [15:0] off,
  output reg [3:0] m,
  output reg signed [15:0] b1, b2
);"""
    phases = [("p1", ("off", "m")), ("p2", ("b1",)), ("pu", ("b2",))]
    for phase, fields in phases:
        alias = alias_first_poles and phase == "p1"
        address = "{n[6], n[6] & n[5], n[4:0]}" if alias else "n"
        top += f"\n  wire [6:0] addr_{phase} = {address} & {{7{{{phase}}}}};\n  always @* begin\n    case (addr_{phase})\n"
        zero = {key: f"{FIELDS[key]}'d0" for key in fields}
        for addr, row in sorted(rows.items()):
            if alias and 32 <= addr < 64:
                continue
            output = " ".join(f"{key} = {row.get(key, zero[key])};" for key in fields)
            top += f"      7'd{addr}: begin {output} end\n"
        defaults = " ".join(f"{key} = {zero[key]};" for key in fields)
        top += f"      default: begin {defaults} end\n    endcase\n  end\n"
    return text[:match.start()] + top + "endmodule" + text[match.end():]


def optimize(source, families):
    if 'neat_mem' in families:
        banks = re.findall(r'^module neat_rom_bank_\d_\d\(.*?^endmodule', snn_only(source), re.M | re.S)
        if len(banks) != 8:
            raise ValueError('Expected the fixed spiking ROM bank layout')
        for bank in banks:
            width = int(re.search(r'output wire \[(\d+):0\] w', bank)[1]) + 1
            expected = {bit for bit in range(width) if bit % 8 < 3}
            branches = bank.split('`ifdef NEAT_SYNTH', 1)[1].split('`endif', 1)[0].split('`else')
            if len(branches) != 2 or any(not expected <= set(map(int, re.findall(
                    r"^  assign w\[(\d+)\] = 1'b0;$", branch, re.M))) for branch in branches):
                raise ValueError('Spiking ROM has a nonzero code bit behind a disabled low-word clock')
        source = patch_rom(source)
        source = share_filter_roms(source)
    for family in families:
        constants = family + '_rom_c'
        module, = re.finditer(rf'^module {constants}\b.*?^endmodule', source, re.S | re.M)
        if 'input wire en,' in module[0]:
            source = split_table(source, constants, alias_first_poles=True)
        elif 'input wire p1, p2, pu' not in module[0]:
            raise ValueError(f'Unexpected constant ROM port shape: {constants}')
        for layer in (1, 2, 3):
            source = share_stage_decoder(source, family, layer, isolate_low=False)
        start, rows = rows_from(family + '_rom_in', source)
        replacement, _ = factored_rom(family + '_rom_in', rows)
        source = source[:start.start()] + replacement + source[start.end():]
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-weights', type=Path, required=True)
    parser.add_argument('--e5-rom', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    children = ((args.base_weights, ('neat_mem', 'neat_mem2'), 'neat_weights.vh'),
                (args.e5_rom, ('neat_e5',), 'neat_e5_rom_generated.vh'))
    for source, families, name in children:
        value = optimize(source.read_text(), families)
        (args.out / name).write_text(value, newline='\n')


if __name__ == '__main__':
    main()
