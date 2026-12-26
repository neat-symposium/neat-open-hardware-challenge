# Evaluation: Hyper Grey: HYPER GREYY

Score (mean test R²): **0.7748**. Average power (mean of the sessions): **8.509 µW** (limit 10 µW). Eligible: **yes**.

Layout: 278 067 standard cells with 3.049 mm² of area, on a die of 10.67 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 117.27 ns, hold 0.32 ns. Over all nine corners: setup 114.52 ns (max_ss_100C_1v60), hold 0.12 ns (max_ff_n40C_1v95).

Place and route: run u20 accepted after 344 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 17 clock pins and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 14 clock pins and 0 pins of memory blocks, of 14462 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.847 | 0.750 |
| _182255_/CLK | sky130_fd_sc_hd__dfxtp_4 | max_ss_100C_1v60 | 1.471 | 0.750 |
| _182257_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.454 | 0.750 |
| _187999_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.453 | 0.750 |
| _188001_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.452 | 0.750 |
| _182254_/CLK | sky130_fd_sc_hd__dfxtp_4 | max_ss_100C_1v60 | 1.451 | 0.750 |
| _187997_/CLK | sky130_fd_sc_hd__dfxtp_2 | max_ss_100C_1v60 | 1.451 | 0.750 |
| _182258_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.381 | 0.750 |
| _187998_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.270 | 0.750 |
| _182256_/CLK | sky130_fd_sc_hd__dfxtp_1 | max_ss_100C_1v60 | 1.270 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8289 | 0.836 | 0.822 | yes | yes | -0.001 | -0.002 |
| indy_20160630_01 | 0.6930 | 0.603 | 0.783 | yes | yes | -0.002 | 0.000 |
| indy_20170131_02 | 0.8025 | 0.814 | 0.791 | yes | yes | 0.001 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 9.911 | 1.249 | 39.643 | 60.2 | 17.2 | yes |
| indy_20160630_01 | 7.770 | 1.246 | 31.081 | 48.1 | 15.4 | yes |
| indy_20170131_02 | 7.845 | 1.252 | 31.380 | 47.9 | 15.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 60.2 | 57.1 | 12.04 | 11.43 |
| indy_20160630_01 | 48.1 | 46.3 | 9.61 | 9.27 |
| indy_20170131_02 | 47.9 | 46.3 | 9.59 | 9.26 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
