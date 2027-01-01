# Evaluation: IrajPatel: V1: Nahata's memory decoder with a lower-power circuit, bit-exact

Score (mean test R²): **0.7933**. Average power (mean of the sessions): **8.742 µW** (limit 10 µW). Eligible: **yes**.

Layout: 244 865 standard cells with 2.568 mm² of area, on a die of 8.93 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 115.78 ns, hold 0.30 ns. Over all nine corners: setup 112.04 ns (max_ss_100C_1v60), hold 0.03 ns (max_ff_n40C_1v95).

Place and route: run u28 failed after 29 min (a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)); run u28_firm stopped after 522 min (global routing and the repair after it took longer than 8 h); run u20_firm accepted after 311 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 10 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 3 clock pins and 0 pins of memory blocks, of 5257 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 2.841 | 0.750 |
| u_mem_a.u_icg_rp1/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.284 | 0.750 |
| u_mem_a.u_icg_rpu/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.277 | 0.750 |
| u_mem_b.u_icg_rpu/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.178 | 0.750 |
| u_mem_b.u_icg_rp2/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.125 | 0.750 |
| u_mem_b.u_icg_rp1/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.922 | 0.750 |
| u_mem_b.u_icg_core/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.917 | 0.750 |
| u_fb_a.u_icg_wr/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.907 | 0.750 |
| _206776_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.882 | 0.750 |
| _206773_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.882 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8354 | 0.840 | 0.831 | yes | yes | -0.002 | 0.010 |
| indy_20160630_01 | 0.7260 | 0.647 | 0.805 | yes | yes | -0.002 | 0.016 |
| indy_20170131_02 | 0.8184 | 0.822 | 0.815 | yes | yes | 0.000 | 0.038 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 9.770 | 1.090 | 39.079 | 144.4 | 79.8 | yes |
| indy_20160630_01 | 8.269 | 1.091 | 33.077 | 122.7 | 79.6 | yes |
| indy_20170131_02 | 8.187 | 1.091 | 32.749 | 115.3 | 82.0 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 144.4 | 136.8 | 28.87 | 27.37 |
| indy_20160630_01 | 122.7 | 115.0 | 24.54 | 23.00 |
| indy_20170131_02 | 115.3 | 109.3 | 23.06 | 21.85 |

Lint of the Verilog files outside rtl/gen/: FLAG rtl/neat_decoder.v: includes of other files: neat_mem2_config.vh, neat_mem_config.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_fb.v: 307 numeric literals outside index brackets; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_mem.v: includes of other files: neat_mem2_config.vh, neat_mem_config.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent).
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
