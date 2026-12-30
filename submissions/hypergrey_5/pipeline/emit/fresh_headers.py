#!/usr/bin/env python3
"""Build all common Verilog headers exclusively from freshly trained outputs."""

import argparse
import json
from pathlib import Path
import re

import numpy as np

from core_roms import optimize
from export import CORE_FILES, HEAD_FILES, SESSIONS, event_headers
from memory_tables import e5_from_model


UPSTREAM = ('neat_config.vh', 'neat_mem_config.vh', 'neat_mem2_config.vh', 'neat_weights.vh')
DOTS = (0, 1, 4, 5)
TAPS = (20, 21, 40, 1)
AXES = (0, 1, 1, 1)


def literal(value):
    value = int(value)
    if not -(1 << 25) <= value < (1 << 25):
        raise ValueError('Observer normalization center exceeds signed 26 bits')
    return f"-26'sd{-value}" if value < 0 else f"26'sd{value}"


def scale(value):
    value = int(value)
    if abs(value) >= 26:
        raise ValueError('Observer normalization shift exceeds its code width')
    return f"{'<<<' if value >= 0 else '>>>'} {abs(value)}"


def observer_source(template, observer):
    generated = template
    granted = set(zip(AXES, TAPS))
    for i, sid in enumerate(SESSIONS):
        weights = observer[f'{i}_w']
        supports = observer[f'{i}_support']
        if int(np.asarray(observer[f'{i}_fractional']).item()) != 0:
            raise ValueError(f'{sid} observer correction requires signed unit coefficients')
        if len(weights) != 2 or supports.shape != weights.T.shape or int(np.abs(weights).max()) > 1:
            raise ValueError(f'{sid} observer terms do not fit this architecture')
        active = {(axis, int(tap)) for axis in range(2)
                  for tap, coefficient in zip(supports[:, axis], weights[axis], strict=True) if coefficient}
        if not active <= granted:
            raise ValueError(f'{sid} active observer support exceeds the deployed architecture: {active - granted}')
    for lane in DOTS:
        center, shift = (observer[key][lane] for key in ('dot_center', 'dot_shift'))
        marker = f'@HG_OBSERVER_DOT_{lane}@'
        value = f'wire signed [25:0] normalized_{lane} = (input_{lane} - ({literal(center)})) {scale(shift)};'
        if generated.count(marker) != 1:
            raise ValueError(f'Missing unique observer dot template field {lane}')
        generated = generated.replace(marker, value)
    for lane, tap in enumerate(TAPS):
        center, shift = (observer[key][tap] for key in ('center', 'shift'))
        marker = f'@HG_OBSERVER_TAP_{lane}@'
        value = f'wire signed [7:0] n{lane} = clip8((raw_{lane} - ({literal(center)})) {scale(shift)});'
        if generated.count(marker) != 1:
            raise ValueError(f'Missing unique observer readout template field {lane}')
        generated = generated.replace(marker, value)
    if '@HG_OBSERVER_' in generated:
        raise ValueError('Observer template contains an unfilled fitted field')
    return generated


def memory_four_header(a, b, e5):
    """Provision the magnitude-four path in every column that needs it."""
    rows = ["`ifndef HG_NEAT_MEM_FOUR_VH", "`define HG_NEAT_MEM_FOUR_VH"]
    for label, model, width in (("MEM_A", a, 112), ("MEM_B", b, 96), ("E5", e5, 112)):
        matrices = [np.asarray(model[key], dtype=np.int64) for key in ("W1", "Wi", "Wr")]
        if any(weight.ndim != 2 or weight.shape[1] != width for weight in matrices):
            raise ValueError(f"{label} weights do not match the memory geometry")
        used = np.any(np.abs(np.concatenate(matrices, axis=0)) == 4, axis=0)
        word = sum(int(value) << bit for bit, value in enumerate(used))
        rows.append(f"`define HG_{label}_FOUR {width}'h{word:0{width // 4}x}")
    return "\n".join([*rows, "`endif", ""])


def build_core(upstream, e5, native_models):
    result = {}
    for name in UPSTREAM:
        data = (upstream / SESSIONS[0] / name).read_bytes()
        if any((upstream / sid / name).read_bytes() != data for sid in SESSIONS[1:]):
            raise ValueError(f'Fresh upstream {name} differs across sessions')
        result[name] = data.decode('utf-8')
    result['neat_weights.vh'] = optimize(result['neat_weights.vh'], ('neat_mem', 'neat_mem2'))
    config, rom = e5_from_model(e5)
    result['neat_e5_config.vh'] = config
    result['neat_e5_rom_generated.vh'] = optimize(rom, ('neat_e5',))
    with np.load(native_models / "mem_a.npz", allow_pickle=False) as a, \
         np.load(native_models / "mem_b.npz", allow_pickle=False) as b, \
         np.load(e5, allow_pickle=False) as e5_model:
        result['neat_mem_four.vh'] = memory_four_header(a, b, e5_model)
    return result


def declare_hit_clocks(source):
    """Move unchanged hit-clock declarations before the first always block."""
    clocks = re.findall(r'^  wire hit_clock_\d+;\n', source, re.M)
    if not clocks:
        return source
    for declaration in clocks:
        source = source.replace(declaration, '')
    anchor = '  wire event_clock, tick_clock;\n'
    if source.count(anchor) != 1:
        raise ValueError('Missing forest clock declaration anchor')
    return source.replace(anchor, anchor + ''.join(clocks))


def check_forest_bounds(path):
    """Bound signed accumulator values over every reachable leaf prefix."""
    with np.load(path, allow_pickle=False) as data:
        for expert in range(3):
            columns = data[f'routed_{expert}_columns']
            leaves = data[f'routed_{expert}_leaves']
            low = np.zeros(2, dtype=np.int64)
            high = np.zeros(2, dtype=np.int64)
            for tree in range(32):
                pending = [0]
                terminals = []
                while pending:
                    node = pending.pop()
                    if columns[tree, node] < 0:
                        terminals.append(leaves[tree, node])
                    else:
                        pending.extend((2 * node + 1, 2 * node + 2))
                low += np.minimum(0, np.min(terminals, axis=0))
                high += np.maximum(0, np.max(terminals, axis=0))
            if np.any(low < -2048) or np.any(high > 2047):
                raise ValueError(f'Expert {expert} can exceed the deployed signed twelve-bit accumulator')


def build_heads(forest, correction, template):
    forest_model = json.loads((forest / 'model/frozen.json').read_text())
    if any(forest_model['sessions'][sid]['selected']['routed']['trees'] != 32 for sid in SESSIONS):
        raise ValueError('The deployed architecture evaluates exactly 32 trees per expert')
    check_forest_bounds(forest / 'model/forests.npz')
    result = {target: (forest / 'rtl' / original).read_text()
              for original, target in (('forest_parameters.svh', 'forest_parameters.svh'),
                                       ('forest_rom.sv', 'forest_rom_generated.vh'),
                                       ('forest_features.sv', 'forest_features_generated.vh'))}
    result['forest_features_generated.vh'] = declare_hit_clocks(result['forest_features_generated.vh'])
    with np.load(correction / 'observer.npz', allow_pickle=False) as model:
        result['sparse_native_observer_generated.vh'] = observer_source(template.read_text(), model)
    selected = json.loads((correction / 'frozen.json').read_text())['tested']['masked_selected']
    pins, lanes = event_headers(selected['atoms'])
    result['hyper_grey_electrodes.vh'] = pins
    result['event_biphasic_lanes.vh'] = lanes
    return result


def emit(upstream, e5, native_models, forest, correction, template, out):
    core = build_core(upstream, e5, native_models)
    heads = build_heads(forest, correction, template)
    for kind, values, expected in (('core', core, CORE_FILES), ('heads', heads, HEAD_FILES)):
        if set(values) != set(expected) or any('`include' in source for source in values.values()):
            raise ValueError(f'Generated {kind} does not satisfy the common header contract')
        path = out / kind
        path.mkdir(parents=True)
        for name, source in sorted(values.items()):
            (path / name).write_text(source, newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path, required=True, help='Fresh upstream rtl/gen output')
    parser.add_argument('--native-models', type=Path, required=True, help='Fresh upstream native models directory')
    parser.add_argument('--e5', type=Path, required=True, help='Fresh E5 model')
    parser.add_argument('--forest', type=Path, required=True, help='Fresh fit_forest.py output')
    parser.add_argument('--corrections', type=Path, required=True, help='Fresh correction_fit.py output')
    parser.add_argument('--observer-template', type=Path, required=True, help='Static template with learned fields removed')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    emit(args.upstream, args.e5, args.native_models, args.forest, args.corrections, args.observer_template, args.out)


if __name__ == '__main__':
    main()
