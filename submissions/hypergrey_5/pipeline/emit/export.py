#!/usr/bin/env python3
"""Serialize regenerated Hyper Grey model exports into the NEAT session layout."""

import argparse
from collections.abc import Mapping
from hashlib import sha256
import json
import math
from pathlib import Path
import re


SESSIONS = ('indy_20160622_01', 'indy_20160630_01', 'indy_20170131_02')
VERILOG = ('.v', '.vh', '.sv', '.svh')
IMAGE = 'neat_weights.hex'
CORE_FILES = ('neat_config.vh', 'neat_mem_config.vh', 'neat_mem2_config.vh', 'neat_e5_config.vh',
              'neat_weights.vh', 'neat_e5_rom_generated.vh', 'neat_mem_four.vh')
HEAD_FILES = ('forest_parameters.svh', 'forest_rom_generated.vh', 'forest_features_generated.vh',
              'sparse_native_observer_generated.vh', 'hyper_grey_electrodes.vh', 'event_biphasic_lanes.vh')


def load_words(path):
    words = {}
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.split('//', 1)[0].strip()
        if not line:
            continue
        parsed = re.fullmatch(r'@([0-9a-fA-F]{1,4})\s+([0-9a-fA-F]{1,8}|1[0-9a-fA-F]{8})', line)
        if not parsed:
            raise ValueError(f'{path}:{number} is not one supported configuration word')
        address, value = (int(part, 16) for part in parsed.groups())
        if address in words:
            raise ValueError(f'Duplicate address {address:04x} in {path}')
        words[address] = value & 0xffffffff
    if not words:
        raise ValueError(f'Empty model image {path}')
    return words


def format_words(words):
    if any(not 0 <= addr <= 0xffff or not 0 <= word <= 0xffffffff for addr, word in words.items()):
        raise ValueError('Configuration requires 16-bit addresses and 32-bit data')
    return ''.join(f'@{addr:04x} {words[addr]:08x}\n' for addr in sorted(words))


def unpack(words, address, width):
    return sum(words[address + i] << (32 * i) for i in range((width + 31) // 32)) & ((1 << width) - 1)


def partition(values, width):
    if len(values) != len(SESSIONS):
        raise ValueError('Shared read masks require every configured session')
    common = values[0]
    variable = 0
    for value in values:
        if value < 0 or value.bit_length() > width:
            raise ValueError('Configuration field does not fit its declared width')
        variable |= common ^ value
    fixed = common & ~variable
    if any((value & variable) | fixed != value for value in values):
        raise ValueError('Read-mask partition changed a session')
    return variable, fixed


def numeric_define(source, name):
    match = re.search(rf'^`define {name}\s+(\d+)\s*$', source, re.M)
    if match is None or int(match[1]) == 0:
        raise ValueError(f'Missing positive geometry macro {name}')
    return int(match[1])


def masks(images, common):
    entries = [images[sid] for sid in SESSIONS]
    config = common['neat_config.vh']
    rows = 97
    row_width = 4 * numeric_define(config, 'NEAT_FB_P')
    row_words = (row_width + 31) // 32
    filter_width = 6 * 8 * numeric_define(config, 'NEAT_FB_H2')
    projection = [sum(unpack(image, row * row_words, row_width) << (row_width * row)
                      for row in range(rows)) for image in entries]
    filter_codes = [unpack(image, rows * row_words, filter_width) for image in entries]
    hdl = '// Generated from the three fitted images. Identical across sessions.\n'
    report = {}
    for name, values, width in (('WIN', projection, rows * row_width), ('RO', filter_codes, filter_width)):
        variable, fixed = partition(values, width)
        hdl += (f"  localparam [{width-1}:0] {name}_VAR = {width}'h{variable:x};\n"
                f"  localparam [{width-1}:0] {name}_FIXED = {width}'h{fixed:x};\n")
        report[name] = {'bits': width, 'writable_bits': variable.bit_count()}

    read = '`ifndef HYPER_GREY_READ_MASKS_VH\n`define HYPER_GREY_READ_MASKS_VH\n'
    for name, stem, addr in (('MEM_A', 'neat_mem', 0x0c01), ('MEM_B', 'neat_mem2', 0x1001),
                              ('E5', 'neat_e5', 0x1401)):
        source = common[stem + '_config.vh']
        width = 6 * numeric_define(source, stem.upper() + '_H')
        # The shared neat_mem uses the same five-bit cells for Memory B.
        cb = numeric_define(common['neat_mem_config.vh'], 'NEAT_MEM_CB') if name != 'E5' else numeric_define(source, 'NEAT_E5_CB')
        width *= cb
        variable, fixed = partition([unpack(image, addr, width) for image in entries], width)
        read += (f"`define HG_{name}_WRITABLE {width}'h{variable:x}\n"
                 f"`define HG_{name}_FIXED {width}'h{fixed:x}\n")
        report[name] = {'bits': width, 'writable_bits': variable.bit_count()}
    return hdl, read + '`endif\n', report


def append_words(image, start, values):
    end = start + len(values)
    if set(image).intersection(range(start, end)):
        raise ValueError(f'Image extension overlaps addresses {start:04x}–{end-1:04x}')
    image.update((start + offset, word) for offset, word in enumerate(values))


def gain_word(image, gains):
    if len(gains) != 3 or any(len(pair) != 2 or any(not 0 <= int(gain) < 16 for gain in pair) for pair in gains):
        raise ValueError('Forest gains must be three pairs of unsigned four-bit codes')
    code = sum(int(gains[arm][axis]) << (12 * axis + 4 * arm) for arm in range(3) for axis in range(2))
    image[0x1c02] = (image[0x1c02] & 0xff000000) | code


def _pair(value):
    if len(value) != 2:
        raise ValueError('Expected an ordered X/Y pair')
    return tuple(int(term) for term in value)


def event_words(weights):
    codes = [_pair(code) for code in weights['code']]
    shifts = _pair(weights['shift'])
    bias = _pair(weights['bias'])
    if len(codes) != 12 or any(not -32 <= v <= 31 for row in codes for v in row):
        raise ValueError('Event correction needs twelve signed six-bit terms per axis')
    if any(not -7 <= v <= 0 for v in shifts) or any(not -32768 <= v <= 32767 for v in bias):
        raise ValueError('Event shifts or bias do not fit the fixed architecture')
    return [*((a & 63) | ((b & 63) << 6) for a, b in codes),
            (-shifts[0]) | ((-shifts[1]) << 3), *(v & 0xffff for v in bias)]


def observer_words(codes, bias, gains):
    if len(codes) != 4 or any(int(w) not in (-1, 0, 1) for w in codes):
        raise ValueError('Observer readout requires four signed unit coefficients')
    b0, b1 = _pair(bias)
    if any(not -32768 <= v <= 32767 for v in (b0, b1)):
        raise ValueError('Observer biases do not fit signed sixteen bits')
    if len(gains) != 3 or any(len(pair) != 2 or any(int(gain) not in (0, 1, 2, 4, 6, 8, 10, 12, 16)
                                                   for gain in pair) for pair in gains):
        raise ValueError('Expected three ordered pairs of implemented observer gains')
    packed_gains = sum(int(gain) << (5 * (2 * regime + axis))
                       for regime, pair in enumerate(gains) for axis, gain in enumerate(pair))
    weight_word = sum((int(weight) & 3) << (2 * i) for i, weight in enumerate(codes))
    return [weight_word, b0 & 0xffff, b1 & 0xffff, packed_gains]


def event_headers(atoms):
    if len(atoms) != 12:
        raise ValueError('The deployed event block requires twelve atoms')
    electrodes = [int(atom['ch']) for atom in atoms]
    if any(not 0 <= ch < 96 for ch in electrodes) or any(int(a['lag']) != 0 for a in atoms):
        raise ValueError('This event architecture requires legal zero-lag electrode atoms')
    widths = [int(atom['width']) for atom in atoms]
    if set(widths) - {3, 12}:
        raise ValueError('Unsupported event history width')
    pins = '`ifndef HYPER_GREY_ELECTRODES_VH\n`define HYPER_GREY_ELECTRODES_VH\n'
    pins += ''.join(f"`define HG_EVENT_CH_{i} 7'd{electrode}\n" for i, electrode in enumerate(electrodes)) + '`endif\n'
    lanes = ['  wire [35:0] motion_step;', '  wire [11:0] changed;']
    for width in sorted(set(widths)):
        selected = [i for i, value in enumerate(widths) if value == width]
        count = len(selected)
        hits = '{' + ','.join(f'hits[{i}]' for i in reversed(selected)) + '}'
        ring = (f'biphasic_ring #(.W(3),.N({count}))' if width == 3 else
                f'biphasic_banked_ring #(.N({count}),.ISOLATE_DATA(1))')
        lanes += [f'  wire [{3*count-1}:0] u_{width};', f'  wire [{count-1}:0] s_{width};',
                  f'  {ring} u_g{width}(.clk(clk),.reset(reset),.observe(observe),',
                  f'    .hits({hits}),.step(u_{width}),.changed(s_{width}));']
        for lane, index in enumerate(selected):
            lanes += [f'  assign motion_step[{3*index}+:3]=u_{width}[{3*lane}+:3];',
                      f'  assign changed[{index}]=s_{width}[{lane}];']
    return pins, '\n'.join(lanes) + '\n'


def load_common(core, heads):
    files = {}
    for folder, names in ((core, CORE_FILES), (heads, HEAD_FILES)):
        for name in names:
            source = (folder / name).read_text()
            if '`include' in source:
                raise ValueError(f'Generated header may not include another file: {name}')
            files[name] = source
    return files


def publish(root, session, common, images, affine):
    filter_header, memory_header, report = masks(images, common)
    common = {**common, 'neat_fb_masks.vh': filter_header, 'neat_read_masks.vh': memory_header}
    entry = affine[session]
    if set(entry) != {'x', 'y'} or any(len(pair) != 2 or any(not math.isfinite(value) for value in pair)
                                        for pair in entry.values()):
        raise ValueError('Expected finite slope/intercept pairs for both scoring axes')
    folder = root / 'rtl/gen' / session
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in sorted(common.items()):
        if Path(name).name != name or Path(name).suffix not in VERILOG or '`include' in source:
            raise ValueError(f'Invalid common generated filename or source: {name}')
        (folder / name).write_text(source, newline='\n')
    (folder / IMAGE).write_text(format_words(images[session]), newline='\n')
    manifest = root / 'submission.json'
    settings = json.loads(manifest.read_text())
    settings.setdefault('sessions', {}).setdefault(session, {})['affine'] = entry
    manifest.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + '\n', newline='\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Submission skeleton with static RTL and submission.json')
    parser.add_argument('--core', type=Path, required=True, help='Fresh model-derived common core headers')
    parser.add_argument('--heads', type=Path, required=True, help='Fresh model-derived forest and correction headers')
    parser.add_argument('--images', type=Path, required=True, help='Fresh complete images named <session>.hex')
    parser.add_argument('--affine', type=Path, required=True, help='Fresh session-to-affine map')
    parser.add_argument('--session', choices=SESSIONS, required=True)
    args = parser.parse_args()
    images = {sid: load_words(args.images / (sid + '.hex')) for sid in SESSIONS}
    report = publish(args.root, args.session, load_common(args.core, args.heads), images,
                     json.loads(args.affine.read_text()))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
