#!/usr/bin/env python3
"""Fit only a bounded per-session projection adapter for an event-paced memory.

The shared recurrent network is frozen. Only rank-four projection offsets and
temporary velocity heads train. The final latched projection words may differ
from the warm start by at most one signed 4-bit code per weight. No adapter
matrix product needs to run in hardware.
"""

import argparse
from pathlib import Path
import sys
import time

import numpy as np
import torch


REFERENCE = Path(__file__).resolve().parent / "upstream" / "pipeline"
sys.path.insert(0, str(REFERENCE))
from mem_model import SESSIONS, SHIFT, convert, pace, per_bin, replay, threshold


def permitted_recordings(source, pace_factor):
    datasets = []
    for session in SESSIONS:
        with np.load(source / f"{session}.npz", allow_pickle=False) as dataset:
            last = int(dataset["ind_val"][-1]) + 1
            test = dataset["ind_test"]
            spikes, labels = dataset["spikes"], dataset["vel"]
            if test[0] != last or not bool(dataset["test_labels_hidden"]) or (
                    spikes[test].any() or not np.isnan(labels[test]).all()):
                raise ValueError(f"Expected masked test data for {session}")
            events = (spikes[:last] > 0).astype(np.uint8)
            targets = labels[:last].astype(np.float64)
        count = threshold(pace_factor, events)
        pulses, bins = pace(events, count)
        mean = pulses.mean(axis=0)
        centered = ((targets[bins] - targets.mean(0)) / targets.std(0)).astype(np.float32)
        datasets.append(dict(input=torch.from_numpy(pulses.astype(np.float32)), target=torch.from_numpy(centered),
                             bins=bins, n=last, threshold=count, event_mean=mean))
    return datasets


def quantize_straight_through(x, scale, minimum, maximum):
    code = x.round().clamp(minimum, maximum)
    return (x + (code - x).detach()) * scale


@torch.jit.script
def deadband(x, distance: float):
    sent = torch.zeros_like(x[:, :, 0])
    output = []
    for current in x.unbind(2):
        sent = torch.where((sent - current).abs() >= distance, current, sent)
        output.append(sent)
    return torch.stack(output, 2)


@torch.jit.script
def memory_loop(drive, recurrent, leak, limit: float, levels: float):
    cell = torch.zeros_like(drive[:, :, 0])
    visible = cell
    outcomes = []
    for new in drive.unbind(2):
        cell = cell + leak * (new + visible @ recurrent - cell)
        active = cell.clamp(0.0, limit)
        visible = active + ((active * levels).round() / levels - active).detach()
        outcomes.append(visible)
    return torch.stack(outcomes, 2)


def memory_features(inputs, projection, common, args, input_mean, kernels):
    levels = float(2 ** (args["sb"] - 2))
    top = float((2 ** args["sb"] - 1) / levels)
    drive = torch.einsum("sbti,sip->sbtp", inputs, projection)
    baseline = torch.einsum("i,sip->sp", input_mean, projection)[:, None, None]
    frames = drive.shape[2]
    spectrum = torch.fft.rfft(drive, 2 * frames, dim=2)
    filters = []
    for shift, frequency in zip(args["kf"], kernels):
        y = torch.fft.irfft(spectrum * frequency, 2 * frames, dim=2)[:, :, :frames]
        scale = args["sdx"] * .5 * 2.0 ** SHIFT[shift]
        filters.append((y - baseline) / scale)
    values = torch.cat(filters, -1)
    quantized = quantize_straight_through(values * levels, 1.0 / levels, -top * levels, top * levels)
    sent = quantized + (deadband(quantized.detach(), 2.0 / levels - 1e-4) - quantized).detach()
    leg = sent @ common["W1"].T + common["b1"]
    leg = quantize_straight_through(leg * levels, 1.0 / levels, 0.0, top * levels)
    leg = leg + (deadband(leg.detach(), 2.0 / levels - 1e-4) - leg).detach()
    leak = 2.0 ** -(torch.arange(int(args["h"])) % 4).float()
    return memory_loop(leg @ common["Wi"].T + common["b2"], common["Wr"].T, leak, top, levels)


def fit(common, settings, datasets, base_code, step, mean, steps, batch, rank, seed,
        shared=False, fast_emphasis=0.0):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    n_session, electrodes, projections = len(SESSIONS), *base_code.shape
    width = int(settings["h"])
    frames = int(512 / settings["E"])
    basis = torch.arange(frames)
    kernels = [torch.fft.rfft(2.0 ** -k * (1.0 - 2.0 ** -k) ** basis.float(), 2 * frames)[None, None, :, None]
               for k in settings["kf"]]
    adapters = 1 if shared else n_session
    left = (torch.randn(adapters, electrodes, rank) * .35).requires_grad_()
    right = torch.zeros(adapters, rank, projections, requires_grad=True)
    head = (torch.randn(n_session, width, 2) * .04).requires_grad_()
    bias = torch.zeros(n_session, 2, requires_grad=True)
    optimizer = torch.optim.Adam([dict(params=[left, right], lr=.018), dict(params=[head, bias], lr=.006)])
    left_ema = left.detach().clone()
    right_ema = right.detach().clone()
    t0 = time.monotonic()
    for epoch in range(1, steps + 1):
        sequences, labels = [], []
        for session in datasets:
            max_start = len(session["input"]) - frames
            options = np.arange(0, max_start + 1, 8)
            weights = .5 ** ((max_start - options) / (120000 / settings["E"]))
            starts = rng.choice(options, batch, p=weights / weights.sum())
            indexes = torch.from_numpy(starts)[:, None] + basis
            sequences.append(session["input"][indexes])
            labels.append(session["target"][indexes])
        change = torch.tanh(left @ right)
        trial_code = base_code + (change if epoch > 75 else change.detach())
        projection = quantize_straight_through(trial_code, step, -7.0, 7.0)
        visible = memory_features(torch.stack(sequences), projection.expand(n_session, -1, -1), common,
                                  settings, mean, kernels)
        speed = torch.einsum("sbth,shv->sbtv", visible, head) + bias[:, None, None]
        target = torch.stack(labels)[:, :, frames // 3:]
        error = speed[:, :, frames // 3:] - target
        squared = error.square().mean(-1)
        if fast_emphasis:
            relative_speed = target.norm(dim=-1)
            weight = 1 + fast_emphasis * ((relative_speed - 1.5) / 1.5).clamp(0, 1)
            squared = squared * (weight / weight.mean())
        loss = squared.mean() + .12 * change.square().mean()
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_([left, right, head, bias], 1.0)
        optimizer.step()
        with torch.no_grad():
            momentum = min(.990, epoch / (epoch + 10))
            left_ema.lerp_(left, 1 - momentum)
            right_ema.lerp_(right, 1 - momentum)
        if epoch % 75 == 0 or epoch == steps:
            density = (projection.detach() != base_code * step).float().mean().item()
            print(f"step {epoch} loss {loss.item():.4f}, changed {density:.1%} of codes ({time.monotonic() - t0:.0f}s)", flush=True)
    return (base_code + torch.tanh(left_ema @ right_ema)).round().clamp(-7, 7).expand(n_session, -1, -1)


def write_integer_artifact(out, state, settings, datasets, mean, new_code, base_code, step):
    assert torch.max(torch.abs(new_code - base_code)) <= 1
    shared = convert({name: tensor.double().numpy() for name, tensor in state.items()}, settings, mean)
    artifact = dict(shared)
    maxima = {}
    for i, session in enumerate(SESSIONS):
        session_state = {**state, "pr": new_code[i] * step}
        integer = convert({name: tensor.double().numpy() for name, tensor in session_state.items()}, settings, mean)
        for name in ("Win", "off", "m"):
            artifact[f"{session}__{name}"] = integer[name]
        current = datasets[i]
        pulse_codes = current["input"].numpy().astype(np.int64)
        units = replay(integer, pulse_codes, maxima)
        artifact[f"{session}__units"] = per_bin(units, current["bins"], current["n"])
        artifact[f"{session}__th"] = current["threshold"]
        changed = int(torch.count_nonzero(new_code[i] - base_code))
        print(f"{session}: {changed} of {base_code.numel()} 4-bit weights changed", flush=True)
    artifact.update({f"max_{name}": value for name, value in maxima.items()})
    np.savez_compressed(out, **artifact)
    print(f"saved {out}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--steps", type=int, default=600)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--rank", type=int, default=4)
    parser.add_argument("--seed", type=int, default=911)
    parser.add_argument("--shared", action="store_true", help="use the same projection offsets in every session")
    parser.add_argument("--fast-emphasis", type=float, default=0.0, help="weight fast-training-target errors more")
    args = parser.parse_args()
    if args.fast_emphasis < 0:
        parser.error("--fast-emphasis must be nonnegative")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    checkpoint = torch.load(args.source, map_location="cpu", weights_only=True)
    state, settings = checkpoint["state"], checkpoint["args"]
    datasets = permitted_recordings(args.data, settings["E"])
    mean = np.mean([s["event_mean"] for s in datasets], axis=0)
    stock = convert({name: tensor.double().numpy() for name, tensor in state.items()}, settings, mean)
    code = torch.from_numpy(stock["Win"]).float()
    projection = state["pr"]
    step = (projection.abs().amax(0) / code.abs().amax(0).clamp_min(1)).clamp_min(1e-8)
    torch.testing.assert_close(code * step, projection, rtol=0, atol=1e-9)
    new = fit(state, settings, datasets, code, step, torch.from_numpy(mean).float(), args.steps, args.batch,
              args.rank, args.seed, args.shared, args.fast_emphasis)
    write_integer_artifact(args.output, state, settings, datasets, mean, new, code, step)


if __name__ == "__main__":
    main()
