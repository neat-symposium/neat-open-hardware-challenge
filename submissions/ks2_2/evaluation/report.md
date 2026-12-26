# Evaluation: KS^2: Two-bank hybrid, hold-safe clock gating: 3x80 SNN + two 20-wide filter banks

Score (mean test R²): **0.7756**. Average power (mean of the sessions): **7.476 µW** (limit 10 µW). Eligible: **yes**.

Layout: 262 971 standard cells with 2.911 mm² of area, on a die of 10.34 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.21 ns, hold 0.30 ns. Over all nine corners: setup 114.39 ns (max_ss_100C_1v60), hold 0.07 ns (max_ff_n40C_1v95).

Place and route: run u20 failed after 40 min (a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)); run u20_firm accepted after 213 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 8 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 0 clock pins and 0 pins of memory blocks, of 11329 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.165 | 0.750 |
| _176705_/CLK | sky130_fd_sc_hd__dfxtp_4 | max_ss_100C_1v60 | 0.797 | 0.750 |
| _176708_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.794 | 0.750 |
| _181917_/CLK | sky130_fd_sc_hd__dfxtp_2 | max_ss_100C_1v60 | 0.793 | 0.750 |
| _181921_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.792 | 0.750 |
| _181914_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.792 | 0.750 |
| _176704_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.792 | 0.750 |
| u_fb_b.u_icg_p3/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.756 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8283 | 0.834 | 0.822 | yes | yes | -0.003 | -0.002 |
| indy_20160630_01 | 0.6984 | 0.610 | 0.786 | yes | yes | -0.003 | 0.000 |
| indy_20170131_02 | 0.8001 | 0.807 | 0.793 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 8.643 | 1.185 | 34.573 | 59.9 | 17.2 | yes |
| indy_20160630_01 | 6.896 | 1.184 | 27.582 | 48.0 | 15.4 | yes |
| indy_20170131_02 | 6.891 | 1.187 | 27.563 | 47.6 | 15.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 59.9 | 56.9 | 11.97 | 11.38 |
| indy_20160630_01 | 48.0 | 46.3 | 9.60 | 9.25 |
| indy_20170131_02 | 47.6 | 46.1 | 9.52 | 9.22 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
