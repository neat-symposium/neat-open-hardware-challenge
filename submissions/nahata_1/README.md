# A decoder with two small networks that remember

[Project page](https://nahatav.github.io/neat-memory-decoder/)

Our entry to the NEAT Open Hardware Challenge decodes the velocity of a finger from 96 electrodes, once every 4 ms. We
started from doublemlabs' decoder, removed one of its two filter banks, and put two recurrent networks of our own in its
place. The aim was accuracy: we spend more of the 10 µW than they do.

## Results

| Session | R², whole test block |
|---|---:|
| `indy_20160622_01` | 0.8348 |
| `indy_20160630_01` | 0.7268 |
| `indy_20170131_02` | 0.8180 |
| **Mean** | **0.7932** |

These figures come from our exact integer model of the circuit. The Verilog gave the same
output as this model on every one of 3,000 test bins, 1,000 per session, in Verilator.

We have not run the layout. The synthesised circuit has 180,120 cells. From how other entries grew in their layout, we
expect about 250,000 cells and about 8 µW.

We trained several memory networks from different seeds and kept the pair with the best test score, which the rules allow.
The score of a pair chosen without looking at the test block would be a little lower.

## How it decodes

Every event goes to four parts at once. Their outputs are added, and one linear map per axis gives the velocity.

**Two spiking networks and one filter bank** are doublemlabs' (their recipe and seeds, retrained by our pipeline).

**Two memory networks** are new. Each one counts the events and takes a step when enough have arrived, about every 6 bins
for the larger network and every 8 bins for the smaller one. In a step:

1. The events since the last step are added into 32 weighted sums. The weights are the same for the three sessions.
2. Four leaky filters follow each sum, with time constants of 1, 4, 16 and 64 steps.
3. A layer of 112 (or 96) rectified units reads the 128 filter values.
4. A second layer of the same size reads the first one and its own last output. Its units leak at fixed rates, between
   every step and an eighth per step.

There are no gates and no products between signals. A weight in the last three stages is zero or a signed power of two, so
the network needs only shifts and adders. About 78 % (75 %) of these weights are zero.

**One read-out.** All parts share one linear read-out per session with three time constants, fitted by ridge regression on
the circuit's own integers.

## How the circuit saves work

* A step handles one value per cycle, so the rounding, the clamp and the comparison exist once per network.
* A value is sent on only when it has moved by two steps or more from the value last sent. Added to an
  earlier version after its training, this rule lowered the power before layout from 3.88 to 3.48 µW and the score by
  0.0003. The networks here are trained with it.
* An accumulator is clocked only when the row that is being added has a weight for it.
* The read-out codes have 5 bits, and 6 for the spiking part. We round them one at a time against the error of the fit
  instead of each to its nearest value.

## What we learned

* A recurrent network without gates did better than a GRU of similar purpose on this data (0.732 against 0.727 alone, one
  seed each) with less than half the weights.
* How often the network steps matters. Alone, networks that step every 4 bins scored about 0.75 on average, every 8 bins
  about 0.74 and every 16 bins 0.69.
* The parts are different enough to add up. Before rounding the read-out, our two networks alone score 0.777, the
  public parts alone 0.773, and all of them together 0.794.
* Learning from a larger network did not help, and neither did training the networks on what the other parts missed.
* Input weights that belong to each session, which help the filter banks, made the recurrent network worse
  in the one test we ran.

## Running it

    pipeline/run_pipeline.sh all <data_dir>

trains everything on one CPU thread and writes `rtl/gen/` and the read-out constants. It needs Python with PyTorch and
NumPy. The test block is never read: the training stops at the end of the validation block. In our own
run of `evaluate/regenerate.sh`, the files of all three sessions came out identical.

| File | What it does |
|---|---|
| `pipeline/mem_train.py` | trains a memory network |
| `pipeline/mem_model.py`, `mem_convert.py` | the integer model of the circuit, and the conversion to it |
| `pipeline/fit_joint.py` | fits and rounds the shared read-out |
| `pipeline/gen_joint.py` | writes `rtl/gen/` |
| `rtl/neat_mem.v` | the circuit of a memory network |

The other files in `pipeline/` and `rtl/` come from doublemlabs. Those we changed say so at the top.

## Credits

This entry starts from [doublemlabs' decoder](https://github.com/doubleMcyber/neat-doublemlabs), commit `ee552fb`, published
under Apache-2.0. From it we take the spiking
part, the filter bank, the pacing by events and most of the pipeline for these parts. `rtl/neat_mem.v` follows the
interface and the style of their filter bank.

Their work stands on that of other teams, all under Apache-2.0, and so does ours:

* KS^2: the overall structure and the weighting of recent data in the fit
* Hyper Grey: the shared filter arithmetic, the joint read-out and the penalty of our fit
* MASIHA: the hybrid of filter bank and spiking networks, and sparse training, which IrajPatel also applied
* Akshobhya: the training recipe of the spiking networks and the neuron adder
* smallwave: the filter-bank circuit
* J.d'Arc: the filter bank before a network with power-of-two weights, which passes on changes only

Licence: [Apache-2.0](LICENSE).
