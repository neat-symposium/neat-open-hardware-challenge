# Evaluation: Mingyu Jeong: Sparse QAT hybrid SNN and dual PoT filter bank

Score (mean test R²): **0.7699**. Average power (mean of the sessions): **8.127 µW** (limit 10 µW). Eligible: **yes**.

Layout: 284 741 standard cells with 3.128 mm² of area, on a die of 11.04 mm² at 20 % utilisation. Hold margin of the timing repair: 0.4 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.50 ns, hold 0.26 ns. Over all nine corners: setup 114.98 ns (max_ss_100C_1v60), hold 0.04 ns (max_ff_n40C_1v95).

Place and route: run u20 rejected after 225 min (hold slack -0.06411227286085275 ns at max_ff_n40C_1v95; hold slack -0.033369308261092044 ns at nom_ff_n40C_1v95); run u20_hold0.4 accepted after 217 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 3 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 1 clock pin and 0 pins of memory blocks, of 9468 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 2.170 | 0.750 |
| u_fb_b.u_icg_u/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 1.194 | 0.750 |
| u_fb_a.u_icg_u/CLK | sky130_fd_sc_hd__dlclkp_1 | max_ss_100C_1v60 | 0.946 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8291 | 0.837 | 0.821 | yes | yes | -0.002 | -0.002 |
| indy_20160630_01 | 0.6849 | 0.596 | 0.774 | yes | yes | 0.000 | 0.000 |
| indy_20170131_02 | 0.7956 | 0.805 | 0.787 | yes | yes | 0.001 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 9.353 | 1.283 | 37.411 | 62.8 | 18.4 | yes |
| indy_20160630_01 | 7.427 | 1.281 | 29.708 | 50.5 | 20.8 | yes |
| indy_20170131_02 | 7.602 | 1.283 | 30.407 | 50.8 | 18.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 62.8 | 59.3 | 12.55 | 11.86 |
| indy_20160630_01 | 50.5 | 48.4 | 10.11 | 9.69 |
| indy_20170131_02 | 50.8 | 48.8 | 10.17 | 9.75 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
