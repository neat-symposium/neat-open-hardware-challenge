# Evaluation: Nahata, UC San Diego: Sparse SNN + event-paced filter bank + two gate-free recurrent networks

Score (mean test R²): **0.7933**. Average power (mean of the sessions): **9.638 µW** (limit 10 µW). Eligible: **yes**.

Layout: 256 872 standard cells with 2.755 mm² of area, on a die of 9.39 mm² at 20 % utilisation. Hold margin of the timing repair: 0.4 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 114.79 ns, hold 0.33 ns. Over all nine corners: setup 109.09 ns (max_ss_100C_1v60), hold 0.07 ns (max_ff_n40C_1v95).

Place and route: run u20 failed after 31 min (a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)); run u20_firm rejected after 344 min (hold slack -0.01405053890782251 ns at max_ff_n40C_1v95); run u20_hold0.4_firm accepted after 358 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 13 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 0 clock pins and 0 pins of memory blocks, of 4723 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.171 | 0.750 |
| u_snn.g_n[91].live.u_icg_n/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.866 | 0.750 |
| u_mem_a.u_icg_d/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.842 | 0.750 |
| _211704_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.793 | 0.750 |
| _216970_/CLK | sky130_fd_sc_hd__dfxtp_2 | max_ss_100C_1v60 | 0.791 | 0.750 |
| _211707_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.791 | 0.750 |
| _211703_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.789 | 0.750 |
| _211702_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.789 | 0.750 |
| _211701_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.789 | 0.750 |
| _216968_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.789 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8354 | 0.840 | 0.831 | yes | yes | -0.002 | -0.002 |
| indy_20160630_01 | 0.7260 | 0.647 | 0.805 | yes | yes | -0.002 | 0.000 |
| indy_20170131_02 | 0.8184 | 0.822 | 0.815 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 10.810 | 1.149 | 43.239 | 168.9 | 94.2 | yes |
| indy_20160630_01 | 9.108 | 1.150 | 36.431 | 144.7 | 94.2 | yes |
| indy_20170131_02 | 8.997 | 1.150 | 35.988 | 135.6 | 94.2 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 168.9 | 160.6 | 33.79 | 32.12 |
| indy_20160630_01 | 144.7 | 135.8 | 28.93 | 27.15 |
| indy_20170131_02 | 135.6 | 128.9 | 27.13 | 25.78 |

Lint of the Verilog files outside rtl/gen/: FLAG rtl/neat_decoder.v: includes of other files: neat_mem2_config.vh, neat_mem_config.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_mem.v: includes of other files: neat_mem_config.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent).
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
