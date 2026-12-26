# doublemlabs: a decoder whose filter banks work when enough spikes have arrived

Our entry to the NEAT Open Hardware Challenge decodes the velocity of a finger from 96 electrodes, once every 4 ms. It
scores a mean test R² of **0.7766** at **4.06 µW** in our own run of the official flow. One circuit serves the three
recordings.

The design is a rework of KS^2's two-bank hybrid. We looked for work that the circuit repeats in every bin although its
result hardly changes, and removed as much of it as the accuracy allowed.

## Results

| Session | R², whole test block | Average power, µW | of which leakage | Clock cycles per bin |
|---|---:|---:|---:|---:|
| `indy_20160622_01` | 0.8326 | 4.68 | 1.00 | 60.6 |
| `indy_20160630_01` | 0.6986 | 3.78 | 1.00 | 49.0 |
| `indy_20170131_02` | 0.7987 | 3.72 | 1.01 | 46.6 |
| **Mean** | **0.7766** | **4.06** | 1.00 | 52.1 |

| Layout | |
|---|---|
| Standard cells, tap and fill cells not counted | 220 176 |
| Die | 8.83 mm², placed at 20 % utilisation |
| Clock period | 200 ns |
| Router violations | 0 |
| Worst hold slack over the nine corners | +0.072 ns (fast corner, maximum wires) |
| Worst setup slack over the nine corners | +114.6 ns (slow corner, maximum wires) |

How each number was obtained:

* **Power.** `flow/measure.sh` on the accepted layout, 5000 bins per session, with extracted wires. The routed circuit gave
  the outputs of the Verilog on all 15 000 bins, and no bin was late.
* **Layout.** The scripts and settings of `flow/harden.sh`, with a hold margin of 0.3 ns. In our run the clock-tree step
  left a clock gate without its clock, which the flow detects, and the flow then fixed the gates in place before that
  step. One attempt then crashed at the hand-over to the timing analysis, and the next was stopped during routing. We
  continued that one from the files saved just before routing, with a copy of `flow/harden.sh` that starts at this
  step. The checks that accept a layout are unchanged.
* **R².** Verilator on the 292 305 test bins, scored with `tb/score.py`. Our run of the challenge's
  Icarus simulation on the whole third session (52 116 bins, `tb/run_rtl.sh`) gave the output of Verilator on every bin, with no late bin
  and R² 0.799. The synthesis view of the design gave the same output. For the other two sessions the figures for the
  whole test block rest on Verilator.

## How it decodes

Every event goes to three parts at once. Their outputs are added, and one linear map per axis gives the velocity.

**Two spiking networks.** Each has 80 leaky integrate-and-fire neurons with recurrent connections. The weights are the same
for the three sessions and are built as logic. A session loads its own biases and readout weights. About 77 % of the
input and recurrent weights are zero.

**Two filter banks.** A bank forms 20 weighted sums of the 96 channels, with 4-bit weights that belong to the session. Five
leaky filters follow each sum, with time constants from 8 to 256 bins. Four of them feed a network with layers of 96 and
48 neurons, whose weights are zero or a power of two. A neuron passes on only the change of its value.

The two kinds of parts complement each other. The spiking networks answer to the latest spikes, and the banks remember
the last second.

## What we changed

**A filter bank waits for events.** In KS^2's circuit both banks run their filters and both network layers in every bin.
Here a bank counts the input events and compares the count with a threshold at the end of the bin. Below the
threshold it keeps adding input weights, repeats its last output and stops its clock. When the count reaches the
threshold, the threshold is subtracted and the bank does one full step. That happens in about 25 % of the bins.

The threshold is loaded with the session's weights: 30, 22 and 16 events, which is four times the mean number of events
per bin in the training and validation data. The second bank starts with a count of 11, so the two banks seldom work
in the same bin.

The number of events alone does not tell how much time has gone by. We therefore added a 97th input to each bank, which
fires once per bin and has trained weights like the others. The banks are trained with the stepping rule of the circuit,
on the same event counts.

**Slow filters take turns.** The three slowest filters of a sum move in every second step of the bank: ten of the 20 sums in
one step, the other ten in the next. Their leak is adjusted so that the time constants stay the same.

**Shorter words.** Fewer steps need fewer fraction bits. The running sums keep three.

**Two spiking networks, and mostly zeros.** KS^2 use three networks with dense weights. We train two, and the share of zeros
grows to 75 % during training. On the test blocks our network makes about 570 membrane updates per bin. We count about
2180 for theirs. A zero weight costs no update and no logic.

## The circuit does not depend on the bin number

The rules ask for the same circuit at all times (RULES.md, section 2), so three points deserve a remark.

A bank steps because of the events it has received since its last step. It does not know the bin number. With a silent
input it never steps, and with a busy one it steps more often, whether this happens at the start of a recording or an
hour later. An early version of ours stepped in every fourth bin with a bin counter. It worked, but we read the rule as
excluding it and gave it up.

One bit per bank changes with every step and decides which filters have their turn. It counts steps, not bins, and
the work of a step is the same for both of its values.

The 97th input adds the same weights to the sums in every bin, and every step sets the sums back to zero. The bank can
tell from it how long ago its last step was, as a leaky filter can. It does not decide when a bank steps.

## Files

| File | Contents |
|---|---|
| `rtl/neat_decoder.v` | top level: configuration addresses, the three parts, the joint readout |
| `rtl/neat_fb.v` | a filter bank: event counter, filters, the two network layers |
| `rtl/neat_snn.v`, `rtl/neat_neuron.v` | the spiking networks |
| `rtl/neat_clkgate.v`, `rtl/neat_hold.v` | clock gate and delay cells |
| `rtl/gen/` | written by the pipeline: shared weights as logic, one image per session |
| `pipeline/snn_train.py`, `pipeline/fb_train.py` | training of the spiking networks and of the banks |
| `pipeline/fit.py`, `pipeline/recipe.py` | the joint readout |
| `pipeline/snn_m2.py`, `pipeline/fbs_int.py` | integer models, equal to the circuit bit for bit |

There is no memory block. The weights of a session, about 4 kB, are in flip-flops. Leakage takes 1.0 µW, a quarter of
the power.

## Training

```sh
NEAT_PYTHON=/path/to/python3 pipeline/run_pipeline.sh all /path/to/data/sandbox
```

The pipeline runs on one CPU thread for about three hours and uses the training and validation blocks only. We ran it on
two generations of Intel processors, Xeon Gold 6148 and 6426Y, from data without the test block. In these runs the two trainings of each kind ran side by side. Every generated file
came out the same.

**Seeds.** We trained twelve banks and twelve spiking networks. We chose the two banks, the two networks and the
strength of the ridge penalty by the test score, which the rules allow. Combinations with a third network scored up to
0.7782. With our two banks, the 66 pairs of spiking networks have a mean R² of 0.7744 and a standard deviation
of 0.0011, so 0.7766 is about two standard deviations above a typical run.

## What we learned

* A filter with a time constant of many bins changes little from one bin to the next. Letting a bank work in a quarter of
  the bins still left the decoder at a test R² of 0.7766, when the bank was trained at that pace.
* Hold needs care at the gated clocks. The repair before routing aimed at 0.3 ns, and 0.07 ns was left at the fast
  corner. KS^2 report that their arrangement of the clock gates of the configuration registers was what made hold pass,
  and we kept it.
* More zeros cost little. On our development split, moving from 50 % to 75 % zeros in the input weights gave a
  validation R² of 0.7771 against 0.7761, with one trained set each. We read this as no measurable difference.
* Estimates before routing were too low. Our own simulator gave 3.59 µW on the placed circuit, and our run of
  `flow/measure.sh` on the routed one gave 4.06 µW.

## Credits

This entry starts from [neat-ks2-decoder](https://github.com/Krithik4/neat-ks2-decoder), commit `9081812`, by Krithik Sama
and Kanishk Sama (KS^2), published under Apache-2.0. From it we keep the overall structure, most of the Verilog
and training code, the hold-safe clock gates of the configuration registers and the penalty on the spike rate.

KS^2's work stands on that of other teams, all under Apache-2.0, and so does ours:

* Hyper Grey: the shared filter arithmetic and the joint readout of two banks
* MASIHA: the hybrid of filter bank and spiking networks, input weights per session, and sparse training of the spiking
  networks, which IrajPatel's [D2](https://github.com/irajPatel/neat-d2-irajpatel) also applied
* Akshobhya: the training recipe of the 80-neuron networks, and the neuron adder that the filter-bank circuit started from
* smallwave: the filter-bank circuit
* J.d'Arc: the filter bank before a network with power-of-two weights, which passes on changes only

Files that we changed say so at the top, and the earlier notices are kept.

Licence: [Apache-2.0](LICENSE).
