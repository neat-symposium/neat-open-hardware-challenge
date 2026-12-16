# Evaluation: J.d'Arc

| | |
|---|---|
| team | J.d'Arc |
| members | Bo Chen |
| design | GamAM-MLP (Delta-Event PoT3) |
| source | https://github.com/bochencs/neat-gamam-pot3, commit `6d2ed863b21c007bbc6e80ac60e2376f36558513` |
| evaluated on | 2026-12-03 with challenge repository `v1.0-2-g480bb44` |
| score (mean test R²) | 0.7447 |
| average power | 6.37 µW |
| cells | 180 754 |
| area of the die | 5.96 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

At the team's request, on 16 December 2026 we replaced the e-mail address in `contact` of `submission.json` with
the team's website. The evaluation does not use this field.

## How this design set the record

On 3 December 2026 J.d'Arc set the first record of a team. GamAM-MLP scores 0.019 above the baseline, the record
before it, at a little more power. It needs 30 % fewer cells and a smaller die.

| | GamAM-MLP | baseline |
|---|---|---|
| score R² | 0.7447 | 0.7259 |
| average power | 6.37 µW | 5.99 µW |
| standard cells | 180 754 | 260 250 |
| area of the die | 5.96 mm² | 7.13 mm² |
| clock cycles per bin in the power window, mean of the sessions | 78 | 35 |
| loaded for each session | 1.9 kB, mostly the input projection | 1.8 kB, the bias row and the read-out |
| network | integers, no recurrent weights | spikes, recurrent weights |

### The network

The decoder has four stages. Only the first and the last belong to a session.

1. **Input projection, per session.** Each event adds one row of weights to 20 channels. The 96 × 20 weights have 6
   bits and come with the configuration image of the session. This stage maps the electrodes of a session onto 20
   common channels.
2. **Filter bank, fixed.** Each channel feeds a chain of leaky integrators, each a shift and an add. Three taps of the
   chain and one slow low-pass give the activity of the channel at four time scales, from about 30 ms to about 1 s: 80
   signals in all. Each stage keeps the remainder of its shift, so that weak signals are not lost to rounding.
3. **Shared network, hardwired.** Two layers, 80 → 96 → 48, with ReLU. The neurons pass integers from 0 to 127. The
   weights take only seven values, 0, ±1, ±2 and ±4, so every product is a shift. The same weights serve the three
   sessions and are hardwired, one small ROM per neuron, as in the baseline.
4. **Read-out, per session.** As in the baseline, three paths per axis with different leaks, and a slow high-pass that
   removes drift. GamAM-MLP adds a direct path from the 80 filter signals.

The network is trained on the three sessions together, with the rounded weights and the integer activations in the
loop. The read-out is then fitted by ridge regression to the exact integer model of the circuit. The training takes
about 5 minutes on one CPU thread. Our retraining gave the same files, bit for bit.

### The circuit

- **Only changes are computed.** The circuit keeps the sums of each layer from one bin to the next. When a signal
  changes, it adds the change, times the weights, to the sums of the next layer. A signal that does not change costs
  nothing. The work per bin follows the activity: one cycle per event, five cycles for the filters, and one cycle per
  signal that changed.
- **Clock gating.** 46 clock gates give each part of the circuit a clock only while it works. Only 4 flip-flops sit on
  the main clock without a gate.
- **No memory block.** The words of a session sit in flip-flops. The leakage is 0.68 µW, a little below that of the
  baseline.

### What made the difference

Both designs load about the same number of bytes for each session, but they spend them differently. The baseline
adapts mainly its output to each session. GamAM-MLP adapts its input: it maps the electrodes of each session onto
common channels, and one shared network does the rest. Its memory of the past sits in fixed filters at four time
scales, not in recurrent weights. And its neurons pass small integers, not spikes.

The team did not report a test of each idea alone, so we cannot say how much each one gave. The gain comes from the
first two sessions. In the third, the score is slightly below that of the baseline.

The price is a little power. The circuit works about twice as many clock cycles per bin as the baseline, and 9 % of
its cells are delay cells that fix hold times. It draws 6 % more power than the baseline.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training uses the training and validation blocks only: our retraining on data without the test block gave the
  same files;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions: every session uses all 20
  channels and all 48 neurons of the read-out;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- the 46 clock gates are real gate cells, and their enables are timed at all nine corners.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
