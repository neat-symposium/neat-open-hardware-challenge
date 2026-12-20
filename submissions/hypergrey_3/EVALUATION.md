# Evaluation: Hyper Grey

| | |
|---|---|
| team | Hyper Grey |
| design | Three-bank directional readout |
| source | https://github.com/Pulkit-10-0/hyper-grey-neat, commit `fe948f3140da8b928bf40ca221fbdccd735f38a3` |
| evaluated on | 2026-12-19 with challenge repository `v1.0-43-ge0f5258` |
| score (mean test R²) | 0.7748 |
| average power | - |
| cells | - |
| area of the die | - |
| eligible | no: indy_20160622_01: no power measurement; indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20160630_01: no power measurement; indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20170131_02: no power measurement; indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared; no accepted layout (neither the declared utilisation nor the 20 % fallback closed) |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

Hyper Grey's third entry, submitted on 14 December 2026, builds on the team's second entry. Two filter-bank networks
and three spiking networks see the same events, and one read-out adds them. The Verilog scores 0.7748, above the bar
for an accuracy record. But the flow accepted no layout: at the declared 20 % utilisation, all three attempts failed
the hold check. The entry is therefore not eligible, and we could not measure its power.

| | Hyper Grey, third entry | MASIHA, third entry, the record |
|---|---|---|
| score R² | 0.7748 | 0.7625 |
| average power | not measured | 5.20 µW |
| standard cells | 195 842 after synthesis, 276 399 in the first rejected layout | 243 892 |
| area of the die | 10.62 mm² at 20 % utilisation, no layout accepted | 7.88 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 50 | 51 |
| clock gates | 1 388 | 666 |
| loaded for each session | 4.2 kB: input weights of two banks, bias row, read-outs | 2.6 kB: input weights, bias row, read-outs |

### The network

Three recurrent networks of 80 spiking neurons are trained with the recipe and the seeds of smallwave's SNN-FB, and
on our computer they come out with smallwave's weights. The team then trains them for 400 more steps on the weight
grid of the circuit, multiples of 8. Two filter-bank networks after J.d'Arc's GamAM-MLP see the events too. The
first, with seed 2, comes out bit for bit as MASIHA's. The second, with seed 17, is new. Both now round their first
layer to even values.

One read-out adds all parts. A ridge regression fits it on the training and validation blocks, with a penalty for
each neuron over all its time traces. The penalty depends on the number of bins that a session offers for the
fit, so each session gets its own recipe. In the longest session the fit gives horizontal movements more weight for
the x axis and vertical ones for the y axis. After the fit, the pipeline removes the recurrent weights of magnitude 8
or less and the neurons that never fired on the training and validation blocks. In our run 226 of the 240 spiking
neurons remain.

### The circuit

- **Time-shared filters.** Each filter bank updates its 20 filter channels with 5 sets of adders in 4 clock cycles.
  Each channel keeps its state behind its own clock gate.
- **Adders from library cells.** The sums of the filter-bank neurons and the membranes are chains of full adders
  placed in the Verilog.
- **More clock gates.** The upper ten bits of each hidden sum are clocked only when they change. The rows of the
  input matrix and the words of the read-out sit behind clock gates of their own.
- **A smaller spiking part.** The removed neurons are left out, and the weight tables share logic between columns.
  The pipeline shows from the weights that no membrane can pass 3 862, so the neurons keep only the lower limit of
  their 14 bits.

### What helped and what it costs

By the team's numbers, its fixed-point model scored 0.7773 on its own files, and a compact control version 0.7767.
Our retraining gave other files, because the team trained on another computer. Ours score 0.7748, which is 0.0123
above the record and higher than the record in each session.

The layout failed on hold in the second filter bank. There, at the typical corner, registers behind a second clock
gate got their clock up to 1.9 ns later than the registers that feed them. The worst of these paths start at the
input matrix and the read-out words. The same circuit met hold in the first bank. Routing made the clocks of the
second bank later than the flow had estimated, and its hold repair could not close the paths. `flow/LESSONS.md`
describes such paths, which cross gated clock trees, and `rtl/neat_hold.v` in the entry protects a few of them
with delay cells in the design.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and the pipeline makes every trained
  number from the data in one run;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view gave the outputs of the Verilog on every bin, and each adder
  netlist computes its code for every possible input;
- the new clock gates change no result, and the bound on the membranes holds for every input that follows the
  interface;
- every register takes its clock from `clk` through buffers and real gate cells, also in the rejected layouts;
- no part of our flow failed. Each attempt ran to its timing analysis, and the three differ only in the margin of
  the last hold repair.

### Where the parts come from

The entry is the team's second entry with a new read-out fit, the pruning and a rebuilt circuit. Through MASIHA it
uses smallwave's filter-bank circuit with the functions of its integer model in `pipeline/fbs_int.py`, and J.d'Arc's
GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking training in `pipeline/snn_train.py` is smallwave's,
through Akshobhya, and the adders of the filter-bank neurons keep part of Akshobhya's netlist. The spiking circuit
comes from our baseline through MASIHA. `rtl/neat_clkgate.v`, `rtl/neat_hold.v` and `pipeline/snn_m2.py` are
MASIHA's without change.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
