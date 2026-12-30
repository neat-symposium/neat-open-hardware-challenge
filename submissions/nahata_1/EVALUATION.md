# Evaluation: Nahata, UC San Diego

| | |
|---|---|
| team | Nahata, UC San Diego |
| members | Valmik Nahata |
| design | Sparse SNN + event-paced filter bank + two gate-free recurrent networks |
| source | https://github.com/nahatav/neat-memory-decoder, commit `02d9395bb24a683d9e471bf83247420a2b8280c9` |
| evaluated on | 2026-12-28 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7933 |
| average power | 9.64 µW |
| cells | 256 872 |
| area of the die | 9.39 mm² at 20 % utilisation |
| eligible | yes |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## How this design set the record

With its first entry, submitted on 26 December 2026, the team Nahata, UC San Diego set an accuracy record. It starts
from doublemlabs' first entry, the record, and puts two small recurrent networks of its own in place of one of its two
filter banks. It scores 0.0166 above the record, where an accuracy record needs 0.01, and it is higher in each
session. The price is power, close to the limit.

| | Nahata, UC San Diego, first entry | doublemlabs, first entry, the record |
|---|---|---|
| score R² | 0.7933 | 0.7766 |
| average power | 9.64 µW | 4.06 µW |
| standard cells | 256 872 | 220 187 |
| area of the die | 9.39 mm² at 20 % utilisation | 8.83 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 150 | 52 |
| clock gates | 2 861 | 1 932 |
| loaded for each session | 3.2 kB: input weights and threshold of one bank, two thresholds, bias row, read-outs | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs |

### The network

The two spiking networks and the filter bank are doublemlabs', trained by the same code with the same seeds. Our
retraining gave their weights bit for bit. The two memory networks are new. Each takes a step when its count of events
reaches a threshold loaded for the session, about every 6 or 8 bins. In a step, the events enter 32 weighted sums, each
with four leaky filters. A layer of 112 rectified units, 96 in the smaller network, reads the filters. A second layer
reads the first and its own last output, and its units leak at fixed rates. There are no gates and no products of two
signals. The weights of the layers are 0 or ±1, ±2 or ±4 times a power of two, three quarters of them 0, fixed in the
circuit.

A ridge regression fits one read-out for the four parts to the circuit's own integers on the training and validation
blocks. The team chose its pair of memory networks by test score, as the rules allow. Our retraining gave other memory
networks, as other seeds would, and the entry still scores 0.7933, against the team's 0.7932.

### The circuit

- **One value per clock cycle.** A memory network works through its values one at a time, so rounding, clamp and
  comparison exist once. A step takes 467 or 419 cycles.
- **Only changes of two steps are sent** from the filters and the first layer.
- **Clock gates on the accumulators.** An accumulator is clocked only when the row being added has a weight for it.
- **Read-outs in flip-flops,** 6 240 bits for the memory networks. Of the codes of the other parts, loaded with 8 and
  12 bits, the circuit keeps the upper 5 and 6 bits.

### What helped and what it costs

By the team's numbers on the test block, before the read-out was rounded, the parts from doublemlabs score 0.773, the
memory networks 0.777 and all four parts 0.794. Against the record, our score is 0.0028 higher in the first session,
0.0273 in the second and 0.0197 in the third.

The cost is power. The circuit works almost three times as many clock cycles per bin as the record, mostly in the steps
of the memory networks. It draws 2.4 times the record's power, and 10.81 µW in the first session. The limit applies to
the mean of the sessions. On that mean, logic draws 2.8 µW, buffers and inverters 2.7 µW, the clock trees behind the
gates 1.9 µW and the flip-flops 1.1 µW. The leakage is 1.15 µW. The timing repair added 18 719 delay cells for hold, 7 %
of all cells.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view gave the outputs of the Verilog on every bin of the test blocks,
  and the routed circuit on every bin of the power windows;
- the registers of the memory networks, sized on the training and validation blocks, never overflow on the test
  blocks: our own replay reached at most 84 % of a range;
- nothing counts bins or time, and the power window is slightly busier than the rest of the test block;
- the layout kept every clock gate and every cell of the weight tables and adders that the design places itself, 30
  of 26 026 resized, and the team's 1 924 delay cells for hold, 3 of them changed into buffers;
- the 2 861 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them. The layout was accepted at the third attempt, after a fault of the tool and a hold failure of
  0.014 ns at the fast corner.

### Where the parts come from

From doublemlabs' first entry the entry takes `rtl/neat_clkgate.v`, `rtl/neat_hold.v`, `rtl/neat_neuron.v` and the
pipeline of the spiking networks and the filter bank without change. The team changed `rtl/neat_decoder.v`,
`rtl/neat_fb.v`, `rtl/neat_snn.v` and `pipeline/run_pipeline.sh`, and added `rtl/neat_mem.v` and five pipeline files.
Through doublemlabs it builds on KS^2, Hyper Grey, MASIHA, IrajPatel, Akshobhya, smallwave and J.d'Arc, whose
GamAM-MLP training is in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking part goes back to our baseline.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
