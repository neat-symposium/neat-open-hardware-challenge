# A filter-bank network that works once per bin

An entry for the [NEAT Open Hardware Challenge](https://github.com/neat-symposium/neat-open-hardware-challenge): a small
nonlinear decoder of finger velocity for the power range below 1 µW.

| | indy_20160622_01 | indy_20160630_01 | indy_20170131_02 | mean |
|---|---|---|---|---|
| test R² | 0.7445 | 0.5791 | 0.7194 | **0.6810** |
| average power, µW | 0.503 | 0.454 | 0.461 | **0.473** |
| clock cycles per bin in the power window | 22.8 | 16.5 | 13.9 | |

The layout has 37 900 standard cells on a die of 1.73 mm² at 15 % utilisation. These are our own numbers, from the
scripts of the challenge at commit `8ef55d1`.

## The network

Per bin of 4 ms:

    sum_p  = o_p + the sum of W[c][p] over the channels c that fired       8 signals p, weights of 4 bits
    s_lp   = s_lp - (s_lp >> K_l) + sum_p                                  4 leaky integrators per signal: K = 3, 4, 5, 7
    q_lp   = s_lp >> (K_l - 4), limited to 8 bits (K = 3: << 1)            the running means of sum_p, 32 in all
    h_j    = relu(the sum of U[j][lp] q_lp + b_j), limited to 8 bits       16 hidden units
    out_a  = the sum of A[a][j] h_j;  velocity = a * out + b               2 axes, two read-out constants each

- `W` (96 × 8) and the offsets `o` (8) belong to the session and are loaded: 97 words of 32 bits, 388 bytes.
- `U` (16 × 32), `b` and `A` (2 × 16) are the same for the three sessions and are part of the circuit. The projection
  brings the electrodes of each session onto the same 8 signals, so that one network can read them.
- Every weight has 4 bits: a sign and a code for one of the magnitudes 0, 1, 2, 3, 4, 6, 8, 12, a tiny floating-point
  number. A product needs at most two shifted copies of the input. The offsets are 4-bit integers.

## The circuit

`rtl/neat_decoder.v` holds the memory, the sums and the integrators, `rtl/neat_fixed.v` the hidden layer and the read-out.

- **An event takes one clock cycle.** Its channel selects one row of the memory (one-hot select, AND, OR), and the 8
  weights of the row are added to the 8 sums. Apart from the one-bit output flag, only these 8 registers get a clock.
- **The tick takes one more.** It updates the 32 integrators and restarts the sums from the offsets.
- **The fixed layers are plain logic behind the integrators**, without a clock, a state machine or a stored weight. Their
  inputs change only at the tick, so they switch once per bin. The result is on the outputs in the next cycle, and the
  circuit releases its clock.
- **The memory is made of latches**, in six blocks of 16 rows and one more row for the offsets. A row is written through
  two clock gates, one for its block and one of its own. After the load no clock reaches the latches.
- **The blocks of the memory and the 18 sums of the fixed layers stay separate modules** through the synthesis
  (`keep_hierarchy`), as the tips of the challenge advise. Each of them can then be placed in one spot, with short wires
  inside ([below](#what-we-learned)).
- **The clock is slow: 250 kHz.** An event arrives every second cycle at most, so the fullest possible bin, with 96
  events, takes about 200 cycles or 0.8 ms of the 4 ms.
- **No register can overflow.** The widths follow from the largest possible sums, and `pipeline/generate.py` computes
  those of the fixed layers from the trained weights.

Where the power goes, for indy_20160630_01 (`flow/tools/power_by_class.py` of the challenge):

| kind of cell | cells | switching and internal, µW | leakage, µW | sum, µW | share |
|---|---|---|---|---|---|
| logic | 25 526 | 0.203 | 0.061 | 0.265 | 58 % |
| buffers and inverters | 6 931 | 0.059 | 0.025 | 0.084 | 18 % |
| latches | 3 104 | 0.000 | 0.025 | 0.025 | 5 % |
| gated clock trees | 683 | 0.017 | 0.007 | 0.023 | 5 % |
| flip-flops | 665 | 0.015 | 0.006 | 0.021 | 5 % |
| root clock tree | 15 | 0.018 | 0.000 | 0.018 | 4 % |
| hold delay cells | 870 | 0.010 | 0.004 | 0.013 | 3 % |
| fill, tap and decap cells | 573 613 | 0.000 | 0.003 | 0.003 | 1 % |
| clock gates | 106 | 0.001 | 0.001 | 0.002 | 1 % |
| **total** | | | 0.131 | **0.454** | |

A bin costs 1.8 to 2.0 nJ. More than half of the power goes into logic, and it hardly depends on the number of events
(0.29, 0.26 and 0.28 µW for 8.4, 5.3 and 3.9 events per bin): it is mostly the fixed layers, which settle once per bin.
The clock takes a tenth, because it stops as soon as the result is out. Leakage is more than a quarter of the total.

## Training

`pipeline/train.py` fits all three sessions at once by gradient descent (PyTorch, one CPU thread, 2 to 4 minutes): the three
projections with their offsets, and the shared layers. The loss is the squared error of each axis, divided by the
variance of its velocity. From 30 % of the steps on, all weights are rounded to the numbers of the circuit in the forward
pass, with straight-through gradients. The average effect of rounding down in the integrators is part of the forward
pass. One channel in ten is dropped at random in each sample. At the end, the read-out constants of each session are
fitted by least squares on the outputs of the integer model (`pipeline/model.py`), which computes what the circuit
computes, bit for bit.

The submitted model is trained on the training and the validation block together. Its seed is 1, the first one tried.

## How the design was chosen

On the training and validation blocks only. Each row is one model, trained on the training block; its integer model is
scored on the validation block (`pipeline/run_pipeline.sh train data/sandbox fit=train key=value`).

| change | settings | validation R² |
|---|---|---|
| **the design as submitted** | | **0.695** |
| the same with another seed | `seed=2` | 0.686 |
| three leaks | `KS=4,5,7` | 0.681 |
| four leaks closer together | `KS=3,4,5,6` | 0.674 |
| 8 hidden units instead of 16 | `H=8` | 0.673 |
| 12 projected signals instead of 8 | `P=12` | 0.690 |
| all weights 4-bit integers up to 7 | `W=0,1,2,3,4,5,6,7`, `U` and `A` the same | 0.689 |
| the same with another seed | and `seed=2` | 0.690 |
| only the read-out weights as integers | `A=0,1,2,3,4,5,6,7` | 0.687 |
| hidden weights 0, 1, 2, 4 only | `U=0,1,2,4` | 0.683 |
| half of the hidden weights | `nnz=16` | 0.661 |
| less dropout | `drop=0.05` | 0.687 |
| twice the training steps | `steps=8000` | 0.694 |

About 25 earlier trials on the same two blocks, in floating point or with a first version of the training, led to this
family of designs and are not in the table.

Two seeds of the design are 0.009 apart, so a difference of 0.01 or less says nothing. Clearly worse are fewer hidden
units, fewer hidden weights and leaks without the long memory of K = 7. More signals and longer training bring nothing, so
the design stays small. The floating-point weights are no better than 4-bit integers here; they are also no larger.

For orientation: linear decoders on the same blocks (ridge regression on leaky-integrated spikes, in floating point, not
part of the pipeline) reach 0.435 with one leak, 0.508 with two, 0.536 with three and 0.544 with four. The step from
there to 0.69 comes from the hidden layer.

**The test block** was scored after the design, the settings and the seed were fixed, and nothing in the network changed
after that: every later simulation gives the same outputs. Only the division of the Verilog into modules and the
utilisation of the layout still changed (next section).

## What we learned

- **A hidden layer is cheap when it works once per bin.** It has no clock and no stored weight, and it takes the score from
  the 0.54 of a linear decoder with the same leaks to 0.69 on the validation block. The price is area.
- **Wires, not cells, decide whether such a layer can be routed.** 436 of the 512 possible hidden weights are not zero, so
  almost every filtered signal, 8 wires wide, goes to almost every unit. Synthesised as one flat circuit, the design had
  1.83 m of wire after global placement at 15 % utilisation. At 50 % and at 35 % its global routing stayed congested. At
  20 % the detailed router still had 641 violations after nine iterations, three hours on one core, and we stopped it.
  With the memory in six kept blocks the wire fell to 1.71 m, and with a kept module for every sum to 1.42 m, for 4 %
  more cell area. This version was routed at 15 % without a violation after six iterations, in less than an hour.
- **A small floating-point format is no gain at 4 bits.** With the rounding inside the training, integers up to 7 do as well.
- **A slow clock costs nothing here.** The circuit needs the same number of cycles as at 5 MHz and gives the same
  outputs, every result is ready in time, and a simulation of 1000 bins takes 7 s instead of 19 s.

## Comparison

| design | test R² | power, µW | cells |
|---|---|---|---|
| starter design of the challenge | 0.408 | 0.59 | 7 963 |
| CityU-Optima-Ruoyu, a linear decoder, the lowest power among the listed entries | 0.497 | 0.57 | 39 172 |
| **this entry** | **0.681** | **0.47** | 37 900 |
| MASIHA, sparse recurrent SNN, the next higher power among the listed entries | 0.738 | 3.61 | 162 388 |
| MASIHA, the record | 0.763 | 5.20 | 243 892 |
| baseline of the challenge | 0.726 | 5.99 | 260 250 |

The numbers of the starter design are from its page, the others from the leaderboard of 25 December 2026. This entry sets
no record: the record scores 0.08 more. Its place is the low end of the power range. It takes less power than any entry
listed on that day, and scores 0.18 more than the linear decoder that had the lowest power until then. The sparse SNN, at
the next higher power, scores another 0.06 more with about 8 times the power. Of the listed entries, only the linear
decoder and the alternative baseline of the organisers (0.649 at 7.59 µW) score less.

## Run it

From the root of the challenge repository, after `source env/env.sh`, with this folder as `mysub` and the data prepared:

```bash
mysub/pipeline/run_pipeline.sh all data/sandbox                       # train and generate, a few minutes
"$NEAT_PYTHON" mysub/pipeline/score_model.py data/prepared            # the score, with the integer model
S=indy_20170131_02
tb/run_rtl.sh mysub $S data/streams/$S/test_full.hex work/rtl_$S
"$NEAT_PYTHON" mysub/pipeline/check_bitexact.py $S data/prepared/$S.npz work/rtl_$S/out.txt
evaluate/regenerate.sh mysub work/regen && evaluate/evaluate.sh mysub work/eval
```

## What comes from others

- The starter design of the challenge (Apache-2.0): the leaky integrator with its rounding, the one-cycle handshake, the
  structure of the pipeline scripts and the settings that make the training repeatable.
- The baseline of the challenge (Apache-2.0): the clock gate for the simulation, `rtl/neat_clkgate.v`, and its macro.
- The idea of a loaded projection of the electrodes in front of a filter bank and a fixed network with coarse weights that
  all sessions share comes from GamAM-MLP by J.d'Arc (`submissions/jdarc_1`), a design with about 5 times as many cells.
  No code was taken from it.

An AI assistant (Claude Code by Anthropic) wrote the circuit, the training code and this description.

Licence: Apache-2.0 (`LICENSE`).
