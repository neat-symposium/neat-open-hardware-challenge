# Evaluation: IrajPatel: D2: Hyper Grey 3's three-bank decoder trained with sparse connections

Score (mean test R²): **0.7702**. Average power (mean of the sessions): **7.274 µW** (limit 10 µW). Eligible: **yes**.

Layout: 265 994 standard cells with 2.981 mm² of area, on a die of 10.35 mm² at 20 % utilisation. Hold margin of the timing repair: 0.4 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.15 ns, hold 0.43 ns. Over all nine corners: setup 114.41 ns (max_ss_100C_1v60), hold 0.07 ns (max_ff_n40C_1v95).

Place and route: run u20 rejected after 310 min (hold slack -0.7021441404814083 ns at max_ff_n40C_1v95; hold slack -0.6395000265898422 ns at max_tt_025C_1v80; hold slack -0.13058221540347892 ns at min_ff_n40C_1v95; hold slack -0.31047432170644834 ns at nom_ff_n40C_1v95; hold slack -0.1567301888189658 ns at nom_tt_025C_1v80; hold slack -0.15673018438633335 ns at nom_tt_025C_1v80); run u20_hold0.4 accepted after 365 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 5 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 2 clock pins and 0 pins of memory blocks, of 5059 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.747 | 0.750 |
| u_fb_b.u_icg_u/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.349 | 0.750 |
| u_fb_b.u_icg_p3/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.879 | 0.750 |
| _188567_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 0.761 | 0.750 |
| _182783_/CLK | sky130_fd_sc_hd__dfxtp_4 | max_ss_100C_1v60 | 0.761 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8255 | 0.833 | 0.818 | yes | yes | -0.002 | -0.002 |
| indy_20160630_01 | 0.6904 | 0.601 | 0.779 | yes | yes | 0.000 | 0.000 |
| indy_20170131_02 | 0.7947 | 0.807 | 0.782 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 8.331 | 1.215 | 33.324 | 60.5 | 16.8 | yes |
| indy_20160630_01 | 6.677 | 1.208 | 26.708 | 47.8 | 16.6 | yes |
| indy_20170131_02 | 6.813 | 1.214 | 27.253 | 47.7 | 17.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 60.5 | 57.1 | 12.10 | 11.42 |
| indy_20160630_01 | 47.8 | 46.1 | 9.55 | 9.22 |
| indy_20170131_02 | 47.7 | 46.1 | 9.54 | 9.21 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
