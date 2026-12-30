# Evaluation: Hyper Grey: Sparse recurrent decoder with event-history correction

Score (mean test R²): **0.7960**. Average power (mean of the sessions): **- µW** (limit 10 µW). Eligible: **no**.

Problems:

- indy_20160622_01: no power measurement
- indy_20160622_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20160630_01: no power measurement
- indy_20160630_01: the output of the routed circuit differs from the RTL output, or was not compared
- indy_20170131_02: no power measurement
- indy_20170131_02: the output of the routed circuit differs from the RTL output, or was not compared
- no accepted layout (neither the declared utilisation nor the 20 % fallback closed)

Layout: - standard cells with - mm² of area, on a die of - mm² at - % utilisation. Hold margin of the timing repair: - ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): setup - ns, hold - ns. Over all nine corners: setup - ns (-), hold - ns (-).

Place and route: run u20 rejected after 1098 min (341257 standard cells, cap 300000).

Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 bins; the zero-image R² is information for the committee):

| session | R² | R² x | R² y | synthesis view = RTL | real time | empty R² | zero-image R² |
|---|---|---|---|---|---|---|---|
| indy_20160622_01 | 0.8397 | 0.845 | 0.835 | yes | yes | -0.002 | 0.111 |
| indy_20160630_01 | 0.7313 | 0.654 | 0.809 | yes | yes | -0.001 | -0.005 |
| indy_20170131_02 | 0.8170 | 0.822 | 0.812 | yes | yes | -0.001 | 0.064 |

Power, on the first 5000 test bins of the routed circuit:

| session | power µW | leakage µW | energy/bin nJ | cycles/bin | latency max µs | routed circuit = RTL |
|---|---|---|---|---|---|---|
| indy_20160622_01 | - | - | - | - | - | no |
| indy_20160630_01 | - | - | - | - | - | no |
| indy_20170131_02 | - | - | - | - | - | no |

Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test block (the synthesis view).

| session | cycles/bin window | cycles/bin block | active µs/bin window | active µs/bin block |
|---|---|---|---|---|
| indy_20160622_01 | - | 241.6 | - | 48.33 |
| indy_20160630_01 | - | 239.2 | - | 47.84 |
| indy_20170131_02 | - | 234.2 | - | 46.84 |

Lint of the Verilog files outside rtl/gen/: FLAG rtl/event_biphasic.sv: includes of other files: event_biphasic_lanes.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/forest_features.sv: includes of other files: forest_features_generated.vh; FLAG rtl/forest_head.sv: includes of other files: forest_parameters.svh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/forest_rom.sv: includes of other files: forest_rom_generated.vh; FLAG rtl/forest_top.sv: includes of other files: hyper_grey_electrodes.vh; FLAG rtl/neat_decoder.v: includes of other files: neat_mem2_config.vh, neat_mem_config.vh, neat_read_masks.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_e5.v: includes of other files: neat_e5_config.vh, neat_mem_four.vh, neat_read_masks.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_e5_rom.v: includes of other files: neat_e5_rom_generated.vh; FLAG rtl/neat_fb.v: 317 numeric literals outside index brackets; includes of other files: neat_fb_masks.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/neat_mem.v: includes of other files: neat_mem_config.vh, neat_mem_four.vh; code that depends on NEAT_SYNTH (check that both branches are equivalent); FLAG rtl/sparse_native_observer.sv: includes of other files: sparse_native_observer_generated.vh.
Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: none.
Our retraining on the sandbox data: indy_20160622_01 different, indy_20160630_01 different, indy_20170131_02 different.
