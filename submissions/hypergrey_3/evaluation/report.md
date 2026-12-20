# Evaluation: Hyper Grey: Three-bank directional readout

Score (mean test R²): **0.7748**. Average power (mean of the sessions): **- µW** (limit 10 µW). Eligible: **no**.

Problems:

- indy_20160622_01: no power measurement
- indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20160630_01: no power measurement
- indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20170131_02: no power measurement
- indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared
- no accepted layout (neither the declared utilisation nor the 20 % fallback closed)

Layout: - standard cells with - mm² of area, on a die of - mm² at - % utilisation. Hold margin of the timing repair: - ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup - ns, hold - ns. Over all nine corners: setup - ns (-), hold - ns (-).

Place and route: run u20 rejected after 490 min (hold slack -0.4958034123593805 ns at max_ff_n40C_1v95; hold slack -0.10943424254310358 ns at max_ss_100C_1v60; hold slack -0.438769477614517 ns at max_tt_025C_1v80; hold slack -0.17255330985803688 ns at min_ff_n40C_1v95; hold slack -0.05926770353358463 ns at min_tt_025C_1v80; hold slack -0.28854253136851976 ns at nom_ff_n40C_1v95; hold slack -0.18810420420377078 ns at nom_tt_025C_1v80; hold slack -0.18810419888382057 ns at nom_tt_025C_1v80); run u20_hold0.4 rejected after 429 min (hold slack -0.07702860789464072 ns at max_ff_n40C_1v95); run u20_hold0.5 rejected after 472 min (hold slack -0.5164673279673292 ns at max_ff_n40C_1v95; hold slack -0.30500625111091695 ns at max_tt_025C_1v80; hold slack -0.03538591742005478 ns at min_ff_n40C_1v95; hold slack -0.22078384190246048 ns at nom_ff_n40C_1v95).

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8289 | 0.836 | 0.822 | yes | yes | -0.001 | -0.002 |
| indy_20160630_01 | 0.6930 | 0.603 | 0.783 | yes | yes | -0.002 | 0.000 |
| indy_20170131_02 | 0.8025 | 0.814 | 0.791 | yes | yes | 0.001 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | - | - | - | - | - | no |
| indy_20160630_01 | - | - | - | - | - | no |
| indy_20170131_02 | - | - | - | - | - | no |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | - | 57.1 | - | 11.43 |
| indy_20160630_01 | - | 46.3 | - | 9.27 |
| indy_20170131_02 | - | 46.3 | - | 9.26 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
