# Evaluation: Hyper Grey

| | |
|---|---|
| team | Hyper Grey |
| members | Pulkit Kapur, Prakhar Chandra |
| design | Sparse recurrent decoder with event-history correction |
| source | https://github.com/Pulkit-10-0/hyper-grey-neat, commit `9752893a616a52fc8e54db9407c42106edbc3e5f` |
| evaluated on | 2026-12-30 with challenge repository `v1.0-94-g25ce72f` |
| score (mean test R²) | 0.7960 |
| average power | - |
| cells | - |
| area of the die | - |
| eligible | no: indy_20160622_01: no power measurement; indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20160630_01: no power measurement; indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20170131_02: no power measurement; indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared; no accepted layout (neither the declared utilisation nor the 20 % fallback closed) |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

Hyper Grey's fifth entry, submitted on 27 December 2026, builds on the entry of Nahata, UC San Diego. Two spiking
networks, a filter bank and three small recurrent networks see the same events. A forest of decision trees, an
observer and an event-history branch then correct their joint output. The Verilog scores 0.7960. But the flow
accepted no layout. At the declared 20 % utilisation the layout met timing at all nine corners but held 341 257
standard cells, above the limit of 300 000. The entry is therefore not eligible, and we could not measure its power.
The record set before it is the entry of Nahata, UC San Diego, with 0.7933 at 9.64 µW.

| | Hyper Grey, fifth entry | Nahata, UC San Diego, first entry, the record | Hyper Grey, fourth entry |
|---|---|---|---|
| score R² | 0.7960 | 0.7933 | 0.7748 |
| average power | not measured | 9.64 µW | 8.51 µW |
| standard cells | 238 423 after synthesis, 341 257 in the rejected layout | 256 872 | 278 067 |
| area of the die | 11.85 mm² at 20 % utilisation, layout not accepted | 9.39 mm² at 20 % utilisation | 10.67 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 238 | 142 | 50 |
| clock gates | 4 082 | 2 861 | 1 388 |
| loaded for each session | 3.6 kB: input weights of one bank, bias row, thresholds, read-outs, corrections | 3.2 kB: input weights and threshold of one bank, two thresholds, bias row, read-outs | 4.2 kB: input weights of two banks, bias row, read-outs |

### The network

The spiking networks, the filter bank and two recurrent networks are those of the source entry, with its recipe and
seeds. The team adds a third recurrent network of 112 units. Its training also predicts the mean velocity of the
next 4 and the next 12 bins, as a target of the training only. One read-out adds the parts.

The forest has 3 groups of 32 small trees, and the speed and the change of the output choose the group. Its trees
read event histories of 53 electrodes, inner states of the decoder and recent changes of the output. The observer
works on 4 inner sums of the decoder. The event-history branch compares the events of 12 electrodes in two adjacent
windows of 3 or 12 bins. Larger models, used only in the training, give their targets. Every part uses the current
and earlier bins only.

Our retraining gave other files than the team's, which were made on a Mac. The team reports 0.7917 for its own files,
from its fixed-point model. In our files the observer's 4 terms all have the weight 0, so it adds only a constant for
each group of trees.

### The circuit

- **Bits common to the sessions in the logic.** Where the three images hold the same bit of a read-out or of an input
  weight, the circuit has a constant instead of a flip-flop: 7 005 of 19 664 such bits.
- **Serial work.** Each recurrent network handles one value per clock cycle, and the forest then walks its trees one
  step per cycle. So a bin takes almost 5 times as many cycles as in the team's fourth entry.
- **Upper bits on their own clock.** The forest's history registers and the input sums of the recurrent networks
  clock their upper bits only when these can change.

### What helped and what it costs

By the pipeline's own measures on the validation block, the forest raises the R² by 0.0002 to 0.0003, the observer by
about 0.00005 and the event-history branch by about 0.00001. The pipeline does not measure the gain of the third
recurrent network.

The cost is size. The flow added 102 834 cells to the synthesised circuit: about 59 000 buffers for slow edges, fanout
and long wires, 18 100 cells in the clock trees and 23 400 delay cells for hold. That is a growth of 43 %, close to the
38 to 42 % of comparable entries. The team had not run the layout, by its own account. At that growth the circuit
would have needed about 29 000 fewer cells after synthesis.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the pipeline trains and chooses on the training and validation blocks only and makes every trained number from the
  data, here in 81 minutes;
- the trained numbers are in `rtl/gen/` and the images only, and one circuit serves the three sessions. With an image
  of zeros the common constants still give an R² of up to 0.111, but the image chooses no fixed part;
- no code runs only in simulation: the synthesis view gave the outputs of the Verilog on every bin;
- nothing counts bins or time, apart from the first 24 bins after reset, while the history of the output fills;
- every register takes its clock from `clk` through buffers and real gate cells, and the rejected layout kept all
  clock gates and 1 931 of the design's 1 936 delay cells;
- no part of our flow failed: the cell limit was the only reason for rejecting the layout.

### Where the parts come from

The core is the entry of Nahata, UC San Diego: its pipeline scripts file for file in `pipeline/core/upstream/`, with
its licence, and its circuit, with changes, in `rtl/neat_decoder.v`, `neat_mem.v`, `neat_fb.v`, `neat_snn.v` and
`neat_neuron.v`. `rtl/neat_e5.v` is a copy of `neat_mem.v`. That entry builds on doublemlabs' first entry, and 11
files of `pipeline/core/upstream/pipeline/` are identical to its files. Through them the entry uses smallwave's
filter-bank circuit with its integer model in `fbs_int.py`, and J.d'Arc's GamAM-MLP training in `fb_train.py`.
GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking circuit comes from our baseline through MASIHA, and its
clock gates per group of neurons follow SendaiSpikes' first entry. `rtl/neat_clkgate.v`, `rtl/neat_hold.v` and
`pipeline/core/upstream/pipeline/snn_m2.py` are MASIHA's without change.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
