# Evaluation: Hyper Grey

| | |
|---|---|
| team | Hyper Grey |
| design | HYPER GREYY |
| source | https://github.com/Pulkit-10-0/hyper-grey-neat, commit `5b3c5b5fe9289be00c61120705a9c29a753ccb7f` |
| evaluated on | 2026-12-25 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7748 |
| average power | 8.51 µW |
| cells | 278 067 |
| area of the die | 10.67 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

Hyper Grey's fourth entry, submitted on 21 December 2026, is the team's third entry with a repair of its hold timing.
The third entry scored 0.7748, but the flow accepted none of its three layouts. This entry adds delay cells in the
second filter bank, and the flow accepted its first layout. It is eligible, with the score of the third entry at
8.51 µW. It sets no record. KS^2's second entry, which also builds on the team's third entry and arrived 3 hours and
37 minutes earlier, holds the record with 0.7756 at 7.48 µW.

| | Hyper Grey, fourth entry | KS^2, second entry, the record | Hyper Grey, third entry |
|---|---|---|---|
| score R² | 0.7748 | 0.7756 | 0.7748 |
| average power | 8.51 µW | 7.48 µW | not measured |
| standard cells | 278 067 | 262 971 | 195 842 after synthesis, no accepted layout |
| area of the die | 10.67 mm² at 20 % utilisation | 10.34 mm² at 20 % utilisation | 10.62 mm² at 20 % utilisation, no layout accepted |
| clock cycles per bin in the power window, mean of the sessions | 52 | 52 | not measured |
| loaded for each session | 4.2 kB: input weights of two banks, bias row, read-outs | 4.2 kB, the same parts | 4.2 kB, the same parts |

### The network

The network, its training and the pipeline are those of the third entry, file for file. Three recurrent networks of
80 spiking neurons and two filter-bank networks see the same events, and one read-out adds them. Our retraining gave
the files that we had made for the third entry, bit for bit, and these are the files that the team ships. The score is
therefore that of the third entry in every session, to the last digit. The team chose its settings by test scores, as
the rules allow.

### The circuit

The circuit is that of the third entry with one change. In the second filter bank, the row of the input matrix that an
event selects and the read-out word of the neuron that is being added now pass through six delay cells per bit before
they reach the registers that take them. That makes 128 chains and 768 cells. In each of the three layouts of the third
entry, the worst hold violation was on one of these two kinds of paths. The registers that hold the weights take their
clock early, and the registers that receive them sat behind clock gates whose clock came up to 1.8 ns later on
typical silicon. A new weight could reach them before they had taken the old one. A chain adds about 2 ns on fast
silicon, where the violations reached 0.52 ns. In the simulated Verilog the chains are plain wires.

### What helped and what it costs

The repair worked. The flow accepted the first layout, at the smallest hold margin, and the worst hold slack over the
nine corners is 0.12 ns. Every path behind the new chains has more than 0.28 ns of hold slack at every corner. Other
paths of the second bank that failed in the third entry, and that the chains do not reach, met hold as well through
the flow's own repair. That repair added 16 200 delay cells, about as many as in the first layout of the third entry.

The design is large. The circuit has 278 067 cells on a die of 10.67 mm². It draws 8.51 µW on average and 9.91 µW in
the first session, the busiest. The limit of 10 µW applies to the mean of the three sessions. The leakage is 1.25 µW,
15 % of the power. The 768 new cells leak about 3 nW. We did not split the dynamic power by part.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and our retraining gave the team's
  files, bit for bit;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog. The
  outputs of the Verilog and of the synthesis view equal those of the third entry on every bin;
- in the synthesised circuit, every path from the stored weights into the registers behind the chains passes through
  a chain;
- the layout kept the 1 388 clock gates, the 3 164 delay cells at the membranes and every cell of the adder
  netlists, 4 of the 23 140 resized. It kept 707 of the 768 new delay cells. In 61 chains the repair of slow signal
  edges made one cell a buffer, so each chain keeps at least five;
- the clock gates are real gate cells, and the power measurement recognises them;
- the power window is not quieter than the rest of the test block. It is slightly busier.

### Where the parts come from

The entry is the team's third entry with the delay chains in `rtl/neat_fb.v`. Each chain is `rtl/neat_hold.v` from
MASIHA's entries, without change. Through MASIHA the entry uses smallwave's filter-bank circuit with the functions of
its integer model in `pipeline/fbs_int.py`, and J.d'Arc's GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is
Copyright 2026 Bo Chen, under the Apache-2.0 licence in [submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The
spiking training in `pipeline/snn_train.py` is smallwave's, through Akshobhya, and the adders of the filter-bank
neurons keep part of Akshobhya's netlist. The spiking circuit comes from our baseline through MASIHA.
`rtl/neat_clkgate.v`, `rtl/neat_hold.v` and `pipeline/snn_m2.py` are MASIHA's without change.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
