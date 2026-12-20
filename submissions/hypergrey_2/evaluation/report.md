# Evaluation: Hyper Grey: Three-bank temporal covariance

Score (mean test R²): **0.7751**. Average power (mean of the sessions): **- µW** (limit 10 µW). Eligible: **no**.

Problems:

- indy_20160622_01: no power measurement
- indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20160630_01: no power measurement
- indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20170131_02: no power measurement
- indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared
- no accepted layout (neither the declared utilisation nor the 20 % fallback closed)

Layout: - standard cells with - mm² of area, on a die of - mm² at - % utilisation. Hold margin of the timing repair: - ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup - ns, hold - ns. Over all nine corners: setup - ns (-), hold - ns (-).

Place and route: run u20 stopped after 571 min (global routing and the repair after it took longer than 8 h).

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8274 | 0.833 | 0.822 | yes | yes | -0.001 | -0.002 |
| indy_20160630_01 | 0.6945 | 0.605 | 0.784 | yes | yes | -0.006 | 0.000 |
| indy_20170131_02 | 0.8035 | 0.816 | 0.791 | yes | yes | 0.000 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | - | - | - | - | - | no |
| indy_20160630_01 | - | - | - | - | - | no |
| indy_20170131_02 | - | - | - | - | - | no |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | - | 61.8 | - | 12.37 |
| indy_20160630_01 | - | 49.0 | - | 9.81 |
| indy_20170131_02 | - | 50.8 | - | 10.17 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
