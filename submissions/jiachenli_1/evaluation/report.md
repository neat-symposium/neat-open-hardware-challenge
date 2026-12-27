# Evaluation: Jiachen Li, UT Austin: filter-bank network with 4-bit float weights, fixed layers used once per bin

Score (mean test R²): **0.6810**. Average power (mean of the sessions): **0.473 µW** (limit 10 µW). Eligible: **yes**.

Layout: 37 900 standard cells with 0.343 mm² of area, on a die of 1.73 mm² at 15 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 0.00 ns, hold 0.56 ns. Over all nine corners: setup 0.00 ns (max_ss_100C_1v60), hold 0.26 ns (max_ff_n40C_1v95).

Place and route: run u15 accepted after 17 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: none. At the typical corner with nominal parasitics, 202 pins of the whole design have a violation.

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.7445 | 0.744 | 0.745 | yes | yes | -0.004 | -0.004 |
| indy_20160630_01 | 0.5791 | 0.505 | 0.653 | yes | yes | -0.003 | -0.003 |
| indy_20170131_02 | 0.7194 | 0.719 | 0.719 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.503 | 0.130 | 2.014 | 22.8 | 4.0 | yes |
| indy_20160630_01 | 0.454 | 0.131 | 1.816 | 16.5 | 4.0 | yes |
| indy_20170131_02 | 0.461 | 0.131 | 1.843 | 13.9 | 4.0 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 22.8 | 21.9 | 91.03 | 87.45 |
| indy_20160630_01 | 16.5 | 15.8 | 66.11 | 63.03 |
| indy_20170131_02 | 13.9 | 13.4 | 55.40 | 53.67 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
