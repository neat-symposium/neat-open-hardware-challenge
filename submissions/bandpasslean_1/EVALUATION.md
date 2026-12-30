# Evaluation: BANDPASS\_LEAN

| | |
|---|---|
| team | BANDPASS\_LEAN |
| design | Lean Bandpass + 2x80-Neuron LIF (20/80/40, DB 2-2-1-1) |
| source | https://github.com/kgokul-23/bandpass-lean, commit `30ed855d4d3f3331d5b504589632ed1435fffdf9` |
| evaluated on | 2026-12-28 with challenge repository `v1.0-93-gc2712bd` |
| score (mean test R²) | 0.7628 |
| average power | 4.62 µW |
| cells | 220 843 |
| area of the die | 7.13 mm² at 20 % utilisation |
| eligible | yes |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

BANDPASS\_LEAN's first entry, submitted on 27 December 2026, builds on MASIHA's third entry, a hybrid of a filter-bank
network and two spiking networks. It adds a slow filter that removes the drift of the input signals and makes both
networks smaller. It scores 0.7628 at 4.62 µW. The record, the first entry of Nahata, UC San Diego, is 0.7933 at
9.64 µW. This entry draws 52 % less power, but a power record also needs the record's score, and this entry scores
0.0304 lower. So it sets no record.

| | BANDPASS\_LEAN, first entry | Nahata, UC San Diego, first entry, the record | MASIHA, third entry |
|---|---|---|---|
| score R² | 0.7628 | 0.7933 | 0.7625 |
| average power | 4.62 µW | 9.64 µW | 5.20 µW |
| standard cells | 220 843 | 256 872 | 243 892 |
| area of the die | 7.13 mm² at 20 % utilisation | 9.39 mm² at 20 % utilisation | 7.88 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 57 | 150 | 53 |
| loaded for each session | 2.2 kB: input weights, bias row, read-outs | 3.2 kB: input weights and threshold of one bank, two thresholds, bias row, read-outs | 2.6 kB: input weights, bias row, read-outs |

### The network

In the filter-bank part, a 96 × 20 input matrix with weights of 4 bits, loaded for each session, feeds leaky filters
at four time scales. New is a slow filter on each of the 20 sums, with a time constant of about 8 s. Its output is
subtracted from the other four before they are rounded to 8 bits. Two hardwired layers follow, 80 → 80 → 40 instead of
80 → 96 → 48, with the weights 0, ±1, ±2 and ±4. The spiking part has two recurrent networks of 80 neurons instead of
96, and three quarters of their weights are zero. One read-out adds both parts, with weights of 10 bits instead of 12
for the spiking part.

The team's own training follows J.d'Arc's GamAM-MLP for the filter-bank network, with a penalty on the activity of the
first layer, and our baseline for the spiking networks. It trains four spiking networks and keeps two. By the team's
account, this pair was chosen on the training and validation blocks. Our retraining gave other weights than the team's.
A second run here gave the same weights as our first, so the difference most likely comes from the two computers. Our
files are the ones evaluated and score 0.0001 below the team's own.

### The circuit

- **MASIHA's hybrid circuit.** The filter-bank part passes on only the signals that changed, with a dead-band on the
  two fastest filters.
- **The slow filter.** Each sum gets a register of 27 bits with an adder and four subtractors.
- **559 clock gates,** among them one for each spiking neuron and one for each configuration word of the spiking
  part.
- **Netlists for the adders,** from earlier entries. The 40 neurons with the new leak shift 3 use the synthesised code.
- **A clock of 5 MHz.** Every result comes within 21 µs.

### What helped and what it costs

Against MASIHA's third entry the circuit draws 11 % less power with 9 % fewer cells and scores 0.0003 more. It leaks
0.80 µW instead of 0.90 µW, and it works 57 clock cycles per bin instead of 53. The team reports no test of each
change alone, and we made none.

The logic draws 1.85 µW, 40 % of the power, and the clock trees behind the gates 0.88 µW. The timing repair added 20 244
delay cells for hold, 9 % of all cells. Together with the 2 264 delay cells in the team's Verilog, they draw 0.29 µW.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only. The pipeline reads the test block only
  to report a score, when the block holds data;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. Every session uses both
  parts, and with an image of zeros the circuit gives no useful output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- nothing counts bins or time. The slow filter settles during the power window, and the window is slightly busier
  than the whole test block, with 57 cycles per bin against 54;
- nothing overflows on the recorded data. The filter stages could wrap only if an input sum stayed above 127 for eight
  bins or more, and the largest in the recordings is 79;
- the layout kept all 46 206 cells that the Verilog places directly, 54 of them with a stronger drive and one delay
  cell as a buffer. The clock gates are real gate cells, their enables are timed at all nine corners, and the power
  measurement recognises them.

### Where the parts come from

From MASIHA's third entry the entry takes `rtl/neat_decoder.v`, `rtl/neat_snn.v`, `rtl/neat_hold.v`,
`rtl/neat_neuron.v`, `rtl/neat_clkgate.v`, `pipeline/gen_rtl.py`, `pipeline/snn_m2.py` and
`pipeline/update_submission.py` without change, and `rtl/neat_fb.v`, `pipeline/fbs_int.py`, `pipeline/hybrid_gen.py`
and `pipeline/hybrid_export.py` with changes. Through that entry, the filter-bank circuit and its integer model come
from smallwave's SNN-FB and the adder netlist of its neurons from Akshobhya's "SNN-FB, lower power". The spiking part
comes from our baseline through MASIHA's first entry. The new `pipeline/train.py` follows our baseline's spiking
training as MASIHA changed it, and its filter-bank half copies `make_toeplitz` and the rounding of the weights from
J.d'Arc's GamAM-MLP training. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). None of the other sources has a copyright line in its licence. The
entry shares no file with Bandpass-16's entry, whose name is similar.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
