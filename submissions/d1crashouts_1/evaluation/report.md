# Evaluation: D1 crashouts: Lean hybrid: 2x80 recurrent SNN + one 20-wide filter bank (KS2, low power)

Score (mean test R²): **0.7694**. Average power (mean of the sessions): **4.190 µW** (limit 10 µW). Eligible: **yes**.

Layout: 147 833 standard cells with 1.629 mm² of area, on a die of 5.85 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 118.11 ns, hold 0.55 ns. Over all nine corners: setup 116.29 ns (max_ss_100C_1v60), hold 0.24 ns (max_ff_n40C_1v95).

Place and route: run u20 failed after 20 min (a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)); run u20_firm accepted after 125 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 1 clock pin and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 0 clock pins and 0 pins of memory blocks, of 6396 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.037 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8243 | 0.833 | 0.816 | yes | yes | -0.003 | -0.002 |
| indy_20160630_01 | 0.6916 | 0.603 | 0.780 | yes | yes | -0.001 | 0.000 |
| indy_20170131_02 | 0.7922 | 0.797 | 0.788 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 4.857 | 0.664 | 19.430 | 55.8 | 16.4 | yes |
| indy_20160630_01 | 3.870 | 0.663 | 15.481 | 44.9 | 15.4 | yes |
| indy_20170131_02 | 3.842 | 0.665 | 15.366 | 43.4 | 14.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 55.8 | 53.3 | 11.16 | 10.65 |
| indy_20160630_01 | 44.9 | 43.1 | 8.98 | 8.62 |
| indy_20170131_02 | 43.4 | 42.2 | 8.68 | 8.45 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
