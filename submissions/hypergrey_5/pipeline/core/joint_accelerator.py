"""Compile and bind the fixed-point readout fitting kernels."""

from ctypes import CDLL, c_int, c_void_p
from functools import lru_cache
from pathlib import Path
import subprocess

import numpy as np


def configure(upstream, out):
    global stock, NATIVE
    stock = upstream
    library = out / "joint_math.so"
    subprocess.run(["cc", "-O3", "-ffp-contract=off", "-shared", "-fPIC", "-o", library,
                    Path(__file__).with_name("joint_math.c"), "-lm"], check=True)
    NATIVE = CDLL(str(library))
    NATIVE.joint_features.argtypes = [c_int] * 3 + [c_void_p] * 5
    NATIVE.joint_features.restype = c_int
    NATIVE.refine_codes.argtypes = [c_int] * 2 + [c_void_p] * 5
    NATIVE.refine_codes.restype = None
    assert_parity()
    stock.moments = accelerated_moments
    stock.refine = accelerated_refine


def pointer(x):
    return x.ctypes.data


def accelerated_moments(spikes, units, velocity, train_bins, weights):
    if stock.K_SPIKE != (3, 5) or stock.K_UNIT != (0, 4, 7) or stock.HP != 11 or stock.EVERY != 4:
        raise ValueError("The accelerator must match the published temporal taps")
    spikes = np.ascontiguousarray(spikes, dtype=np.uint8)
    units = np.ascontiguousarray(units, dtype=np.uint8)
    ns, nu = spikes.shape[1], units.shape[1]
    d = 2 * ns + 3 * nu
    G = np.zeros((d + 3, d + 3))
    block = np.empty((stock.CHUNK, d))
    features = np.empty((stock.CHUNK, d + 3))
    features[:, -1] = 1
    for begin, end in ((0, train_bins), (train_bins, len(velocity))):
        states = np.zeros(d)
        low = np.zeros(d)
        for start in range(begin, end, 4 * stock.CHUNK):
            stop = min(end, start + 4 * stock.CHUNK)
            n = NATIVE.joint_features(stop - start, ns, nu, pointer(spikes[start:stop]), pointer(units[start:stop]),
                                      pointer(states), pointer(low), pointer(block))
            features[:n, :d] = block[:n]
            features[:n, d:d + 2] = velocity[start:stop:4]
            chunk = features[:n]
            G += (chunk * weights[start:stop:4, None]).T @ chunk
    return G


@lru_cache(maxsize=None)
def permutations(width):
    return np.stack([np.random.default_rng(sweep).permutation(width) for sweep in range(60)]).astype(np.int32)


def accelerated_refine(matrix, weights, step, limit):
    scaled = np.ascontiguousarray(matrix * step[:, None] * step[None, :])
    target = weights / step
    codes = np.rint(target).clip(-limit, limit)
    gradient = scaled @ (codes - target)
    order = permutations(len(codes))
    bound = np.ascontiguousarray(limit)
    NATIVE.refine_codes(len(codes), len(order), pointer(order), pointer(scaled), pointer(bound), pointer(codes), pointer(gradient))
    return codes, float((codes - target) @ scaled @ (codes - target))


def assert_parity():
    rng = np.random.default_rng(99)
    spikes = rng.integers(0, 2, (398, 8), dtype=np.uint8)
    units = rng.integers(0, 32, (398, 7), dtype=np.uint8)
    truth = rng.standard_normal((398, 2))
    weight = stock.bin_weights(293, len(truth))
    expected = stock.moments(spikes, units, truth, 293, weight)
    np.testing.assert_allclose(accelerated_moments(spikes, units, truth, 293, weight), expected, rtol=1e-13, atol=1e-13)
    for _ in range(4):
        z = rng.standard_normal((200, 42))
        matrix = z.T @ z
        target = rng.normal(0.0, 10.0, 42)
        step = rng.uniform(0.4, 2.0, 42)
        limits = rng.choice([15., 31.], 42)
        expected_code, expected_error = stock.refine(matrix, target, step, limits)
        actual_code, actual_error = accelerated_refine(matrix, target, step, limits)
        np.testing.assert_array_equal(actual_code, expected_code)
        np.testing.assert_allclose(actual_error, expected_error, rtol=1e-13, atol=1e-13)
