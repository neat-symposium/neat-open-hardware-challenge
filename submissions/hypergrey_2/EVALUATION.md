# Evaluation: Hyper Grey

| | |
|---|---|
| team | Hyper Grey |
| design | Three-bank temporal covariance |
| source | https://github.com/Pulkit-10-0/hyper-grey-neat, commit `153ff252e521bc1cd52431fe6a814fd003599fe8` |
| evaluated on | 2026-12-19 with challenge repository `v1.0-43-ge0f5258` |
| score (mean test R²) | 0.7751 |
| average power | - |
| cells | - |
| area of the die | - |
| eligible | no: indy_20160622_01: no power measurement; indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20160630_01: no power measurement; indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared; indy_20170131_02: no power measurement; indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared; no accepted layout (neither the declared utilisation nor the 20 % fallback closed) |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

Hyper Grey's second entry, submitted on 12 December 2026, joins three spiking networks and two filter-bank networks
with one read-out. It scores 0.7751, which is 0.0126 above the record of MASIHA's third entry. The entry is not
eligible, because the flow accepted no layout. Our place and route at the declared 20 % utilisation stopped when
global routing had run for 8 hours, the limit of the flow. The circuit would also have been too large. In the same
run, synthesis gave 335 513 cells, and when global routing began the layout held 462 269. The limit is 300 000.
Without a layout there is no power measurement, so the entry sets no record.

| | Hyper Grey, Three-bank temporal covariance | MASIHA, third entry, the record |
|---|---|---|
| score R² | 0.7751 | 0.7625 |
| average power | not measured | 5.20 µW |
| standard cells | no accepted layout; 335 513 after synthesis | 243 892 |
| area of the die | no accepted layout; 13.26 mm² in the stopped run | 7.88 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 54 | 51 |
| clock gates | 952 | 666 |
| loaded for each session | 4.2 kB: two input matrices, bias row, read-outs | 2.6 kB: input matrix, bias row, read-outs |

### The network

The spiking part is the three networks of 80 recurrent neurons of smallwave's SNN-FB, which Akshobhya's "SNN-FB,
lower power" also uses. The pipeline trains them with the code and seeds of these entries, then for 400 more steps
with the hidden weights held on the multiples of 8 that the circuit stores. After these steps, a fifth of the
hardwired weights differ from those of Akshobhya's entry. Two filter-bank networks after J.d'Arc's GamAM-MLP, trained
with the seeds 2 and 17, see the same events. On our computer the first came out bit for bit as the network of
MASIHA's third entry.

One read-out, loaded for each session, adds all parts. The outputs of the two filter banks are summed and pass traces
with leak shifts 0, 4 and 7. The spiking part has traces with leak shifts 3 and 5. A ridge regression fits the
read-out to the exact integer model of the circuit on the training and validation blocks. Its penalty treats the time
traces of one neuron as a group. The team chose its settings by test scores, as the rules allow.

### The circuit

The circuit is that of the team's first entry, with three groups of 80 spiking neurons instead of two of 96, a second
filter bank and one read-out for both banks. The integrators of this read-out hold 29 bits and cannot overflow. The
clock gates on the upper bits of the sums are gone.

- **Two filter banks.** Each is MASIHA's filter-bank circuit, with an input matrix of 7 680 bits in flip-flops. The
  slowest filter stage now also sends a change only after it has moved two steps.
- **Shared row decoders.** As in the first entry, groups of 24 spiking neurons share the decoder of their weight
  table. Here the hardwired layers of the filter banks share their decoders too.
- **No upper limit on the membranes.** From the weights, the pipeline shows that no membrane can pass 3 942. Its 14
  bits hold up to 8 191.

### What helped and what it costs

The score is 0.0094, 0.0083 and 0.0202 above that of the record in the three sessions. By the team's own numbers,
the grouped read-out, the training on the weight grid and the new dead-band together raised the score of its earlier
two-bank version by 0.0065. We did not repeat these runs.

The cost is size. Before global routing, the flow had added 126 756 cells to the synthesised circuit, nearly all of
them buffers and delay cells for timing and the clock trees. The global router then worked through five rounds of 50
iterations and part of a sixth without removing the congestion.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and nothing stored. Our retraining gave
  other files than the team's, which were made on another kind of computer, so we evaluated ours. They score 0.7751,
  and the team reports 0.7754 for its own;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. Both filter banks carry
  read-out weights in every session, and with an image of zeros the circuit gives no useful output;
- no code runs only in simulation. The synthesis view gave the outputs of the Verilog on every bin, and the weight
  tables in library cells hold the same rows as the code that the simulator reads;
- every result came in time, nothing counts bins or time, and without the upper limit the neurons compute as before
  for every input that follows the interface.

### Where the parts come from

From MASIHA's third entry the entry takes `pipeline/snn_m2.py`, `pipeline/export.py`, `rtl/neat_clkgate.v` and
`rtl/neat_hold.v` without change, and it changes the other files of `rtl/` and five of `pipeline/`. From Akshobhya's
"SNN-FB, lower power" it takes `pipeline/snn_train.py`, which is smallwave's trainer, and its training settings. From
its first entry it takes `pipeline/membrane_bound.py`. Through MASIHA it uses smallwave's filter-bank circuit,
Akshobhya's adder netlist and J.d'Arc's GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026
Bo Chen, under the Apache-2.0 licence in [submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking circuit
comes from our baseline through MASIHA's entries, and its trainer through smallwave's and Akshobhya's entries. New
are `pipeline/warm_grid8.py`, `fit.py`, `dual_refit.py`, `recipe.py` and `shared_filter_roms.py`.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
