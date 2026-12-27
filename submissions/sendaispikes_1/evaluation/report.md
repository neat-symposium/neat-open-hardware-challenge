# Evaluation: SendaiSpikes: sparse recurrent SNN 96-240-2, energy-priced spikes, one clock per group

Score (mean test R²): **0.7360**. Average power (mean of the sessions): **2.696 µW** (limit 10 µW). Eligible: **yes**.

Layout: 121 211 standard cells with 1.110 mm² of area, on a die of 4.17 mm² at 20 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 118.40 ns, hold 0.57 ns. Over all nine corners: setup 116.76 ns (max_ss_100C_1v60), hold 0.16 ns (max_ff_n40C_1v95).

Place and route: run u20 accepted after 61 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 1 clock pin and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 1 clock pin and 0 pins of memory blocks, of 1070 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 1.528 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.7794 | 0.778 | 0.781 | yes | yes | 0.000 | -0.002 |
| indy_20160630_01 | 0.6606 | 0.571 | 0.750 | yes | yes | -0.015 | 0.000 |
| indy_20170131_02 | 0.7679 | 0.774 | 0.762 | yes | yes | -0.004 | 0.000 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 3.154 | 0.446 | 12.615 | 39.0 | 12.2 | yes |
| indy_20160630_01 | 2.449 | 0.449 | 9.798 | 28.5 | 10.0 | yes |
| indy_20170131_02 | 2.486 | 0.446 | 9.942 | 29.4 | 10.8 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 39.0 | 35.9 | 7.80 | 7.19 |
| indy_20160630_01 | 28.5 | 27.5 | 5.70 | 5.50 |
| indy_20170131_02 | 29.4 | 27.7 | 5.88 | 5.54 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
