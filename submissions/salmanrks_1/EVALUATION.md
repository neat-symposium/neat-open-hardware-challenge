# Evaluation: salman\_rks

| | |
|---|---|
| team | salman\_rks |
| design | Filter bank and one engine for a small ReLU network with a gated recurrent part |
| source | https://github.com/MMSalman26/salman-rks-neat-decoder, commit `c7ab512bdc6a0479e77de87db56110fad81a5f48` |
| evaluated on | 2027-01-01 with challenge repository `v1.0-115-gb6292f3` |
| score (mean test R²) | 0.8058 |
| average power | 7.37 µW |
| cells | 102 388 |
| area of the die | 3.24 mm² at 30 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## How this design set the record

With its first entry, submitted on 28 December 2026, the team salman\_rks set an accuracy record with a filter bank, two
small networks and one engine that computes them. It scores 0.0126 above the record of Nahata, UC San Diego, where an
accuracy record needs 0.01. It also draws 24 % less power, with 60 % fewer cells. The record is provisional while a
submission that arrived before it is still in evaluation. The table adds doublemlabs' first entry, which also waits for
input events.

| | salman\_rks, first entry | Nahata, UC San Diego, first entry, the record | doublemlabs, first entry |
|---|---|---|---|
| score R² | 0.8058 | 0.7933 | 0.7766 |
| average power | 7.37 µW | 9.64 µW | 4.06 µW |
| standard cells | 102 388, and 125 327 after synthesis | 256 872 | 220 187 |
| area of the die | 3.24 mm² at 30 % utilisation | 9.39 mm² at 20 % utilisation | 8.83 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 203 | 150 | 52 |
| clock gates | 351, and 256 AND gates on the clocks of the banks | 2 861 | 1 932 |
| loaded for each session | 2.6 kB: loaded part of the input weights, read-outs, means of the filters, pace | 3.2 kB: input weights and threshold of one bank, two thresholds, bias row, read-outs | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs |

### The network

The read-in weights have a fixed 4-bit part, the same for the three sessions, and a loaded part of two bits. The 96
columns form 16 blocks with one filter each: a leak, two leaks in series or a leak with a rotation, with memories of
16 ms to 1 s. The 120 filter outputs, less a loaded mean, are clipped to 5 bits and feed two networks. The main part has
layers of 160 and 64 ReLU units. The recurrent part has an input layer of 96 units and 96 gated units, and its sums are
divided by the total of the input layer. The hidden weights are 0, ±1, ±2 or ±4, fixed in the circuit. A loaded read-out
adds the main part with the weight 0.6 and the recurrent part with 0.4.

The main part runs once 20, 10 or 6 input events have arrived since its last run, by session, and the recurrent part
steps with the first run after 28, 20 or 16 events. In the first session the output passes through one more leak. These
settings are loaded with the image.

The team chose the seeds, the kept network, the pace and the weights 0.6 and 0.4 by test score, among several dozen
networks, as the rules allow. Our retraining gave their files bit for bit, in 21 minutes.

### The circuit

- **One engine for all layers.** A unit takes all its inputs in one cycle through a tree of adders, with its weights
  from a table of gates, and no sum is kept. A run with a step of the recurrent part takes 658 cycles.
- **Signs and sizes.** Positive and negative products go through separate trees, so a small negative number switches
  few bits. The weight lines are on for half a cycle only.
- **Work only when needed.** The filters step in every bin, with one adder per column. The engine runs only after
  enough events, on a clock of its own.
- **Loaded bits only where the sessions differ.** The read-in weights have their fixed part. Of the 1 600 bits of
  the read-outs, 710 are equal in the three sessions and are wired, and so are 1 563 of the 2 112 bits of the means.

### What helped and what it costs

By the team's account, networks of one kind stop near 0.80, however many are averaged, and the recurrent part brought
the score to 0.806. Against the record, our score is higher by 0.0160, 0.0115 and 0.0102 in the three sessions.

The circuit works more clock cycles per bin than the record, 203 against 150, but spends 29.5 nJ per bin against
38.6 nJ. Of the 7.37 µW, the logic with its buffers draws 5.72 µW, the clock trees behind the gates 1.05 µW and the
flip-flops 0.61 µW. The leakage, part of these numbers, is 0.49 µW against 1.15 µW in the record. The clock runs about
1 % of the time. The timing repair added 4 724 delay cells for hold, 4.6 % of all cells.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  R² is at most 0.034;
- no code runs only in simulation: the synthesis view gave the outputs of the Verilog on every bin of the test blocks,
  and the routed circuit on every bin of the power windows;
- nothing counts bins or time, and the power window is slightly busier than the whole test block;
- a bin has at most one run of the engine, and the busiest bin needs 848 clock cycles, about 4 % of its time;
- the layout kept the 24 027 cells that the design places itself, 70 of them in a stronger size. It has fewer cells
  than the synthesis because the flow removed the constant cells on unused inputs of the weight tables;
- the 351 clock gates are real gate cells, and the layout kept all of them. 256 words of the filter bank take their
  clock through an AND gate behind one of these gates, which the rules allow, and their timing is met;
- the layout was accepted at the second attempt, after a hold failure of 0.077 ns at the fast corner. All failing
  paths ran between two registers of the engine that sit behind two different clock gates.

### Where the parts come from

The team wrote the circuit and the training themselves, apart from two small parts of ours, and we found no code from
the entries of other teams. The frame of `pipeline/run_pipeline.sh`, with the settings that make the training
repeatable, follows our starter design. The clock gate `esd_cg` in `rtl/fbn.v` follows `rtl/neat_clkgate.v` of our
baselines. The licence file is the starter design's Apache-2.0 text. The idea of computing only after enough input
events comes from doublemlabs' first entry. Filter banks and hidden weights of 0, ±1, ±2 and ±4 appear in the entries
of J.d'Arc, smallwave and MASIHA.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
