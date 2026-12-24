# D2 · Sparse three-bank decoder (low-power variant of Hyper Grey 3)

D2 is the "Three-bank directional readout" design of Hyper Grey (third entry), trained with **sparse connections**.
75 % of the input connections and 50 % of the internal connections of the spiking groups are removed during training,
and 50 % of the inner connections of the two filter networks. The circuit, its power-saving techniques and the
read-out are Hyper Grey's, unchanged. The aim is the same accuracy class at lower power.

The full history of the work that led to D2, with every approach we tried and its measured result, is in
[PREVIOUS_KNOWLEDGE.md](PREVIOUS_KNOWLEDGE.md).

## The design in plain words

The chip receives, every 4 ms, the list of the 96 electrodes that fired, and estimates the finger velocity in x and
y. It has three parts:

1. **Three spiking groups of 80 neurons.** Each neuron adds up the electrode events and the spikes of the other
   neurons of its group, leaks a little each step, and fires when its sum crosses a threshold.
2. **Two filter networks.** Each projects the 96 electrodes onto 20 signals, smooths them at four time scales, and
   passes them through two small neural layers.
3. **One joint read-out.** It combines slowly decaying traces of all spikes and filter outputs into the two velocity
   values.

The weights of the spiking groups and the hidden layers of the filter networks are hardwired in the circuit. The
per-session parts (the input matrices of the filter networks, the spiking biases and the read-out weights) are loaded
through the configuration port. A detailed description of the circuit is in
[Hyper Grey's README](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/fe948f3).

## What D2 changes

In an event-driven circuit, power follows activity. Each time a neuron receives an input through a nonzero weight,
its clock gate opens, its memory register is written and its adder switches. A zero weight leaves all of this idle.
Removing connections *during* training lets the network learn to work without them, at a small accuracy cost.

| Change | Where | What it does |
|---|---|---|
| Sparse spiking training | `pipeline/snn_train.py` (`--sparsity 0.75 --sparsity_r 0.5`, set in `pipeline/run_pipeline.sh`) | In each group, the smallest 75 % of the input weights and 50 % of the recurrent weights are set to zero. The share rises smoothly from 0 (first tenth of training) to its final value (seven tenths). Method of MASIHA's first entry. |
| Zeros kept in the refinement | `pipeline/warm_grid8.py` | Hyper Grey's 400-step refinement on the integer grid keeps the removed weights at zero. |
| Sparse filter networks | `pipeline/fb_train.py` (`SPARS = 0.5`) | Half of the weights of each hidden matrix are held at zero. The option was already in the code at 0; it follows MASIHA's low-power branch. |

Every changed line is marked with a comment that starts with `D2`. The Verilog in `rtl/` is Hyper Grey's, unchanged;
the generator writes the sparse weights into the same circuit.

Connections after training (spiking groups): input weights 25 % nonzero, recurrent weights 50 % nonzero, before
Hyper Grey's pruning of small recurrent weights.

## Results

All numbers below were measured by us. Power figures are estimates before layout (synthesised netlist, 100 bins per
session, zero-delay gate-level simulation, OpenSTA); the official measurement after layout is typically 1.5 to 1.9
times higher.

### Fair comparison (validation data, every part trained on the training data only)

| Design | Validation R² | Power before layout | Change |
|---|---|---|---|
| Hyper Grey 3's recipe | 0.7895 | 3.151 µW | — |
| **D2** | **0.7888** | **2.713 µW** | **−13.9 %** |

### Test score (trained on training and validation data, scored once on test)

| Design | Test R² | Per session (0622 / 0630 / 0131) |
|---|---|---|
| Hyper Grey 3, files shipped by Hyper Grey | 0.77731 | 0.8256 / 0.7020 / 0.8044 |
| Hyper Grey 3's pipeline, trained on our computer | 0.77532 | 0.8246 / 0.6992 / 0.8022 |
| **D2, this pipeline, trained on our computer** | **0.77168** | **0.8269 / 0.6907 / 0.7974** |

D2 and the second row were trained on the same computer with the same seeds (801, 802, 803; filter networks 2 and
17), so their difference (−0.0036) is the cost of the sparse training. The first two rows differ only by the
computer (−0.002). Two runs of this pipeline from scratch gave identical files. The Verilog circuit, simulated on all
292 305 test bins with the official testbench (Verilator), gave the same scores (0.82694 / 0.69071 / 0.79740) and
met real time on every bin.

### Power of the submitted build (before layout)

| Session | D2 | Hyper Grey 3 |
|---|---|---|
| indy_20160622_01 | 2.986 µW | 3.475 µW |
| indy_20160630_01 | 2.528 µW | 2.866 µW |
| indy_20170131_02 | 2.752 µW | 3.111 µW |
| **Mean** | **2.755 µW** | **3.151 µW** |

D2 uses **12.6 % less power** than Hyper Grey 3 in this estimate, with about 174 000 cells after synthesis. Every
simulated bin met real time.

### Power by part (D2, before layout)

Leakage (power drawn when idle) is about 0.85 µW, about 31 % of the total. Sparsity does not reduce it; only fewer
cells would. Most of the filter networks' power is fixed work in every 4 ms step, so their sparsity saved only about
5 % of their share.

## What we learned

- **The spiking groups carry the saving.** Sparse spiking training halved the neuron updates and gave −11 % of the
  chip's power. Sparse filter networks added −3 %.
- **Validation understated the cost on test.** On validation, D2 lost 0.0007 against Hyper Grey 3's recipe; on test
  (same computer, same seeds) it lost 0.0036. The sparse spiking groups account for most of it (0.0030).
- **Switching off neurons was not worth it.** Removing the 20 least-used neurons saved another 3 % of power but cost
  0.002 on test.
- **A firing-rate penalty (KS²'s method) was a weaker trade.** Training the spiking groups to fire 28–44 % fewer spikes cut
  their membrane updates by 9–15 %, about 3–5 % of the chip, for −0.0025 to −0.0031 on validation. D2 does not use it.
- **Exact circuit changes have little room left.** Hyper Grey's circuit is already tight. The configuration
  flip-flops (about 11 % of the power) are almost all leakage, and a latch leaks only 6 % less in this library.
  Skipping the clock of the membranes' lowest three bits (the weights are multiples of 8) saves under 1 %.
- **Larger groups did not pay.** Three groups of 96 neurons gained +0.0018 on validation but lost half of the power
  saving.
- **The accuracy ceiling is in the data.** Unlimited software models did not beat the chip designs (see
  [PREVIOUS_KNOWLEDGE.md](PREVIOUS_KNOWLEDGE.md), sections 6 and 7).

## Reproduction

Use the challenge Python environment and its masked data directory, from this directory:

```sh
NEAT_PYTHON=/path/to/python3 pipeline/run_pipeline.sh all /path/to/data/sandbox
```

`train` writes the models to `models/`; `generate` writes `rtl/gen/<session>/` and the session's affine read-out into
`submission.json`. The pipeline runs on one CPU thread and needs no network. It took about 52 minutes
on our computer (AMD Ryzen 7 5800HS). The filter-network training needs more than 3.5 GB of memory.

Floating-point training can give different weights on another processor family (the challenge FAQ notes this for AMD
and Intel). Our numbers come from an AMD processor; a retraining on an Intel processor is equivalent to another seed.

## Attribution

D2 is a modification of [Hyper Grey's "Three-bank directional readout"](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/fe948f3)
(Apache-2.0). We changed three training files, as listed above; everything else, including the whole circuit, is
Hyper Grey's work and that of the teams they build on.

- **Hyper Grey:** the design, the circuit, the pipeline, the joint read-out, the refinement on the integer grid,
  the pruning and the shared ROM logic.
- **MASIHA:** the sparse training method ([first entry](https://github.com/aminyld/MASIHA/tree/c5b35c09d9e928a38f1308e232e0fb653360b680),
  `--sparsity`) and the sparse filter networks of their low-power branch
  ([MASIHA_v2](https://github.com/aminyld/MASIHA_v2)); also the event-driven hybrid that Hyper Grey builds on
  ([third entry](https://github.com/aminyld/MASIHA/tree/0829bdd2f2ba544d4d19cb6a7d2c856648a9ce3d)).
- **J.d'Arc:** the filter network and its trainer ([GamAM-MLP](https://github.com/bochencs/neat-gamam-pot3/tree/6d2ed863b21c007bbc6e80ac60e2376f36558513)).
- **Akshobhya** and **smallwave:** the 3 × 80 spiking recipe and its training code
  ([Akshobhya](https://github.com/noahwithoutark22/neat-snnfb-lowpower-akshobhya/tree/64db8d9fa324dc082506ce8ba53dcbb13a9bb921),
  [smallwave](https://github.com/joeldanphilip/neat-submission/tree/346d5d8cbf0ebd22da6f0d815fb40355822236c1)).
- **KS²:** spike-rate-penalised training (the firing-rate penalty we tested, not used in D2) and ROM row decoders
  shared between neurons, an idea also present in Hyper Grey's circuit
  ([KS²'s entry](https://github.com/Krithik4/neat-ks2-decoder/tree/c73c9ae706eca5c37befe565fbc017bfe85a3405)).
- **The NEAT organisers:** the recurrent spiking baseline, the testbench, the flow and the power method.

The licence is Apache-2.0 ([LICENSE](LICENSE)), as for the work it modifies.

## Qualification

Place and route, routed timing and the official power after layout have not been run for D2. The power figures above
are estimates before layout. The organisers retrain the network and score the regenerated circuit.
