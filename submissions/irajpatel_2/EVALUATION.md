# Evaluation: IrajPatel

| | |
|---|---|
| team | IrajPatel |
| design | V1: Nahata's memory decoder with a lower-power circuit, bit-exact |
| source | https://github.com/irajPatel/neat-v1-lowpower-memory-decoder, commit `64d442cb43ccf64dfac3a585f5433f59ecbd21da` |
| evaluated on | 2027-01-01 with challenge repository `v1.0-104-g9516e79` |
| score (mean test R²) | 0.7933 |
| average power | 8.74 µW |
| cells | 244 865 |
| area of the die | 8.93 mm² at 20 % utilisation |
| eligible | yes |
| regeneration | the regenerated files differed from the submitted ones; the submitted files were evaluated with the regenerated rtl/gen/ and read-out constants, which are the ones in this folder |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

The second entry of IrajPatel, submitted on 29 December 2026, keeps the networks, the training and the read-out of
the first entry of Nahata, UC San Diego, and rebuilds its circuit. It decodes exactly as that entry does, with the same
score of 0.7933, at 8.74 µW instead of 9.64 µW, 9.3 % less. A power record over Nahata's entry would have needed 10 %
less. The record before this entry, in the order of arrival, is the accuracy record of salman\_rks, whose first entry
arrived one day earlier: 0.8058 at 7.37 µW. This entry scores 0.0126 lower, so it sets no record.

| | IrajPatel, second entry | Nahata, UC San Diego, first entry, which it builds on | salman\_rks, first entry, the record |
|---|---|---|---|
| score R² | 0.7933 | 0.7933 | 0.8058 |
| average power | 8.74 µW | 9.64 µW | 7.37 µW |
| standard cells | 244 865, and 176 127 after synthesis | 256 872 | 102 388, and 125 327 after synthesis |
| area of the die | 8.93 mm² at 20 % utilisation | 9.39 mm² at 20 % utilisation | 3.24 mm² at 30 % utilisation |
| clock cycles per bin in the power window, mean of the sessions | 127 | 150 | 203 |
| clock gates | 2 310 | 2 861 | 351, and 256 AND gates on the clocks of the banks |
| loaded for each session | 3.2 kB as in Nahata's entry, but 5 104 bits fewer are kept | 3.2 kB: input weights and threshold of one bank, two thresholds, bias row, read-outs | 2.6 kB: loaded part of the input weights, read-outs, means of the filters, pace |

### The network

Two recurrent networks of spiking neurons and a filter bank from doublemlabs' first entry, and Nahata's two small
recurrent networks, see the same events, and one read-out adds them. The pipeline is Nahata's, except the step that
writes the files of the circuit. Our retraining made every trained number from the data, and they equal those of our
evaluation of Nahata's entry, bit for bit. The team sent the numbers of Nahata's own files, which our computer does not
reproduce for the memory networks.

### The circuit

- **Spiking networks and filter bank from Mingyu Jeong's second entry,** with a clock gate for each phase and 2-bit
  weight codes. The team added Nahata's change that keeps only the upper bits of the read-out codes.
- **A clock gate for each phase of the memory networks.** The register files that a pass writes take their clock from
  a gate that opens only in that pass. The gates of the accumulators now hang on the main clock.
- **The last pass visits only the units that changed.** While it updates the units, the circuit flags those whose
  output will move, and the last pass jumps from flag to flag. The sends and their order stay the same, so the outputs
  do too, on every input.
- **Bits that the three sessions share are wired in.** The pipeline writes the 5 968 bits that are equal in the three
  images, in the filter bank's input weights and in the read-outs, as constants without flip-flops. 864 of them are
  low bits that Nahata's circuit did not keep either. The committee ruled on 1 January 2027 that this meets the rule of
  one circuit for all sessions.

### What helped and what it costs

The circuit works 15 % fewer clock cycles per bin and has 4 911 fewer flip-flops. We split the power by part and kind
of cell. In these reports, which add up to a few hundredths of a µW more than the totals, the circuit saves 0.87 µW.
The memory networks give 0.48 µW, the filter bank 0.32 µW and the spiking networks 0.14 µW. The main clock tree takes
back 0.06 µW, with 27 gates on it instead of 12. Most of the saving, 0.62 µW, is in the clock trees behind the gates.
The leakage falls from 1.15 to 1.09 µW.

The team declared 28 % utilisation. At 28 % the congested routing and its repair did not finish within the 8 hours
that the flow allows, so we placed and routed the circuit at 20 %, as Nahata's. The timing repair added 16 255 delay
cells for hold, 2 464 fewer than for Nahata's, and the circuit places 6 146 of its own.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training uses the training and validation blocks only, and the pipeline makes every trained number in one run;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  wired-in bits keep their values, and the R² stays below 0.04;
- the outputs equal those of our evaluation of Nahata's entry on every test bin and every bin of the power windows;
- no code runs only in simulation: the synthesis view and the routed circuit gave the outputs of the Verilog;
- nothing counts bins or time, and the power window is slightly busier than the whole test block;
- the layout kept all 2 310 clock gates and the weight tables and adders that the design places itself, 42 of 23 293
  cells resized, and turned 201 of the team's 6 146 delay cells into buffers;
- the clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them, the 27 on the main clock included.

### Where the parts come from

The entry builds on Nahata's first entry, commit 02d9395, under the Apache-2.0 licence. It keeps `pipeline/` but for
`gen_joint.py` and `shared_filter_roms.py`, adds `pipeline/const_bits.py`, and changes `rtl/neat_mem.v` and the filter
bank's ports in `rtl/neat_decoder.v`. `rtl/neat_snn.v`, `rtl/neat_fb.v` and the 2-bit weight codes come from Mingyu
Jeong's second entry, commit 4a840d0, also Apache-2.0, whose repository has a NOTICE file. `rtl/neat_neuron.v`,
`rtl/neat_hold.v`, `rtl/neat_clkgate.v` and `pipeline/cells/` are doublemlabs'. Through doublemlabs the entry uses KS^2,
Hyper Grey, MASIHA, IrajPatel's own sparse training, Akshobhya, smallwave and J.d'Arc, whose GamAM-MLP training is in
`pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE).

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
