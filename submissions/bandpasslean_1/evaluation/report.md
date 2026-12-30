# Evaluation: BANDPASS\_LEAN: Lean Bandpass + 2x80-Neuron LIF (20/80/40, DB 2-2-1-1)

Score (mean test R²): **0.7628**. Average power (mean of the sessions): **4.622 µW** (limit 10 µW). Eligible: **yes**.

Layout: 220 843 standard cells with 2.033 mm² of area, on a die of 7.13 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.60 ns, hold 0.44 ns. Over all nine corners: setup 114.97 ns (max_ss_100C_1v60), hold 0.17 ns (max_ff_n40C_1v95).

Place and route: run u20 accepted after 122 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 1 clock pin and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 0 clock pins and 0 pins of memory blocks, of 1741 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 0.962 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8191 | 0.827 | 0.812 | yes | yes | -0.002 | -0.002 |
| indy_20160630_01 | 0.6831 | 0.602 | 0.764 | yes | yes | -0.002 | 0.000 |
| indy_20170131_02 | 0.7862 | 0.798 | 0.774 | yes | yes | 0.001 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 5.288 | 0.804 | 21.152 | 64.3 | 16.8 | yes |
| indy_20160630_01 | 4.315 | 0.804 | 17.260 | 54.8 | 18.8 | yes |
| indy_20170131_02 | 4.262 | 0.803 | 17.050 | 50.5 | 16.2 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 64.3 | 62.2 | 12.86 | 12.44 |
| indy_20160630_01 | 54.8 | 52.2 | 10.96 | 10.44 |
| indy_20170131_02 | 50.5 | 47.8 | 10.10 | 9.55 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
