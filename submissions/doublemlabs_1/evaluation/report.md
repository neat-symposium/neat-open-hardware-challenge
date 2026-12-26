# Evaluation: doublemlabs: Activity-paced hybrid: 2x80 sparse SNN + two event-counting filter banks

Score (mean test R²): **0.7766**. Average power (mean of the sessions): **4.058 µW** (limit 10 µW). Eligible: **yes**.

Layout: 220 187 standard cells with 2.489 mm² of area, on a die of 8.83 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.33 ns, hold 0.32 ns. Over all nine corners: setup 114.62 ns (max_ss_100C_1v60), hold 0.08 ns (max_ff_n40C_1v95).

Place and route: run u20 failed after 33 min (a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)); run u20_firm accepted after 216 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 10 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 7 clock pins and 0 pins of memory blocks, of 2296 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| _153865_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.654 | 0.750 |
| _153860_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.647 | 0.750 |
| _158224_/CLK | sky130_fd_sc_hd__dfxtp_2 | max_ss_100C_1v60 | 1.647 | 0.750 |
| _153862_/CLK | sky130_fd_sc_hd__dfxtp_2 | max_ss_100C_1v60 | 1.647 | 0.750 |
| _153866_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.647 | 0.750 |
| _153861_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.646 | 0.750 |
| _158228_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.646 | 0.750 |
| clk | port | max_ss_100C_1v60 | 1.251 | 0.750 |
| u_fb_b.u_icg_core/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.787 | 0.750 |
| u_fb_a.u_icg_core/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.786 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8326 | 0.838 | 0.827 | yes | yes | -0.003 | -0.002 |
| indy_20160630_01 | 0.6986 | 0.616 | 0.781 | yes | yes | -0.002 | 0.000 |
| indy_20170131_02 | 0.7987 | 0.805 | 0.793 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 4.676 | 1.004 | 18.704 | 60.6 | 22.6 | yes |
| indy_20160630_01 | 3.778 | 1.003 | 15.112 | 49.0 | 21.6 | yes |
| indy_20170131_02 | 3.720 | 1.006 | 14.882 | 46.6 | 22.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 60.6 | 57.1 | 12.12 | 11.41 |
| indy_20160630_01 | 49.0 | 46.5 | 9.79 | 9.30 |
| indy_20170131_02 | 46.6 | 44.4 | 9.33 | 8.89 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
