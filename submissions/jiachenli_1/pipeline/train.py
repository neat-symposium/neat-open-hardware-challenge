#!/usr/bin/env python3
"""Train the decoder and write models/model.json: the integers of the circuit and the read-out constants.

Usage: train.py <data_dir> [key=value ...]
The network is the circuit of rtl/ in floating point (model.py has it in integers): per session a projection W of the
96 channels onto P signals and an offset o, a bank of leaky integrators, and a hidden layer U, b with a read-out A that
the three sessions share. Gradient descent in PyTorch, on one CPU thread, fits all of it at once; W, o, U, b and A are
rounded in the forward pass, with straight-through gradients, after the first part of the training. At the end the
read-out constants a, b of each session are fitted by least squares on the outputs of the integer model.

By default the training uses the training and the validation block together, and writes the model. With fit=train it
uses the training block only, scores the integer model on the validation block and writes nothing: every choice in
CONFIG was made that way (README.md has the comparison). The test block is never read: the pipeline runs on data in
which it is blanked. The other keys are those of CONFIG.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as circuit  # noqa: E402

CONFIG = {
    "KS": "3,4,5,7",    # the leaks: integrator l forgets with a time constant of 2^K bins
    "P": 8,             # projected signals
    "H": 16,            # hidden units
    "W": "0,1,2,3,4,6,8,12",     # magnitudes of the input weights
    "U": "0,1,2,3,4,6,8,12",     # of the hidden weights
    "A": "0,1,2,3,4,6,8,12",     # of the read-out weights
    "nnz": 0,           # weights kept in each hidden unit (0: all)
    "drop": 0.1,        # channels dropped in a training sample
    "steps": 4000,
    "batch": 2048,
    "lr": 2.0,
    "every": 2,         # training uses every second bin
    "seed": 1,
    "fit": "all",       # all: training and validation block; train: the training block only
}


def settings(arguments):
    config = dict(CONFIG)
    for item in arguments:
        key, _, value = item.partition("=")
        if key not in config or not value:
            sys.exit(f"unknown setting {item}\n{__doc__}")
        config[key] = type(CONFIG[key])(value)
    return config


def features(spikes, ks, every):
    """The spikes of every channel through every leak, as running means: (bins / every, leaks, 96) in float32."""
    keep = (1.0 - 2.0 ** -np.array(ks, dtype=np.float64))[:, None]
    state = np.zeros((len(ks), spikes.shape[1]))
    out = np.empty((len(spikes) // every, len(ks), spikes.shape[1]), dtype=np.float32)
    for t in range(len(out) * every):
        state = state * keep + spikes[t] * (1.0 - keep)
        if t % every == every - 1:
            out[t // every] = state
    return torch.from_numpy(out)


def rounded(x, value):
    """value in the forward pass, the gradient of x in the backward pass."""
    return x + (value - x).detach()


def nearest(x, sizes):
    """Every number of x rounded to the nearest of the given magnitudes, with its sign."""
    levels = torch.tensor([float(s) for s in sizes.split(",")])
    size = levels[torch.bucketize(x.abs().contiguous(), (levels[1:] + levels[:-1]) / 2)]
    return rounded(x, size * x.sign())


class Network(torch.nn.Module):
    def __init__(self, config, ks, means):
        super().__init__()
        p, h, n = config["P"], config["H"], len(means)
        self.config, self.exact, self.pruned = config, False, 0.0
        self.W = torch.nn.Parameter(2.0 * torch.randn(n, 96, p))
        self.o = torch.nn.Parameter(-torch.einsum("ncp,nc->np", self.W.data, means))
        self.U = torch.nn.Parameter(1.5 * torch.randn(h, len(ks) * p))
        self.b = torch.nn.Parameter(torch.zeros(h))
        self.A = torch.nn.Parameter(torch.randn(2, h))
        self.scale = torch.nn.Parameter(torch.ones(n, 2))
        self.shift = torch.nn.Parameter(torch.zeros(n, 2))
        # what the rounding of the leak (up) and of the shift to 8 bits (down) adds to a mean, on average
        k = torch.tensor(ks, dtype=torch.float32)
        self.bias = (0.5 * (1 - 2.0 ** -k) - 0.5 * (1 - 2.0 ** -(k - 4).clamp(min=0)) / 16)[:, None]

    def weights(self):
        """W, o, U, b, A as the circuit has them, or before rounding in the first part of the training."""
        c, U = self.config, self.U
        if c["nnz"]:                                   # keep the largest weights of every hidden unit
            n = round(U.shape[1] - (U.shape[1] - c["nnz"]) * self.pruned)
            U = U * (U.abs() >= U.abs().topk(n, dim=1).values[:, -1:])
        if not self.exact:
            return self.W, self.o, U, self.b, self.A
        return (nearest(self.W, c["W"]), rounded(self.o, self.o.clamp(-8, 7).round()), nearest(U, c["U"]),
                rounded(self.b, (128 * self.b).round() / 128), nearest(self.A, c["A"]))

    def forward(self, i, f):
        W, o, U, b, A = self.weights()
        q = (f @ W[i] + o[i] + self.bias).clamp(-8, 127 / 16).flatten(1)      # in weight steps; the circuit has 16 q
        h = (q @ U.T / 8 + b).clamp(0, 255 / 16)                             # the circuit has 16 h
        return h @ A.T / 8 * self.scale[i] + self.shift[i]


def line(x, y):
    """Least-squares a, b of y = a x + b. math.fsum rounds exactly: the same bits on every run and machine."""
    mean_x, mean_y = math.fsum(x) / len(x), math.fsum(y) / len(y)
    a = math.fsum((x - mean_x) * (y - mean_y)) / math.fsum((x - mean_x) ** 2)
    return [a, mean_y - a * mean_x]


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    config, start = settings(sys.argv[2:]), time.time()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(config["seed"])
    draw = np.random.default_rng(config["seed"])
    ks = [int(k) for k in config["KS"].split(",")]

    data, sets = {}, []
    for s in circuit.SESSIONS:
        spikes, vel, blocks = circuit.load(Path(sys.argv[1]) / f"{s}.npz")
        n = int(blocks["train" if config["fit"] == "train" else "val"][-1]) + 1      # the blocks follow each other
        end = int(blocks["val"][-1]) + 1
        data[s] = (spikes[:end], vel[:end], n)
        f = features(spikes[:n], ks, config["every"])
        v = vel[config["every"] - 1: n: config["every"]][: len(f)]
        spread = vel[:n].std(axis=0)
        sets.append((f, torch.from_numpy((v / spread).astype(np.float32))))

    means = torch.from_numpy(np.stack([data[s][0][: data[s][2]].mean(axis=0, dtype=np.float64)
                                       for s in circuit.SESSIONS]).astype(np.float32))
    net, lr, steps = Network(config, ks, means), config["lr"], config["steps"]
    rates = {"W": 0.06, "o": 0.03, "U": 0.03, "b": 0.02, "A": 0.02, "scale": 0.01, "shift": 0.01}
    optimiser = torch.optim.Adam([{"params": [getattr(net, k)], "lr": r * lr} for k, r in rates.items()], foreach=False)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimiser, lambda t: min(1.0, (t + 1) / 100) * (0.02 + 0.49 * (1 + math.cos(math.pi * t / steps))))
    for step in range(steps):
        net.exact = step >= 0.3 * steps
        net.pruned = min(1.0, max(0.0, (step / steps - 0.2) / 0.4))
        loss = 0.0
        for i, (f, v) in enumerate(sets):
            rows = torch.from_numpy(draw.integers(0, len(f), config["batch"]))
            x = f[rows]
            if config["drop"]:
                x = x * (torch.rand(len(x), 1, 96) >= config["drop"]) / (1 - config["drop"])
            loss = loss + ((net(i, x) - v[rows]) ** 2).mean()
        optimiser.zero_grad()
        loss.backward()
        optimiser.step()
        schedule.step()
        if (step + 1) % 500 == 0:
            print(f"step {step + 1}: loss {loss.item() / 3:.4f}, {time.time() - start:.0f} s", flush=True)

    net.exact, net.pruned = True, 1.0
    with torch.no_grad():
        W, o, U, b, A = (x.round().to(torch.int64).tolist() if k != "b" else (128 * x).round().to(torch.int64).tolist()
                         for k, x in zip("WoUbA", net.weights()))
    result = {"config": config, "KS": ks, "U": U, "b": b, "A": A, "sessions": {}}
    scores = []
    for i, s in enumerate(circuit.SESSIONS):
        spikes, vel, n = data[s]
        result["sessions"][s] = {"W": W[i], "o": o[i]}
        out = circuit.outputs(spikes[:n], result, s)
        affine = {axis: line(out[:, j].astype(np.float64), vel[:n, j]) for j, axis in enumerate("xy")}
        result["sessions"][s]["affine"] = affine
        text = f"{s}: R² of the integer model on its training bins {circuit.r2(circuit.predict(out, affine), vel[:n]):.4f}"
        if n < len(spikes):
            scores.append(circuit.r2(circuit.predict(circuit.outputs(spikes[n:], result, s), affine), vel[n:]))
            text += f", on the validation block {scores[-1]:.4f}"
        print(text)
    used = sum(w != 0 for row in U for w in row)
    if scores:
        changed = " ".join(f"{k}={v}" for k, v in config.items() if v != CONFIG[k] and k != "fit") or "as shipped"
        print(f"validation R² {np.mean(scores):.4f} ({' '.join(f'{x:.3f}' for x in scores)}), {used} hidden weights, "
              f"{time.time() - start:.0f} s: {changed}")
    else:
        circuit.MODEL.parent.mkdir(exist_ok=True)
        circuit.MODEL.write_text(json.dumps(result) + "\n")
        print(f"wrote {circuit.MODEL.name}: {used} hidden weights, {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
