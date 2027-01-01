# Evaluation: salman\_rks: Filter bank and one engine for a small ReLU network with a gated recurrent part

Score (mean test R²): **0.8058**. Average power (mean of the sessions): **7.373 µW** (limit 10 µW). Eligible: **yes**.

Layout: 102 388 standard cells with 1.057 mm² of area, on a die of 3.24 mm² at 30 % utilisation. Hold margin of the timing repair: 0.4 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 46.27 ns, hold 0.58 ns. Over all nine corners: setup 32.25 ns (max_ss_100C_1v60), hold 0.22 ns (max_ff_n40C_1v95).

Place and route: run u30 rejected after 183 min (hold slack -0.07695888588672238 ns at max_ff_n40C_1v95; hold slack -0.005925926583835885 ns at max_tt_025C_1v80); run u30_hold0.4 accepted after 217 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 91 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 40 clock pins and 0 pins of memory blocks, of 3780 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| _102096_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102095_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102094_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102092_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102093_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102091_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102090_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102088_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.798 | 0.750 |
| _102089_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.797 | 0.750 |
| _102087_/CLK | sky130_fd_sc_hd__dfrtp_1 | max_ss_100C_1v60 | 2.797 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8514 | 0.860 | 0.842 | yes | yes | -0.005 | 0.034 |
| indy_20160630_01 | 0.7375 | 0.664 | 0.811 | yes | yes | -0.007 | -0.095 |
| indy_20170131_02 | 0.8286 | 0.838 | 0.819 | yes | yes | -0.014 | -0.197 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 7.133 | 0.491 | 28.531 | 188.5 | 131.6 | yes |
| indy_20160630_01 | 7.274 | 0.491 | 29.095 | 203.4 | 131.6 | yes |
| indy_20170131_02 | 7.712 | 0.490 | 30.848 | 216.6 | 131.6 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 188.5 | 179.6 | 37.71 | 35.92 |
| indy_20160630_01 | 203.4 | 192.6 | 40.69 | 38.51 |
| indy_20170131_02 | 216.6 | 207.4 | 43.32 | 41.48 |

Lint of the Verilog files outside rtl/gen/: FLAG rtl/fbn.v: 460 numeric literals outside index brackets; hierarchical references: g_wc.ck_w; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_decoder.v: includes of other files: neat_rows.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent).
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
