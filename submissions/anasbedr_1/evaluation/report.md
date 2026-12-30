# Evaluation: AnasBedr: TwinTrace - fast and delayed spike projections with integer calibration

Score (mean test R²): **0.4724**. Average power (mean of the sessions): **1.232 µW** (limit 10 µW). Eligible: **yes**.

Layout: 18 420 standard cells with 0.204 mm² of area, on a die of 0.31 mm² at 50 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 1199.36 ns, hold 0.57 ns. Over all nine corners: setup 1198.91 ns (max_ss_100C_1v60), hold 0.28 ns (min_ff_n40C_1v95).

Place and route: run u50 accepted after 6 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: none. At the typical corner with nominal parasitics, 137 pins of the whole design have a violation.

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.5474 | 0.583 | 0.512 | yes | yes | -0.012 | -0.012 |
| indy_20160630_01 | 0.3301 | 0.274 | 0.386 | yes | yes | -0.628 | -0.628 |
| indy_20170131_02 | 0.5397 | 0.521 | 0.558 | yes | yes | -0.020 | -0.020 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 1.574 | 0.081 | 6.294 | 22.8 | 2.0 | yes |
| indy_20160630_01 | 1.151 | 0.082 | 4.605 | 16.5 | 2.0 | yes |
| indy_20170131_02 | 0.973 | 0.082 | 3.890 | 13.9 | 2.0 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 22.8 | 21.9 | 45.52 | 43.73 |
| indy_20160630_01 | 16.5 | 15.8 | 33.05 | 31.52 |
| indy_20170131_02 | 13.9 | 13.4 | 27.70 | 26.84 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
