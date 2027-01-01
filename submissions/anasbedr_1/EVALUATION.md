# Evaluation: AnasBedr

| | |
|---|---|
| team | AnasBedr |
| design | TwinTrace - fast and delayed spike projections with integer calibration |
| source | https://github.com/AnasBedr/TwinTrace-NEAT, commit `61e542777aae61326b27f9f8506f8ee44720fe5c` |
| evaluated on | 2026-12-30 with challenge repository `v1.0-104-g9516e79` |
| score (mean test R²) | 0.4724 |
| average power | 1.23 µW |
| cells | 18 420 |
| area of the die | 0.31 mm² at 50 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

The first entry of AnasBedr, submitted on 29 December 2026, is a linear decoder. It extends our starter design with a
second, delayed response for every channel. It scores 0.4724 at 1.23 µW. The record in the order of arrival, the
first entry of salman\_rks, is 0.8058 at 7.37 µW. This entry draws 83 % less power, but a power record also needs the
record's score, and this entry scores 0.3334 lower. So it sets no record. Its circuit is the smallest of all eligible
entries so far.

| | AnasBedr, first entry | our starter design, which it builds on | salman\_rks, first entry, the record |
|---|---|---|---|
| score R² | 0.4724 | 0.4081 | 0.8058 |
| average power | 1.23 µW | 0.59 µW | 7.37 µW |
| standard cells | 18 420 | 7 963 | 102 388 |
| area of the die | 0.31 mm² at 50 % utilisation | 0.14 mm² at 50 % utilisation | 3.24 mm² at 30 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 18 | 18 | 203 |
| loaded for each session | 0.4 kB: two weights per channel and axis | 0.2 kB: one weight per channel and axis | 2.6 kB: loaded part of the input weights, read-outs, means of the filters, pace |

### The network

Each channel has two signed weights of 8 bits per axis. The first feeds a leaky integrator with a memory of about 32
bins, as in the starter design. The second feeds two such integrators in a row, and the second of these takes the value
of the first from the bin before. So this path adds nothing in the bin of a spike, and its response peaks about 125 ms
later. Each axis adds the two paths. The decoder is thus a ridge regression on the spikes of the 96 channels, filtered
in two ways, and the two weights of a channel may have opposite signs.

The pipeline fits the regression on the training block, in closed form with NumPy on one thread. On the validation
block it chooses the strength of the ridge for each axis, a clipping range for the rounding to 8 bits, and the two
leaks, which are one choice for the three sessions. The read-out constants are fitted on the integer outputs of the
training block. Our retraining gave the same files, bit for bit, in under a minute, and the score that the team
reported.

### The circuit

- **One cycle per event.** The channel of an event selects one of 96 words of 32 bits in flip-flops, and its four
  weights are added to four sums. The tick updates the six integrators with a shift, a subtraction and an addition
  each. The result is on the outputs one cycle later.
- **No clock gate.** The 3 072 flip-flops of the weights get the clock in every cycle in which it runs, as in the
  starter design.
- **A slow clock.** At 500 kHz, the fullest bin of the test blocks, with 92 events, has its result after 0.37 ms.

### What helped and what it costs

Against the starter design, the score rises from 0.4081 to 0.4724 with the same leaks. New are the second path, a
ridge strength chosen for each axis, and three clipping ranges for the rounding. The team reports no test of each
change alone, and we made none.

The price is power. The circuit holds twice as many weights as the starter design and clocks all of them in every
working cycle, so it draws about twice as much: 1.23 µW against 0.59 µW. In the session indy_20160630_01, the
flip-flops and the root clock tree draw 0.98 µW of 1.15 µW. The leakage is 0.08 µW. The timing repair added 3 432
delay cells for hold, 19 % of all cells, which draw 0.02 µW.

CityU-Optima-Ruoyu's first entry, also a linear decoder, holds four times as many weights as the starter design behind a
clock gate, and scores 0.4966 at 0.57 µW.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions with the same two leaks. With
  an image of zeros the output stays zero;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- the power window is not quieter than the rest of the test block. It is slightly busier, and nothing in the circuit
  counts bins or time;
- no register or sum can overflow for any input that follows the interface. The sums of a bin stay below 2^14 in
  magnitude and the integrators below 2^24, in registers of 15 and 32 bits.

### Where the parts come from

The entry builds on our starter design. `rtl/neat_decoder.v` is the starter's circuit with the second weights and the
delayed path added, and its first line names the starter. `pipeline/decoder.py` is new code that follows the recipe of
the starter's `pipeline/train.py`, `linear.py` and `generate.py`: a ridge fit on leaky-integrated spikes, one leak for
the three sessions chosen on the validation block, the rounding to 8 bits, the read-out constants fitted to the integer
model, and the format of the image. `pipeline/run.sh` takes the starter's settings that make the training repeatable.
The licence file is the starter's Apache-2.0 text, which has no copyright line. We found no file that comes from
another entry.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
