#!/usr/bin/env python3
"""Pack the trained native readouts and fitted correction fields into session images."""

import argparse
import json
from pathlib import Path

import numpy as np

from export import SESSIONS, append_words, format_words, load_words


def insert(words, start, values):
    words.update((start + i, int(word)) for i, word in enumerate(values))


def pack(values, width, divisor=1):
    values = np.asarray(values, dtype=np.int64).ravel()
    if (values % divisor).any():
        raise ValueError('Readout codes do not respect the configured quantization')
    codes = values // divisor
    if np.any(codes < -(1 << (width - 1))) or np.any(codes >= 1 << (width - 1)):
        raise ValueError('Readout code overflows storage')
    value = sum((int(code) & ((1 << width) - 1)) << (width * i) for i, code in enumerate(codes))
    return [(value >> (32 * j)) & 0xffffffff for j in range((width * codes.size + 31) // 32)]


def taps(values):
    if not (values.ndim == 3 and values.shape[0] == 3 and values.shape[2] == 2):
        raise ValueError('Expected the three X/Y taps per native hidden unit')
    return values.transpose(1, 0, 2).ravel()


def native_image(original, model, e5_threshold):
    words = dict(original)
    filters = model['V']
    snn = model['W2']
    shifts = [int(q) for q in model['Q']]
    if filters.shape != (3, 368, 2) or snn.shape != (2, 160, 2):
        raise ValueError('Model tensors disagree with the deployed native architecture')
    if len(shifts) != 2 or any(not 0 <= q <= 15 for q in shifts):
        raise ValueError('Native mixing uses two unsigned four-bit shifts')
    if (snn % 64).any() or snn.min() < -2048 or snn.max() > 2047:
        raise ValueError('Spiking readout exceeds its signed twelve-bit quantized lanes')
    if not 0 <= int(e5_threshold) <= 255 or (filters[:, :48] % 8).any():
        raise ValueError('Unexpected E5 threshold or filter readout quantization')
    insert(words, 97 * 3, pack(taps(filters[:, :48]), 8))
    for chunk, row in enumerate(snn.transpose(0, 2, 1).reshape(-1, snn.shape[1])):
        packed = (row[::2] & 0xfff) | ((row[1::2] & 0xfff) << 16)
        insert(words, 0x0400 + snn.shape[1] // 4 + chunk * len(packed), packed)
    words[0x0800] = shifts[0] | (shifts[1] << 8)
    words[0x1400] = int(e5_threshold)
    for addr, start, stop in ((0x0c01, 48, 160), (0x1001, 160, 256), (0x1401, 256, 368)):
        insert(words, addr, pack(taps(filters[:, start:stop]), 5, divisor=8))
    return words


def forest_words(params, gains):
    center = [int(x) for x in params['base_center']]
    shifts = [int(x) - 11 for x in params['base_shift']] + [int(x) - 13 for x in params['target_shift']]
    if len(center) != 2 or any(not -(1 << 31) <= x < (1 << 31) for x in center):
        raise ValueError('Forest centers must be signed 32-bit values')
    if len(shifts) != 4 or any(x not in (0, 1) for x in shifts):
        raise ValueError('Forest and correction shifts must fit the fixed pre/post scaling')
    if len(gains) != 3 or any(len(pair) != 2 or any(int(v) not in (0, 1, 2, 4, 6, 8) for v in pair)
                              for pair in gains):
        raise ValueError('Expected three ordered forest gain pairs supported by the readout')
    word = sum(v << (24 + i) for i, v in enumerate(shifts))
    word |= sum(int(gains[regime][axis]) << (12 * axis + 4 * regime) for axis in range(2) for regime in range(3))
    return [*(x & 0xffffffff for x in center), word]


def affine(model):
    return {axis: [float(model['a'][i]), float(model['b'][i])] for i, axis in enumerate('xy')}


def compose(upstream, fits, e5, forest_params=None, forest_model=None, corrections=None):
    images, readout = {}, {}
    if (forest_params is None) != (forest_model is None):
        raise ValueError('Forest parameters and selected model must be supplied together')
    if corrections is not None and forest_model is None:
        raise ValueError('The two frozen corrections depend on the routed forest')
    config = json.loads((forest_model / 'frozen.json').read_text()) if forest_model else None
    with np.load(e5, allow_pickle=False) as memory:
        for sid in SESSIONS:
            with np.load(fits / f'{sid}-add_e5.npz', allow_pickle=False) as fit:
                words = native_image(load_words(upstream / sid / 'neat_weights.hex'), fit, memory[f'{sid}__th'])
                readout[sid] = affine(fit)
            if config:
                gains = config['sessions'][sid]['selected']['routed']['gains']
                with np.load(forest_params / f'{sid}-params.npz', allow_pickle=False) as params:
                    append_words(words, 0x1c00, forest_words(params, gains))
            if corrections:
                words_for_session = corrections[sid]
                addresses = {f'{base+i:04x}' for base, count in ((0x1d00, 4), (0x1e00, 15)) for i in range(count)}
                if set(words_for_session) != addresses:
                    raise ValueError('Expected four observer and fifteen event correction addresses')
                observer = [int(words_for_session[f'{0x1d00+i:04x}'], 16) for i in range(4)]
                event = [int(words_for_session[f'{0x1e00+i:04x}'], 16) for i in range(15)]
                append_words(words, 0x1d00, observer)
                append_words(words, 0x1e00, event)
            images[sid] = words
    return images, readout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path, required=True, help='Fresh upstream rtl/gen directory')
    parser.add_argument('--fits', type=Path, required=True, help='Fresh joined native readout tensors')
    parser.add_argument('--e5', type=Path, required=True, help='Fresh multihorizon model and thresholds')
    parser.add_argument('--forest-params', type=Path)
    parser.add_argument('--forest-model', type=Path)
    parser.add_argument('--corrections', type=Path, help='Fresh model-derived packed correction words')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    correction = json.loads(args.corrections.read_text()) if args.corrections else None
    images, readout = compose(args.upstream, args.fits, args.e5, args.forest_params, args.forest_model, correction)
    args.out.mkdir(parents=True, exist_ok=False)
    for sid, words in images.items():
        (args.out / f'{sid}.hex').write_text(format_words(words), newline='\n')
    (args.out / 'affine.json').write_text(json.dumps(readout, indent=2) + '\n', newline='\n')


if __name__ == '__main__':
    main()
