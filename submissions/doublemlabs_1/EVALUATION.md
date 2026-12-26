# Evaluation: doublemlabs

| | |
|---|---|
| team | doublemlabs |
| members | Marlon Moenius |
| design | Activity-paced hybrid: 2x80 sparse SNN + two event-counting filter banks |
| source | https://github.com/doubleMcyber/neat-doublemlabs, commit `ee552fb5721d1dd01e35e52d3641534a577b9200` |
| evaluated on | 2026-12-25 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7766 |
| average power | 4.06 µW |
| cells | 220 187 |
| area of the die | 8.83 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## How this design set the record

With its first entry, submitted on 23 December 2026, doublemlabs set a power record. Like the hybrids before it, it
joins filter-bank and spiking networks, but a filter bank works only in the bins in which enough input events have
arrived. The entry scores 0.0010 above the record of KS^2's second entry and draws 46 % less power, where a power record
needs 10 % less.

| | doublemlabs, first entry | KS^2, second entry, the record before it | MASIHA, third entry |
|---|---|---|---|
| score R² | 0.7766 | 0.7756 | 0.7625 |
| average power | 4.06 µW | 7.48 µW | 5.20 µW |
| standard cells | 220 187, and 158 470 after synthesis | 262 971 | 243 892 |
| area of the die | 8.83 mm² at 20 % utilisation | 10.34 mm² at 20 % utilisation | 7.88 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 52 | 52 | 53 |
| clock gates | 1 932 | 2 118 | 666 |
| loaded for each session | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs | 4.2 kB: input weights of two banks, bias row, read-outs | 2.6 kB: input weights, bias row, read-outs |

### The network

Two recurrent networks of 80 spiking neurons and two filter-bank networks after J.d'Arc's GamAM-MLP see the same
events, and one read-out adds them. The spiking weights are hardwired. The training sets the smallest 75 % of them to
zero, and 26 of the 160 neurons end without weights and are not built. A filter bank has an input matrix of 4-bit
weights for each session, leaky filters at five time scales and two hardwired layers, 80 → 96 → 48, with the weights
0, ±1, ±2 and ±4, 70 % of them zero.

The team trained twelve filter banks and twelve spiking networks and chose two of each, and the ridge penalty of the
read-out, by their test scores, as the rules allow for every team. Our retraining gave the same files, bit for bit.

### The circuit

- **Filter banks that wait for events.** A bank counts the input events. At the end of a bin it does a full step only
  when the count has reached a threshold, which it then subtracts. Otherwise it only adds the input weights to its
  sums. The threshold is loaded for each session: 30, 22 and 16 events, four times the mean number of events per bin
  in the training and validation blocks. On the test blocks a bank steps in 22 to 26 % of the bins. The second bank
  starts with a count of 11, so the two seldom step together.
- **A tick input.** A 97th input with trained weights fires once per bin, so that a bank knows how long ago it last
  stepped. The training uses the stepping rule of the circuit.
- **Slow filters take turns.** The three slowest filters of a sum move in every second step, with their leak adjusted
  to keep the time constants.

### What helped and what it costs

Against MASIHA's third entry, the circuit works about as many clock cycles per bin, but draws 29 % less dynamic power.
The team explains this by the work that is no longer repeated in every bin: the filters and layers of a bank run in a
quarter of the bins, and the sparse spiking networks make few membrane updates. We did not split the power by part. The
logic draws 1.24 µW and the clock trees behind the clock gates 1.06 µW.

The leakage is 1.00 µW, a quarter of the power. The timing repair added 14 848 delay cells for hold, 7 % of all cells.
Together with the team's own, they draw 0.19 µW.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training uses the training and validation blocks only, and the pipeline makes every trained number from the
  data in one run. We computed the thresholds from the data ourselves;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- nothing counts bins or time. A bank steps on the events that it counted, and the bit that picks the slow filters
  changes with every step;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- from the weights, no membrane can pass 3 070, so the neurons keep only their lower limit for every input that
  follows the interface;
- the layout kept the clock gates, delay cells, adders and weight tables that the design places itself, apart from 23
  cells that it resized and 2 delay cells that it turned into buffers;
- the 1 932 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

The entry reworks KS^2's two-bank hybrid, from their repository at commit 9081812. It keeps `rtl/neat_snn.v`,
`rtl/neat_neuron.v`, `rtl/neat_hold.v`, `rtl/neat_clkgate.v`, `pipeline/cells/` and eight files of `pipeline/` without
change. The team rebuilt `rtl/neat_fb.v`, changed nine files of `pipeline/` and a comment in `rtl/neat_decoder.v`, and
added `pipeline/select_members.py`. The sparse spiking training is the code of IrajPatel's first entry, after MASIHA's
first entry. Through KS^2 and Hyper Grey, the entry uses MASIHA's hybrid with input weights for each session,
smallwave's filter-bank circuit with the functions of its integer model in `pipeline/fbs_int.py`, Akshobhya's recipe for
the spiking networks and J.d'Arc's GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen,
under the Apache-2.0 licence in [submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking circuit comes from our
baseline through MASIHA.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
