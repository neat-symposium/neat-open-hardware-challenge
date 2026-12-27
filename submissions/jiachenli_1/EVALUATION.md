# Evaluation: Jiachen Li, UT Austin

| | |
|---|---|
| team | Jiachen Li, UT Austin |
| members | Jiachen Li |
| design | filter-bank network with 4-bit float weights, fixed layers used once per bin |
| source | https://github.com/utjiachenli2001/neat-spike-decoder, commit `6389f0f3ec9f29412f213f8d89c89f359803c311` |
| evaluated on | 2026-12-27 with challenge repository `v1.0-88-g50e7da3` |
| score (mean test R²) | 0.6810 |
| average power | 0.47 µW |
| cells | 37 900 |
| area of the die | 1.73 mm² at 15 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

The first entry of Jiachen Li, UT Austin, submitted on 27 December 2026, is a small filter-bank network whose hidden
layer is fixed in the circuit and works once per bin. It scores 0.6810 at 0.47 µW. The record of doublemlabs' first
entry is 0.7766 at 4.06 µW. This entry draws 88 % less power, but a power record also needs the record's score, and this
entry scores 0.0956 lower. So it sets no record. It draws the least power of all eligible entries so far, 16 % less than
CityU-Optima-Ruoyu's linear decoder, and scores 0.1844 more.

| | Jiachen Li, UT Austin, first entry | doublemlabs, first entry, the record | CityU-Optima-Ruoyu, first entry |
|---|---|---|---|
| score R² | 0.6810 | 0.7766 | 0.4966 |
| average power | 0.47 µW | 4.06 µW | 0.57 µW |
| standard cells | 37 900 | 220 187 | 39 172 |
| area of the die | 1.73 mm² at 15 % utilisation | 8.83 mm² at 20 % utilisation | 0.59 mm² at 50 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 18 | 52 | 18 |
| loaded for each session | 0.4 kB: projection weights and offsets | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs | 0.8 kB: weights and shifts |

### The network

A projection, loaded for each session, maps the 96 channels onto 8 signals with an offset each. Every signal passes
through four leaky integrators, with time constants of about 32, 64, 128 and 512 ms. A hidden layer of 16 units and a
read-out of two outputs follow, the same for the three sessions and built into the circuit. Each weight has a sign
and one of the magnitudes 0, 1, 2, 3, 4, 6, 8 and 12, so a product needs at most two shifted copies of its input.

The pipeline trains the three sessions at once with PyTorch, with the rounding of the circuit in the forward pass. By
the team's account, every setting was chosen on the validation block before the test block was scored. Our retraining
gave the same files, bit for bit, in 53 seconds.

### The circuit

- **One cycle per event.** The channel of an event selects a row of latches, and its eight weights are added to eight
  sums. The tick feeds them to the 32 integrators.
- **Fixed layers without a clock.** The hidden layer and the read-out are plain logic behind the integrators, with
  their weights wired in. Their inputs change only at the tick, so they switch once per bin. At the slow corner the
  result settles within 44 ns, and the circuit gives it one cycle after the tick.
- **Latches for the image.** The 3 104 bits of a session sit in 97 rows of latches. A row of weights is written
  through a clock gate for its block and one of its own. After the load no clock reaches the latches.
- **Kept modules.** The memory blocks and the 18 sums of the fixed layers stay separate modules through the synthesis,
  so that each stays together in the placement.
- **A slow clock.** At 250 kHz, the fullest bin of the test blocks, with 92 events, has its result after 0.75 ms.

### What helped and what it costs

In the team's validation runs, linear decoders on the same leaks reach about 0.54, and the hidden layer takes the score
to 0.695. The price is logic: the 18 sums of the fixed layers are 17 430 of the 30 398 cells after synthesis. The
logic draws 0.26 to 0.29 µW, more than half of the power, and hardly depends on the number of events.

Against CityU-Optima-Ruoyu's linear decoder, the circuit stores half as many bits, in latches instead of flip-flops.
The timing repair added 870 delay cells for hold, against 6 669 there, and the leakage is 0.13 µW against 0.17 µW.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only;
- the trained numbers are in `rtl/gen/` only, the hardwired weights of the fixed layers included, and one circuit
  serves the three sessions. With an image of zeros the output stays zero;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- nothing counts bins or time, and the power window is slightly busier than the whole test block;
- no register or sum can overflow for any input that follows the interface, and the generated constants agree with
  the trained model;
- the layout kept all 106 clock gates and 3 104 latches unchanged. The clock gates are real gate cells, their enables
  are timed at all nine corners, and the power measurement recognises them. The outputs of the fixed layers are timed
  at all nine corners too.

### Where the parts come from

The model of the clock gate for simulation, `rtl/neat_clkgate.v`, and the macro in `rtl/neat_decoder.v` that places
the gate cell come from our baseline. From our starter design the entry takes the leaky integrator, the handshake, the
settings of `pipeline/run_pipeline.sh` that make the training repeatable, and the functions for the read-out fit and
the R² in `pipeline/train.py` and `pipeline/model.py`. Its `generate.py`, `score_model.py` and `check_bitexact.py` in
`pipeline/` are built on the starter's scripts of the same names. The idea of a loaded projection in front of a filter
bank and a fixed network with coarse weights comes from J.d'Arc's GamAM-MLP, without its code. GamAM-MLP is the only
one of these sources with a copyright line in its licence, and no file of this entry derives from it.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
