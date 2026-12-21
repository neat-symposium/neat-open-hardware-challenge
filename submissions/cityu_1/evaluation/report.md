# Evaluation: CityU-Optima-Ruoyu: MTL: 4-timescale linear filter-bank decoder, multiplier-free

Score (mean test R²): **0.4966**. Average power (mean of the sessions): **0.566 µW** (limit 10 µW). Eligible: **yes**.

Layout: 39 172 standard cells with 0.406 mm² of area, on a die of 0.59 mm² at 50 % utilisation. Hold margin of the timing repair: 0.3 ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup 119.36 ns, hold 0.59 ns. Over all nine corners: setup 118.92 ns (max_ss_100C_1v60), hold 0.29 ns (min_ff_n40C_1v95).

Place and route: run u50 accepted after 14 min.

Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine corners. They are reported and do not reject a layout. Found: 1 clock pin and 0 pins of memory blocks with a violation at one corner or more. At the typical corner with nominal parasitics: 0 clock pins and 0 pins of memory blocks, of 236 pins with a violation in the whole design. The worst, each at its worst corner:

| pin | cell | corner | slew ns | limit ns |
|---|---|---|---|---|
| clk | port | max_ss_100C_1v60 | 0.831 | 0.750 |

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.5915 | 0.621 | 0.562 | yes | yes | -0.001 | -0.001 |
| indy_20160630_01 | 0.3440 | 0.286 | 0.402 | yes | yes | -0.892 | -0.892 |
| indy_20170131_02 | 0.5544 | 0.547 | 0.561 | yes | yes | -0.036 | -0.036 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.709 | 0.164 | 2.837 | 22.8 | 0.2 | yes |
| indy_20160630_01 | 0.529 | 0.166 | 2.115 | 16.5 | 0.2 | yes |
| indy_20170131_02 | 0.459 | 0.165 | 1.835 | 13.9 | 0.2 | yes |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | 22.8 | 21.9 | 4.55 | 4.37 |
| indy_20160630_01 | 16.5 | 15.8 | 3.31 | 3.15 |
| indy_20170131_02 | 13.9 | 13.4 | 2.77 | 2.68 |

Lint of the Verilog files outside rtl/gen/: nothing to inspect.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 identical, indy_20160630_01 identical, indy_20170131_02 identical.
