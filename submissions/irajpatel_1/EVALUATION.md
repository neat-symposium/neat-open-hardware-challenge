# Evaluation: IrajPatel

| | |
|---|---|
| team | IrajPatel |
| design | D2: Hyper Grey 3's three-bank decoder trained with sparse connections |
| source | https://github.com/irajPatel/neat-d2-irajpatel, commit `77a58fc1a4388fa67afedd5ce01428d17a21e287` |
| evaluated on | 2026-12-24 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7702 |
| average power | 7.27 µW |
| cells | 265 994 |
| area of the die | 10.35 mm² at 20 % utilisation |
| eligible | yes |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

IrajPatel's first entry, submitted on 20 December 2026, takes Hyper Grey's third entry and trains it with sparse
connections. The circuit is Hyper Grey's and unchanged. The entry scores 0.7702, the highest score of all eligible
entries so far, at 7.27 µW. It sets no record. The record, MASIHA's third entry, scores 0.7625 at 5.20 µW. An accuracy
record needs a score of at least 0.7725, and a power record at most 90 % of the record's power.

| | IrajPatel, D2 | MASIHA, third entry, the record | Hyper Grey, third entry, the base |
|---|---|---|---|
| score R² | 0.7702 | 0.7625 | 0.7748 |
| average power | 7.27 µW | 5.20 µW | not measured, no layout accepted |
| standard cells | 265 994, and 187 559 after synthesis | 243 892 | 195 842 after synthesis |
| area of the die | 10.35 mm² at 20 % utilisation | 7.88 mm² at 20 % utilisation | 10.62 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 50 | 51 | 50 |
| clock gates | 1 391 | 666 | 1 388 |
| loaded for each session | 4.2 kB: input weights of two banks, bias row, read-outs | 2.6 kB: input weights, bias row, read-outs | 4.2 kB, the same parts |

### The network

Three recurrent networks of 80 spiking neurons and two filter-bank networks after J.d'Arc's GamAM-MLP see the same
events, and one read-out adds them. The recipe, the seeds and the fit of the read-out are those of Hyper Grey's third
entry. What is new is the sparse training. In each spiking network, the smallest 75 % of the input weights and 50 % of
the recurrent weights are set to zero during the training. Their share grows from zero over the first seven tenths of
the steps, as in MASIHA's first entry. The team's pipeline keeps them at zero through Hyper Grey's 400 further steps on
the weight grid. In both filter-bank networks, half of the weights of each hidden layer are held at zero, an option that
MASIHA's code already had.

The team trained on an AMD processor, and our retraining gave other weights, as the FAQ expects. Our files are the ones
evaluated, and they score 0.0015 below the team's own. On our computer and with the same seeds, Hyper Grey's third entry
scored 0.7748, so here the sparse training cost 0.0046.

### The circuit

The Verilog is that of Hyper Grey's third entry, byte for byte. The weights of the spiking networks and of the hidden
layers are hardwired as tables of logic. Each spiking neuron has its own clock gate, and a weight of zero leaves it
closed. With the sparse weights, the spiking tables hold 14 776 nonzero weights, against 32 241 in our run of Hyper
Grey's entry, and synthesis gives 8 283 fewer cells.

### What helped and what it costs

By the team's estimate before layout, the sparse weights save 12.6 % of the power of Hyper Grey's third entry. We could
not check this, because that entry has no accepted layout. We measured 7.27 µW after layout, 2.6 times the team's
estimate. The estimate leaves out the clock trees, which draw 1.9 µW here. The timing repair added 65 115 buffers and
delay cells, a quarter of all cells. Together with those of the design itself, buffers and delay cells draw 1.6 µW. The
leakage is 1.21 µW, 17 % of the power.

The first layout, with the hold margin of 0.3 ns, failed the hold check, almost only in the second filter bank. There,
at the typical corner, a register of the input matrix got its clock 1.8 ns later than the register that feeds it. The
repeat with a margin of 0.4 ns was accepted, as the flow provides.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and the pipeline makes every trained
  number from the data in one run;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- the zeros are where the team says. In our files 75 % of the input weights and 51 to 55 % of the recurrent weights of
  each spiking network are zero, and exactly half of each hidden layer;
- from the weights, no membrane can pass 3 406, so the neurons keep only their lower limit for every input that follows
  the interface. The sums of the filter-bank neurons cannot leave their 16 bits;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- the layout kept the clock gates, delay cells and adders that the design places itself, apart from 9 adder cells
  that it resized and 2 delay cells that it turned into buffers;
- the clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

The entry is Hyper Grey's third entry with four files of `pipeline/` changed: `run_pipeline.sh`, `snn_train.py`,
`warm_grid8.py` and `fb_train.py`. The sparse training follows the code of MASIHA's first entry. Through Hyper Grey and
MASIHA the entry uses smallwave's filter-bank circuit with the functions of its integer model in `pipeline/fbs_int.py`,
and J.d'Arc's GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0
licence in [submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking training is smallwave's through Akshobhya, and
the spiking circuit comes from our baseline through MASIHA. The team describes its earlier work in
[PREVIOUS_KNOWLEDGE.md](https://github.com/irajPatel/neat-d2-irajpatel/blob/77a58fc/PREVIOUS_KNOWLEDGE.md) in its
repository.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
