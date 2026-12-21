# Evaluation: CityU-Optima-Ruoyu

| | |
|---|---|
| team | CityU-Optima-Ruoyu |
| design | MTL: 4-timescale linear filter-bank decoder, multiplier-free |
| source | https://github.com/THUROI0787/neat-mtl-decoder, commit `28a37de14044444f48bea00814000383f4230681` |
| evaluated on | 2026-12-21 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.4966 |
| average power | 0.57 µW |
| cells | 39 172 |
| area of the die | 0.59 mm² at 50 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

CityU-Optima-Ruoyu's first entry, submitted on 21 December 2026, is a linear decoder. It extends our starter design
from one leaky integrator per axis to four, and it gates the clock of its stored weights. It scores 0.4966, below the
baseline and the record, so it sets no record. It draws the least power of all eligible entries so far, and its die
is the smallest.

| | MTL | baseline | hybrid of MASIHA, the record |
|---|---|---|---|
| score R² | 0.4966 | 0.7259 | 0.7625 |
| average power | 0.57 µW | 5.99 µW | 5.20 µW |
| standard cells | 39 172 | 260 250 | 243 892 |
| area of the die | 0.59 mm² at 50 % utilisation | 7.13 mm² at 20 % utilisation | 7.88 mm² at 20 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 18 | 35 | 53 |
| loaded for each session | 0.8 kB: weights and shifts | 1.8 kB, the bias row and the read-out | 2.6 kB: input weights, bias row, read-outs |
| network | linear, no hidden layer | spikes, recurrent weights | spikes and integers, recurrent weights |

### The network

Each channel has four weights of 8 bits per axis, one for each of four leaky integrators. The integrators forget with
time constants of about 16, 64, 256 and 1024 ms. Each axis adds its four integrators, each scaled by a power of two
loaded for the session. Everything is linear, so the decoder is a ridge regression on the spikes of the 96
channels, filtered at four time scales.

The pipeline fits it in closed form with NumPy, on one thread and in under a minute. It chooses the strength of the
ridge on the validation block, then fits again on the training and validation blocks together. It rounds the weights
to 8 bits, with one power-of-two scale per time scale and axis. The read-out constants are fitted on the outputs of
the exact integer model.

### The circuit

- **No multipliers.** Each event adds the eight weights of its channel to eight sums in one clock cycle. The tick
  updates the eight integrators with one shift, one subtraction and one addition each. The outputs are shifts and
  additions.
- **Weights behind a clock gate.** The 6 176 flip-flops that hold the parameters of a session get a clock only while
  the image is loaded. While the circuit decodes, they and the 980 buffers of their clock tree never switch.
- **Little clock.** The clock runs two cycles per event and six more per bin, 18 per bin on average. The output comes
  one cycle after the tick.

### What helped and what it costs

Against the starter design, the score rises from 0.408 to 0.4966. By the team's count, about 0.03 of this comes from
fitting on the training and validation blocks together. The team chose that step by its test score, as the rules
allow for every team.

The clock gate pays for the larger circuit. In the starter design, the clock of the weights takes 86 % of the power.
Here the circuit stores four times as many parameters and draws 0.57 µW, slightly less than the starter's 0.59 µW. In
the session indy_20160630_01, the flip-flops and the clock tree before the gate draw 0.16 µW, against 0.48 µW. The
logic and the buffers, which include the multiplexers that pick the weights of each event, draw 0.32 µW, against
0.07 µW.

The price is leakage: 0.17 µW, 29 % of the power, about four times that of the starter design. The timing repair
added 6 669 delay cells for hold, 17 % of all cells, 6 159 of them on the loops that keep the stored bits. In that
session they draw 0.04 µW, mostly leakage.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only. Our retraining on data without the test
  block gave the same files, bit for bit, and the score that the team reported;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  output stays zero;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- the power window is not quieter than the rest of the test block. It is slightly busier, and nothing in the circuit
  counts bins or time;
- no sum can overflow for any input that follows the interface and any image that the pipeline can make. On the test
  data, our own model of the arithmetic gives the outputs of the circuit on every bin;
- the clock gate is a real gate cell, its enable is timed at all nine corners, and the power measurement recognises
  it.

### Where the parts come from

The entry builds on our starter design. `pipeline/run_pipeline.sh` is the starter's file without change. The other
files of `pipeline/` and `rtl/neat_decoder.v` are the starter's, rewritten for four time scales. The model of the
clock gate for simulation, `rtl/neat_clkgate.v`, comes without change from MASIHA's first entry, and it is our
baseline's own file.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
