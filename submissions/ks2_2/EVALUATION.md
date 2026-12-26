# Evaluation: KS^2

| | |
|---|---|
| team | KS^2 |
| design | Two-bank hybrid, hold-safe clock gating: 3x80 SNN + two 20-wide filter banks |
| source | https://github.com/Krithik4/neat-ks2-decoder, commit `908181237387f12cda8ac7121573dd46411a39a4` |
| evaluated on | 2026-12-25 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7756 |
| average power | 7.48 µW |
| cells | 262 971 |
| area of the die | 10.34 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## How this design set the record

KS^2's second entry, submitted on 21 December 2026, sets an accuracy record. It takes Hyper Grey's third entry, whose
Verilog scored above the record but whose layout failed the hold check. The team changed the clock gating of the input
matrix and the training of the spiking networks, and our flow accepted a layout at its second attempt. The entry
scores 0.0131 above the record, where an accuracy record needs 0.01, and draws 44 % more power.

| | KS^2, second entry | MASIHA, third entry, the record | Hyper Grey, third entry |
|---|---|---|---|
| score R² | 0.7756 | 0.7625 | 0.7748 |
| average power | 7.48 µW | 5.20 µW | not measured |
| standard cells | 262 971 | 243 892 | 195 842 after synthesis, no accepted layout |
| area of the die | 10.34 mm² at 20 % utilisation | 7.88 mm² at 20 % utilisation | 10.62 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 50 | 51 | 50 |
| clock gates | 2 118 | 666 | 1 388 |
| loaded for each session | 4.2 kB: input weights of two banks, bias row, read-outs | 2.6 kB: input weights, bias row, read-outs | 4.2 kB, the same parts |

### The network

The network is that of Hyper Grey's third entry. Three recurrent networks of 80 spiking neurons and two filter-bank
networks after J.d'Arc's GamAM-MLP see the same events, and one read-out adds them.

New is a penalty in the training of the spiking networks, from the team's first entry. When the neurons of a network
fire more than 2 spikes per bin on average, the loss grows with the square of the excess. Then 188 of the 240 neurons
fire on the training and validation blocks and stay in the circuit. In our retraining of Hyper Grey's entry 226
stayed.

### The circuit

The circuit is Hyper Grey's, with one change. Each filter bank keeps its input matrix, loaded for each session, in 96
rows of 80 flip-flops. Each row had one clock gate. Now each row has five, one for every 16 flip-flops, behind the same
write gate. A row takes the same bits on the same write as before, so no result changes.

In Hyper Grey's three layouts, every path that failed hold sat in the second filter bank. There, registers behind the
core gate got their clock later than the registers that feed them, partly through long clock wires. In this layout no
path fails at any corner. The worst hold slack is 0.07 ns at the fast corner.

The first attempt stopped after clock-tree synthesis, because three clock gates had lost their clock, a known fault of
the tool version. Two of them were new row gates. As our flow does in that case, the second attempt placed every clock
gate at the centre of its flip-flops first, and it was accepted. The clock wires into three gates
behind the core gate, which delayed the clock by up to 1.86 ns in Hyper Grey's layouts, now delay it by at most
0.18 ns. Hyper Grey's layouts never took this path, so our runs cannot tell how much the new rows alone contribute.
IrajPatel's first entry kept Hyper Grey's rows with other weights, and our flow accepted its layout at the second
attempt, with a larger hold margin.

### What helped and what it costs

The score is higher than the record's in each session, by 0.010, 0.012 and 0.017. Most of the gain was there already:
our simulation of Hyper Grey's Verilog scored 0.7748. By the team's numbers, the penalty raises the score from 0.7748
to 0.7756, within the spread of seeds.

The second filter bank costs power. By the team's numbers, a design without it draws about 2 µW less and scores 0.0034
lower. The hold repair of the layout added 14 431 cells, 5.5 % of all cells, which draw about 0.22 µW. The leakage is
1.19 µW, 16 % of the power. The 768 new row gates draw almost nothing, because their clocks never ran during the power
measurement.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and our retraining gave the same files,
  bit for bit;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- the bound on the membranes, 3 590, holds for every input that follows the interface. From the weights of our
  retraining we found the same bound and the same 188 neurons;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- the layout kept every clock gate, each new row gate with its 16 flip-flops, every adder cell, one of 8 912 resized,
  and the team's 2 668 delay cells for hold, 2 of them as buffers;
- the 2 118 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

From Hyper Grey's third entry the entry takes every file of `pipeline/` and `rtl/` without change, except
`pipeline/run_pipeline.sh`, `snn_train.py`, `warm_grid8.py`, `dual_refit.py`, `hybrid_gen.py` and `rtl/neat_fb.v`.
The penalty comes from the team's first entry. Through Hyper Grey and MASIHA the entry uses smallwave's filter-bank
circuit with the functions of its integer model in `pipeline/fbs_int.py`, and J.d'Arc's GamAM-MLP training in
`pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking training in `pipeline/snn_train.py` is smallwave's,
through Akshobhya, and the adders of the filter-bank neurons keep part of Akshobhya's netlist. The spiking circuit
comes from our baseline through MASIHA.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
