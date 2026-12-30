# Evaluation: Mingyu Jeong

| | |
|---|---|
| team | Mingyu Jeong |
| design | Sparse QAT hybrid SNN and dual PoT filter bank |
| source | https://github.com/rathmango/neat-decoder-v1, commit `d202aae59fc8c0f41cf973616f905b7332cd2084` |
| evaluated on | 2026-12-28 with challenge repository `v1.0-52-g03e5818` |
| score (mean test R²) | 0.7699 |
| average power | 8.13 µW |
| cells | 284 741 |
| area of the die | 11.04 mm² at 20 % utilisation |
| eligible | yes |

The files of this folder are the evaluated submission. `evaluation/` holds the full report (`report.md`), the results per session (`results.json`) and the result of our retraining on the sandbox data (`regenerate.json`).

## The design in brief

Mingyu Jeong's first entry, submitted on 25 December 2026, starts from Hyper Grey's third entry, which scored 0.7748
but got no accepted layout. The team trained the same networks with a new recipe and rebuilt the clocks and the
storage of the parameters. The entry is eligible. It sets no record: the record of doublemlabs scores 0.0067 higher
with half the power.

| | Mingyu Jeong, first entry | doublemlabs, first entry, the record | Hyper Grey, third entry |
|---|---|---|---|
| score R² | 0.7699 | 0.7766 | 0.7748 |
| average power | 8.13 µW | 4.06 µW | not measured |
| standard cells | 284 741, and 202 135 after synthesis | 220 187, and 158 470 after synthesis | 195 842 after synthesis, no layout accepted |
| area of the die | 11.04 mm² at 20 % utilisation | 8.83 mm² at 20 % utilisation | 10.62 mm² at 20 % utilisation |
| clock cycles per bin over the whole test block, mean of the sessions | 52 | 49 | 50 |
| clock gates | 641 | 1 932 | 1 388 |
| loaded for each session | 4.4 kB: input weights of two banks, bias row, read-outs | 3.6 kB: input weights and thresholds of two banks, bias row, read-outs | 4.2 kB: input weights of two banks, bias row, read-outs |

### The network

Three recurrent networks of 80 spiking neurons and two filter-bank networks see the same events. The seeds are those
of Hyper Grey's third entry, and the recipe is new. The spiking networks now leak at different rates. Their 600
training steps on the weight grid of the circuit hold the smallest 55 % of the input and recurrent weights at zero.
The filter banks train longer, and the two slowest filters of the second bank have time constants twice as long as in
the first. After the pruning, 230 of the 240 spiking neurons and 18 361 of their weights remain.

One read-out adds all parts, with four time traces behind the filter banks instead of three. A ridge regression fits
it on the training and validation blocks, to the exact spikes of the pruned networks. Our score equals that of the
team's integer model in every session. Against Hyper Grey's third entry it is 0.0002 higher in the first session and
0.008 and 0.007 lower in the other two.

### The circuit

- **Parameters written in groups.** Instead of one clock gate for each configuration word or input row, the words
  pass through a short shift register and are written in groups of four to eight. This needs the ascending address
  order that the interface guarantees. The circuit has 641 clock gates instead of 1 388.
- **Two levels of clock gates.** Ten gates sit at the root of the clock, and every other gate sits behind one of them.
- **Delay cells in the design.** 5 470 delay cells lengthen the paths that cross between gated clock trees. Another
  3 220 sit at the membranes of the neurons.
- **A fourth time trace.** The read-out that the two filter banks share adds a fast trace with a leak shift of 2.

### What helped and what it costs

The flow accepted the layout at its second attempt. At the first, eight paths in the second filter bank failed the
hold check by up to 0.064 ns. They run from the filter registers to the registers that hold the last sent features,
and their capture clock came about 1 ns late through a heavily loaded branch of the clock tree. With a larger hold
margin, the repair closed them with 0.04 ns to spare.

The 8 690 delay cells of the design draw about 0.11 µW. The timing repair added 20 205 delay cells for hold, 7 % of all
cells, and they draw about 0.43 µW. By kind of cell, the gated clock trees draw 1.8 µW, the flip-flops 1.2 µW and the
logic 3.0 µW. The leakage is 1.28 µW, 16 % of the power. We did not test the team's changes one by one.

### What the committee checked

Beyond the evaluation itself, we checked that:

- the training and the read-out use the training and validation blocks only, and our retraining on data without the
  test block gave the same files;
- the trained numbers are in `rtl/gen/` only, and one circuit serves the three sessions. With an image of zeros the
  circuit gives no useful output;
- no code runs only in simulation: the synthesis view gave the outputs of the Verilog on every bin, and so did the
  routed circuit in the three power windows;
- every word of the image reaches the register that the circuit reads;
- without the upper limit the neurons compute as before: from the weights, the pipeline shows that no membrane can
  pass 3 566 for any input that follows the interface;
- the power window is not quieter than the rest of the test block. It is slightly busier;
- the layout kept every cell of the adder netlists, one of the 23 216 resized, and all 8 690 delay cells of the team,
  299 of them as buffers;
- the 641 clock gates are real gate cells, their enables are timed at all nine corners, and the power measurement
  recognises them.

### Where the parts come from

The entry keeps `rtl/neat_hold.v`, which comes from MASIHA, and `rtl/neat_neuron.v` of Hyper Grey's third entry
without change. `rtl/neat_clkgate.v` is our baseline's. The team changed the other files of `rtl/` and `pipeline/` and
added `pipeline/arms.py` and `pipeline/snn_int.py`. Through Hyper Grey and MASIHA the entry uses smallwave's
filter-bank circuit in `rtl/neat_fb.v` with the functions of its integer model in `pipeline/fbs_int.py`, part of
Akshobhya's adder netlist, smallwave's spiking training through Akshobhya in `pipeline/snn_train.py`, and J.d'Arc's
GamAM-MLP training in `pipeline/fb_train.py`. GamAM-MLP is Copyright 2026 Bo Chen, under the Apache-2.0 licence in
[submissions/jdarc_1/LICENSE](../jdarc_1/LICENSE). The spiking circuit comes from our baseline through MASIHA.

The full report of the evaluation is in [evaluation/report.md](evaluation/report.md). The team describes its design in
[README.md](README.md).
