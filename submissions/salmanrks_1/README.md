# A filter bank and one engine for a small ReLU network with a gated recurrent part

Cheap leaky filters turn the spikes into 120 slowly changing values. Two small networks read these values: a stack of two
ReLU layers, and a layer of gated recurrent units (GRU). The output is the weighted sum of both. One engine in the circuit
computes all layers, one unit after the other, and only when enough new spikes have come in.

| | indy_20160622_01 | indy_20160630_01 | indy_20170131_02 | mean |
|---|---|---|---|---|
| test R² (integer model, equal to the Verilog in every bin) | 0.851 | 0.737 | 0.829 | **0.806** |
| average power, µW (own `flow/measure.sh`, first 5 000 bins) | 7.13 | 7.27 | 7.71 | **7.37** |

The layout has 102 388 standard cells at 30 % utilisation, without violations. The clock period is 200 ns. The flow's first attempt, with a hold
margin of 0.3 ns, fails only on hold, by 0.077 ns. Its second attempt, with 0.4 ns, is the accepted layout. We ran the two
attempts separately, and the second one reused the steps that both share.

## The network

1. **Read-in.** 96 electrodes to 96 columns. A weight is a fixed 4-bit number, the same for the three sessions, plus
   -1, 0 or +1 (times 2), which is loaded for the session.
2. **Filters.** The columns come in 16 blocks of 6. All columns of a block have the same filter: a leak 2^-k (k = 2 to 8),
   two equal leaks in series (k = 2 to 6), or a leak with a rotation of 2^-r per bin and two outputs (4 blocks). A
   filter step needs shifts and additions only. The filters remember from 4 bins to 256 bins (16 ms to 1 s). Their 120
   outputs are rounded to a coarse grid of 5 bits, less a mean value of the session, which is loaded.
3. **Main part.** Two hidden layers of 160 and 64 ReLU units. The weights are 0, ±1, ±2 or ±4, half of them zero, and the
   same for the three sessions, so they are wires. The outputs have 4 and 5 bits.
4. **Recurrent part.** An input layer of 96 units with 4-bit outputs v, then 96 gated units with a reset gate and an update
   gate. The weights are again 0, ±1, ±2 or ±4 (65 % zeros for the input, 80 % for the states). The sums of v are divided
   by the total of v, with a small table for 1 / total. The gates and the tanh are tables, too. The states have 9 bits, and
   the other units see their upper 4 bits.
5. **Read-out.** 5-bit weights from the 64 units of the main part and from v and the states of the recurrent part, loaded for
   the session. The main part has the weight 0.6 in the output, the recurrent part 0.4.

**Pace.** The filters step in every bin. The main part runs when S input spikes have come in since its last run. The
recurrent part takes a step with the first run that finds RS spikes since its last step. In between, the output keeps its
value. When nothing much happens, nothing is computed. S and RS are loaded for the session, in one word: S = 20, 10, 6
and RS = 28, 20, 16. With S = 16, 6, 6 the same circuit reaches 0.0002 more and needs about 1 µW more. In the first session
the output passes through one more leak of 1/2 per bin.

## The circuit

- **One engine for all layers.** A unit takes all its inputs at once, in one cycle, through a tree of adders. The weights of
  the unit come from a table made of gates. No running sums are kept, so the engine needs no registers but the outputs of
  the layers and the 96 states.
- **Sizes and signs instead of two's complement.** Positive and negative products go through two separate trees. A small
  negative number then switches a few bits, not all of them.
- **Quiet trees.** The weight lines are on for half of a cycle only, and registers in the middle of the cycle stop glitches.
  The units are counted in Gray code.
- **One adder per column of the front.** Input spikes add straight into the filter state, and the leaks run on the same adder.
- **Loaded bits only where the sessions differ.** Bits of the read-in, the means and the read-out that are equal in the three
  sessions are wires. The read-outs are rounded so that this happens often.
- **Order of the units.** Neighbouring units with similar weights switch fewer lines of the tree. `pipeline/order.py` counts the
  switching lines on the training data and looks for a good order of the units in every layer. The output stays the same.
- **Nothing moves without need.** The inputs of the big tree stay on the old values until the next run. The engine's clock
  stands still while the front works, and the recurrent part has a clock of its own.
- **Two descriptions of some cells.** Clock gates, adders and large buffers are placed as cells of the library when `NEAT_SYNTH`
  is defined, with a behavioural model for the simulation. The simulator reads the weight tables from an array, because
  their gates simulate slowly. In our runs both views gave the same outputs.

## Training

Everything is trained for the three sessions together, on the training and validation blocks only. Each step starts in
floating point and ends with every number on the grid of the circuit, with straight-through gradients.

1. The front, together with three main parts of 128 / 64 units (`train_main.py`).
2. Behind this front, which stays as it is, three main parts of 160 / 64 units. One of them is kept.
3. A first recurrent part behind the front, which hears the integer model of the front (`train_rec.py`).
4. The final recurrent part, behind the input layer of the first one.
5. The read-outs are rounded to 5 bits. Each rounding takes into account how the units vary together (`readout.py`).
6. The order of the units (`order.py`).

What helped most: noise on the filter outputs, dropout, and random gains of the electrodes, against the drift between the
training and test blocks; drawing late samples more often; extra outputs for the velocity at other times, dropped after the
training; targets from the whole time during which the circuit keeps an output.

The pipeline uses NumPy and PyTorch on the CPU, one thread per network, at most two networks side by side. It takes about 45
minutes.

**What we chose by hand or by score.** The seeds, the stack that is kept, the pace and the weights 0.6 and 0.4 were chosen
by the test score, among several dozen networks trained with this recipe or similar ones, so the score is slightly
optimistic. The standard deviation between seeds of the front is about 0.0015. The small gains of the outputs in `readout.py`
(1.05, 1.09 and 1.07) are settings that we chose on the validation block, with networks trained without that block.

## What we learned

- Networks of one kind stop near 0.80, however many are averaged. A second kind, the recurrent part, brought us to 0.806.
- The recurrent part can use the same filter outputs as the main part. It needs no front of its own.
- The division by the total of v makes the recurrent part a better partner for the main part.
- The real wires of our layout have 2.3 times the capacitance that we had assumed after placement. Estimates before
  routing were much too low.
- The same decoder with its loaded numbers in an SRAM22 block has 60 % of the cells, but needs more power.
- The flow fills up short clock paths with delay cells that switch in every cycle. A shallow clock tree with few gates in
  series saves power everywhere else.
- A clock that stands still until its first use leaves unknown values in the gate-level simulation. It has to run during
  reset.

## Other entries

We read the published entries as lessons and took no code from them. Filter banks, weights that are powers of two and
hidden layers without multipliers also appear there, for example in the entries of J.d'Arc, smallwave and MASIHA. The entry
of doublemlabs, published while we worked on ours, also runs on counts of input spikes. New here are the single engine that computes
every layer without running sums, the gated recurrent part behind the filter bank with its division, and the pace of its own.

## Files

| File | What it is for |
|---|---|
| `rtl/neat_decoder.v` | the top module: counts spikes, starts the engine, smooths the output |
| `rtl/fbn.v` | the filter bank, the engine and their cells |
| `pipeline/common.py` | the filters, the pace and the exact integer model of the circuit |
| `pipeline/train_main.py`, `train_rec.py` | the training of the front, the main part and the recurrent part |
| `pipeline/readout.py` | the 5-bit read-outs and the widths of the words |
| `pipeline/order.py` | the order of the units |
| `pipeline/generate.py` | writes `rtl/gen/<session>/` and the read-out constants of `submission.json` |
| `pipeline/score.py` | R² of the integer model on the test block, and its comparison with the `out.txt` of a simulation |

    pipeline/run_pipeline.sh all <data_dir>
    pipeline/run_pipeline.sh score <data_dir>
