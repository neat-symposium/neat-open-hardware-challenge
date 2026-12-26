# Evaluation: D1 crashouts

| | |
|---|---|
| team | D1 crashouts |
| design | Lean hybrid: 2x80 recurrent SNN + one 20-wide filter bank (KS2, low power) |
| source | https://github.com/phoenix1803/neat-d1-decoder, commit `2aadcf2a47f120cf6fc0c1f923cdea2c57f2d575` |
| evaluated on | 2026-12-25 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7694 |
| average power | 4.19 µW |
| cells | 147 833 |
| area of the die | 5.85 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

D1 crashouts' first entry, submitted on 24 December 2026, starts from KS^2's second entry and removes the second of
its two filter banks and one of its three spiking networks. The rest is kept, and the read-out is fitted anew. The
entry scores 0.0072 below the record, doublemlabs' Activity-paced hybrid, and draws 3 % more power, so it sets no
record.

| | D1 crashouts, Lean hybrid | doublemlabs, Activity-paced hybrid, the record |
|---|---|---|
| score R² | 0.7694 | 0.7766 |
| average power | 4.19 µW | 4.06 µW |
| standard cells | 147 833 | 220 187 |
| area of the die | 5.85 mm² at 20 % utilisation | 8.83 mm² at 20 % utilisation |

### The network

Two recurrent networks of 80 spiking neurons and a filter-bank network after J.d'Arc's GamAM-MLP see the same
events. The spiking networks are trained with KS^2's recipe, its first two seeds and its penalty on spikes, then for
400 more steps on the weight grid of the circuit. Trained side by side, they are new networks, not two of KS^2's
three. The filter-bank network uses seed 2 and comes out bit for bit as the first bank of Hyper Grey's third entry.

One read-out adds both parts. A ridge regression fits it on the training and validation blocks, with a penalty that
depends on the number of bins of the session. After the fit, the pipeline removes the weakest recurrent weights and
the neurons that never fired. Of the 160 spiking neurons, 127 remain.

### The circuit

The circuit is KS^2's without the second bank and the third spiking group.

- **Two spiking groups.** The 33 removed neurons have no membrane and no adder. From the weights, the pipeline
  shows that no membrane can pass 3 798, far below the 8 191 of its 14 bits, so the neurons keep only the lower
  limit.
- **One filter bank.** It keeps KS^2's clock gates on the input matrix: each row is written through five gates, one
  for each group of four lanes.
- **Two parts instead of three.** The decoder waits for two parts before it ends a bin, and the read-out takes the
  dot products of one bank at the widths that held the sum of two.
- **Delay cells for hold.** The design puts a delay cell behind every membrane bit and six behind the enable and
  tick registers of both parts, 1 802 in all.

A bin takes 48 clock cycles on average in the power window. The circuit has 1 189 clock gates, and the image of a
session holds 2.4 kB: input weights, bias row and read-outs.

### What helped and what it costs

By the team's count, removing the bank and the network cuts the cells after synthesis by 43 % and costs 0.006 in
score. The timing repair added 7 699 cells against hold. Of these, 3 408 lengthen the loop of each sum of the filter
bank's two layers through its own adder, as the design does by hand for the membranes, and 682 of them sit inside
the adder netlists. All delay cells together draw 0.17 µW. The logic draws 1.56 µW and the gated clock trees
0.95 µW, as means of the sessions. The leakage is 0.66 µW, 16 % of the power.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only. Our retraining gave the same files, bit
  for bit;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog. The
  adder netlists of the filter bank are those of Hyper Grey's third entry, which compute their code for every input;
- the removed neurons and the bound on the membranes follow from the weights, the bound holds for every input that
  follows the interface, and the removed neurons have no bias in any image;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- the layout kept all 27 352 cells that the team placed directly, 347 resized, among them the 1 802 delay cells for
  hold, two of them as buffers;
- the 1 189 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

From KS^2's second entry the entry takes `rtl/neat_clkgate.v`, `rtl/neat_hold.v`, `rtl/neat_neuron.v`,
`rtl/neat_snn.v`, `pipeline/cells/` and twelve files of `pipeline/` without change. The team changed
`rtl/neat_decoder.v`, `rtl/neat_fb.v` and six files of `pipeline/`, which its README lists. KS^2's entry builds on
Hyper Grey's third entry. Through them the entry uses smallwave's filter-bank circuit with the functions of its
integer model in `pipeline/fbs_int.py`, part of Akshobhya's adder netlist and J.d'Arc's GamAM-MLP training in
`pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking training is smallwave's, through Akshobhya, and the
spiking circuit comes from our baseline through MASIHA. The team's own text in the README stands before the heading
"Upstream design description (KS²)". What follows it is KS^2's description of its second entry. The notes in
`submission.json` repeat the text of KS^2's entry; `README.md` describes this entry.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
