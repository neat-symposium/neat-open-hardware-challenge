# Evaluation: Mingyu Jeong

| | |
|---|---|
| team | Mingyu Jeong |
| design | Phase-split 15-root clocks + 14-bit ternary FB + 2x80 sparse SNN hybrid |
| source | https://github.com/rathmango/neat-decoder-v2, commit `4a840d021171d09212c4e23009f6770f68e46efe` |
| evaluated on | 2026-12-29 with challenge repository `v1.0-95-g8dc81f1` |
| score (mean test R²) | 0.7766 |
| average power | 3.38 µW |
| cells | 215 279 |
| area of the die | 8.07 mm² at 22 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

The second entry of Mingyu Jeong, submitted on 27 December 2026, keeps the trained network of doublemlabs' first
entry and rebuilds its circuit. It decodes exactly as that entry does, with the same score of 0.7766, at 3.38 µW
instead of 4.06 µW, 17 % less. The record before it, in the order of arrival, is the accuracy record of Nahata,
UC San Diego, 0.7933 at 9.64 µW. This entry draws 65 % less power, but a power record also needs the record's score,
and this entry scores 0.0166 lower. So it sets no record.

| | Mingyu Jeong, second entry | doublemlabs, first entry, which it builds on | Nahata, UC San Diego, first entry, the record |
|---|---|---|---|
| score R² | 0.7766 | 0.7766 | 0.7933 |
| average power | 3.38 µW | 4.06 µW | 9.64 µW |
| standard cells | 215 279, and 157 744 after synthesis | 220 187, and 158 470 after synthesis | 256 872 |
| area of the die | 8.07 mm² at 22 % utilisation | 8.83 mm² at 20 % utilisation | 9.39 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 52 | 52 | 150 |
| clock gates | 681 | 1 932 | 2 861 |

### The network

As in doublemlabs' entry, two recurrent networks of 80 spiking neurons and two filter-bank networks after J.d'Arc's
GamAM-MLP see the same events, and one read-out adds them. The training is doublemlabs' with one added line, which
sets every hidden weight of the filter banks to −4, 0 or +4, the values they already have. Our retraining gave the
team's files bit for bit, with every number equal to those of doublemlabs' entry. The choice among trained models,
which doublemlabs made by their test scores, is kept.

### The circuit

The outputs and their times equal those of doublemlabs' circuit on every test bin. What changed:

- **A clock gate for each phase.** In doublemlabs' circuit, one gate for each bank and one for the spiking part run
  whenever the part is busy. Here a bank has three, for the events, the filters and the layers, and the spiking part
  two. The gates of the filters, the layers and the neurons run only in their own phases. In all, 15 gates hang on the
  main clock and 666 behind them, none deeper.
- **Fewer gates for the image.** A longer shift register collects the image and writes several rows or words at a
  time, with 187 gates instead of 1 481.
- **Narrower layers.** With weights of ±4 only, the two lowest bits of the 288 sums of the hidden layers are always
  zero. The team dropped them and the shifts for the weights 1 and 2, and codes a weight in 2 bits instead of 3.
- **One input decoder** for the event's channel serves both banks.
- **Delay cells of its own,** 7 354 more than doublemlabs', in chains of 4 to 10 between registers behind different
  clock gates, for the hold check. Most switch only while the image loads.

### What helped and what it costs

We split the power by part and kind of cell. The reports of each cell add up to 0.02 µW more than the totals. Of the
0.68 µW saved, 0.60 µW come from the filter banks and 0.06 µW from the spiking part. The clock trees behind the clock
gates draw 0.63 µW instead of 1.06 µW. Most of the difference, 0.39 µW, is in the trees right behind the gates of the
three parts, which in doublemlabs' circuit run whenever a part is busy. The logic draws 0.17 µW less, almost all of it
in the filter banks.

The price is in delay cells. The team's own and the 14 392 that the timing repair added draw 0.27 µW, 0.08 µW more
than in doublemlabs' layout, and the leakage rises from 1.00 to 1.01 µW. At 22 % utilisation the die is 9 % smaller.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training uses the training and validation blocks only, and the pipeline makes every trained number from the
  data in one run;
- the trained numbers are in `rtl/gen/` only, one circuit serves the three sessions, and with an image of zeros the
  circuit gives no useful output;
- nothing counts bins or time, and the power window is slightly busier than the whole test block;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog, and the
  two descriptions of each weight table agree on every row;
- no sum can overflow where doublemlabs' does not;
- the layout kept the clock gates, adders and weight tables that the design places itself, apart from 50 cells that
  it resized, and turned 374 of the team's 9 266 delay cells into buffers;
- the 681 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

The entry builds on the evaluated files of doublemlabs' first entry, commit ee552fb, under the Apache-2.0 licence. It
keeps `rtl/neat_neuron.v`, `rtl/neat_clkgate.v`, `rtl/neat_hold.v` but for a comment, `pipeline/cells/` and 15 of the
18 other files of `pipeline/`. The team rebuilt `rtl/neat_fb.v`, changed `rtl/neat_snn.v` and `rtl/neat_decoder.v`,
one line of `pipeline/fb_train.py`, one check of `pipeline/hybrid_gen.py` and the weight codes of
`pipeline/shared_filter_roms.py`. Through doublemlabs, the entry uses KS^2's two-bank hybrid, IrajPatel's sparse
training, MASIHA's hybrid with input weights for each session, Hyper Grey's shared filter arithmetic, smallwave's
filter-bank circuit, Akshobhya's recipe for the spiking networks and J.d'Arc's GamAM-MLP training in
`pipeline/fb_train.py`, the one file that derives from it. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0
licence in [submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking circuit comes from our baseline through
MASIHA.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
