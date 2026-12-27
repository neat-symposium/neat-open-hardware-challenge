# Evaluation: SendaiSpikes

| | |
|---|---|
| team | SendaiSpikes |
| design | sparse recurrent SNN 96-240-2, energy-priced spikes, one clock per group |
| source | https://github.com/dengzhe-hou/neat-energy-priced-snn, commit `77282632dd740f73eec12f42fcfaae0c9aafce23` |
| evaluated on | 2026-12-27 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7360 |
| average power | 2.70 µW |
| cells | 121 211 |
| area of the die | 4.17 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

SendaiSpikes' first entry, submitted on 26 December 2026, takes MASIHA's first entry and trains it with a price on
every spike. It scores 0.7360 at 2.70 µW. The record of doublemlabs' first entry is 0.7766 at 4.06 µW. This entry
draws 34 % less power, but a power record also needs the record's score, and this entry scores 0.0407 lower. So it
sets no record.

| | SendaiSpikes, first entry | doublemlabs, first entry, the record | MASIHA, first entry |
|---|---|---|---|
| score R² | 0.7360 | 0.7766 | 0.7383 |
| average power | 2.70 µW | 4.06 µW | 3.61 µW |
| standard cells | 121 211 | 220 187 | 162 388 |
| area of the die | 4.17 mm² at 20 % utilisation | 8.83 mm² at 20 % utilisation | 5.81 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 32 | 52 | 36 |
| loaded for each session | 1.7 kB, the bias row and the read-out | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs | 2.9 kB, the bias row and the read-out |

### The network

Three recurrent networks of 80 spiking neurons each feed back only into themselves, with hardwired weights that
serve the three sessions. The weights are multiples of 8, and 70 % of them are zero. The others take six sizes from 80
to 120, and 57 % of them have the largest size. Only 12 672 weights are not zero, against 13 824 in MASIHA's entry.

New is the price in the training. Each hidden spike adds to the loss the energy that the team expects it to cost:
0.115 nJ for its clock cycle and 0.0033 nJ for each neuron that it updates. The zeros are also chosen anew, by size
and by the activity of their row. Each session loads its own bias row and a read-out that is fitted to the exact
integer model of the circuit.

By the team's account, it fitted the two energies to published power measurements, made on the test windows.
It chose the weight of the price by a rule written down before training, among four weights and a control with
MASIHA's ranking of the zeros. It scored them on the validation block and estimated their power from the input events
of the test windows, without labels. The control scored better, so the new ranking brought no gain. The rules allow
all this for every team. Our retraining gave the same files, bit for bit, in 12 minutes.

### The circuit

- **MASIHA's circuit.** Each neuron has a small table of its weights, built from logic cells, and its own clock gate.
  A session loads 780 words into 13 440 flip-flops.
- **One clock for each network.** In MASIHA's circuit the core clock reaches all neuron gates in every working cycle.
  Here each network has its own gate on the root clock. It opens only in the cycles that may change one of its
  membranes: its own weight rows, the bias row, the leak and the reset. Every condition that opens a neuron's gate
  also opens the gate of its network, so the circuit computes exactly as before.

### What helped and what it costs

Against MASIHA's first entry, the circuit draws 25 % less power with 25 % fewer cells and scores 0.0023 lower, within
the spread between seeds of one recipe. With 240 neurons instead of 288 and read-out weights of 8 bits instead of 12,
it leaks 0.45 µW instead of 0.65 µW, 17 % of its power.

The team did not test each change alone, and neither did we. In its validation runs the price cut the hidden spikes by
26 % and the estimated power by 5 %. The timing repair added 1 535 delay cells for hold, 1.3 % of all cells, which
draw about 0.02 µW.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. The read-out of every session
  uses all three networks, each with 28 to 44 % of its weight, and with an image of zeros the circuit gives no useful
  output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog, and both
  descriptions of every weight table give the same weight for every row;
- the power window is not quieter than the rest of the test block. It is slightly busier, with 32 cycles per bin
  against 30;
- the layout kept all 62 017 cells that the Verilog places directly, 87 of them resized;
- the clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them, the three new ones on the root clock included.

### Where the parts come from

From MASIHA's first entry the entry takes the circuit and the pipeline. The team marks the five files that it changed:
`rtl/neat_decoder.v`, `pipeline/run_pipeline.sh`, `pipeline/snn_train.py`, `pipeline/snn_m2.py` and
`pipeline/export.py`. Of the others, `rtl/neat_neuron.v`, `rtl/neat_clkgate.v`, `pipeline/update_submission.py` and
`pipeline/cells/` come from our baseline through MASIHA's entry. From smallwave's SNN-3x80 the entry takes the three
networks of 80, their seeds, the weight grid of 8 and the search over the ranges of the read-out, written anew. The
idea of a penalty on spikes comes from KS^2's first entry, without its code. None of these sources has a copyright
line in its licence.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
