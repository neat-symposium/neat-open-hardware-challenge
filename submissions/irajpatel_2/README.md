# V1 · Nahata's memory decoder with a lower-power circuit, bit-exact

This entry is [Nahata's decoder](https://github.com/nahatav/neat-memory-decoder/tree/02d9395bb24a683d9e471bf83247420a2b8280c9)
(UC San Diego, commit `02d9395`, Apache-2.0) with the same networks, the same training and the same read-out. Only
the circuit changes, so that it draws less power. For the same trained numbers, it gives the same velocity as
Nahata's circuit on every bin.

## The network (Nahata's, unchanged)

Every input event goes to four parts at once, and one linear read-out per session adds their outputs into the
velocity:

* **two spiking networks and one filter bank**, doublemlabs' (their recipe and seeds, retrained by Nahata's pipeline);
* **two memory networks**, Nahata's. Each takes a step every 6 or 8 bins: the events since the last step go into 32
  weighted sums, four leaky filters follow each sum, then two layers of 112 (or 96) rectified units. The weights are
  zero or a signed power of two, so the network needs only shifts and adders, and a value is passed on only when it
  has moved by at least two steps.

Nahata's [README](https://github.com/nahatav/neat-memory-decoder/tree/02d9395bb24a683d9e471bf83247420a2b8280c9)
describes the network and its training in full.

## Results

| Session | R², whole test block | Bins | Differ from Nahata's circuit |
|---|---:|---:|---:|
| `indy_20160622_01` | 0.8348 | 132 745 | 0 |
| `indy_20160630_01` | 0.7268 | 107 444 | 0 |
| `indy_20170131_02` | 0.8180 | 52 116 | 0 |
| **Mean** | **0.7932** | | |

The worst latency of a bin goes down from 94.2 µs to 82.6 µs, and the mean latency is 17 % lower.

**How we checked.**

| Check | Result |
|---|---|
| Whole test blocks in Verilator (`tb/tb_neat.v`), scored with `tb/score.py` | the same x and y as Nahata's circuit on all 292 305 bins; real time met |
| `evaluate/regenerate.sh`: all networks retrained from the data on our computer, then Nahata's pipeline and ours generate from the same new models | our `rtl/gen/` equals Nahata's with our two changes (2-bit filter ROMs, constant bits), byte for byte; whole test blocks again 0 bins differ |
| Icarus Verilog (`tb/run_rtl.sh`), first 2 000 bins of each session | the same outputs as Nahata's circuit; real time met |
| Synthesis view, first 600 bins of each session | equal to the RTL on every bin |
| Empty stream, 5 000 bins, synthesis view | R² −0.003, −0.001, 0.000 |
| `evaluate/subm.py --check` | valid |

Our computer (an AMD processor) does not reproduce Nahata's trained weights exactly: after `evaluate/regenerate.sh`
the whole test blocks score 0.8376 / 0.7216 / 0.8134, mean 0.7909, the same for this circuit and for Nahata's. Whatever
the models, this circuit gives the same outputs as Nahata's, so it always has Nahata's score.

**Power (our estimate, not a measurement).** We have not placed and routed this circuit. With a model of the layout
calibrated on one of our own measured entries (synthesis, a gate-level simulation of the first 200 bins of
indy_20160622_01, and our factors for clock trees, buffers and hold cells), we expect about **7.6 µW at 20 %
utilisation, against 8.6 µW for Nahata's circuit with the same model (−11.5 %)**. This entry declares 28 %
utilisation, which should save a few per cent more (about 7.3 µW by our model).

How the model works: Yosys synthesis with the challenge's flow; a zero-delay gate-level simulation of the first 200
bins of `indy_20160622_01`; OpenSTA power from that activity; then what layout adds, from counts in the same
simulation: clock pulses at every flip-flop and clock gate, the root clock tree, data buffers in proportion to the
design's own net switching, hold cells in proportion to the flip-flops' net switching, and wires scaled with the die
size. The factors were fitted once, on our entry D2 (8.33 µW measured by the evaluation on that session), and then kept fixed. Tested
blind on other evaluated entries (session `indy_20160622_01`): baseline +2.6 %, J.d'Arc +6 %, SendaiSpikes −8 %,
doublemlabs −9 %. On very small designs (under 1 µW) it reads 30–40 % low, because it misses glitches.

| | Nahata | This entry |
|---|---:|---:|
| Cells after synthesis | 180 957 | 176 089 |
| Cell area after synthesis | 1.79 mm² | 1.66 mm² |
| Clock cycles per bin (indy_20160622_01, first 200 bins) | 150 | 129 |
| Power before layout, our gate-level estimate | 2.87 µW | 2.69 µW |
| Power after layout, our model | 8.58 µW | 7.59 µW (20 %) |

## What changes

The trained numbers and the arithmetic are Nahata's. Where the circuit spends power:

1. **Spiking networks and filter bank: Mingyu Jeong's circuit.** `rtl/neat_snn.v` and `rtl/neat_fb.v` come from
   [Mingyu Jeong's neat-decoder-v2](https://github.com/rathmango/neat-decoder-v2/tree/4a840d021171d09212c4e23009f6770f68e46efe)
   (commit `4a840d0`, Apache-2.0), which rebuilt
   doublemlabs' parts with a shallow clock tree (separate root clock gates per phase, two gate levels everywhere),
   explicit hold cells, filter neurons without shifters, 2-bit ROM codes for the filter weights (all of them are
   −4, 0 or +4) and filter sums split into a low and a high part. We added Nahata's change to them: the low bits of
   the read-out weights that are always zero have no flip-flops.
2. **Memory networks: clock gates per phase.** In `rtl/neat_mem.v`, the register files of each phase of a step
   take the clock from their own root gate, which runs only in that phase. The gates of the accumulators also follow
   the network's enable, so they stay still between steps.
3. **Memory networks: the last pass skips units that did not change.** The last pass of a step used to visit
   every unit of the second layer, though only about one in six has a new output to pass on. The previous pass now
   writes one flag per unit, and the last pass jumps from one flagged unit to the next. A step takes about 21 fewer
   clock cycles.
4. **Settings that are the same in all three sessions become constants.** About 6 100 bits of the per-session
   settings (filter-bank input rows, filter-bank and memory read-out words) are identical in the three images. The
   pipeline finds them in its own images (`pipeline/const_bits.py`) and writes them into the headers of
   `rtl/gen/`, the same for every session. The circuit reads the constant, and the synthesis removes the unused
   flip-flops. The image is unchanged and still loaded in full.
5. **Utilisation 28 %** instead of 20 %: shorter wires and fewer buffers.

## What we learned

* **Layout nearly triples the power.** By our model this circuit draws 2.69 µW before layout and 7.59 µW after: clock
  trees, data buffers and hold cells cost about as much as the logic itself. A change that looks small before layout
  can matter after it, and the other way round, so we compared every change after our layout model.
* **Where the power goes now.** The accumulators of the memory networks are the largest block left (about 1.3 µW of the
  logic), then the neurons of the spiking networks.
* **What did not help, and why.** In a memory network, a value that is sent touches 6.7 of the 7 groups of 16 units on
  average, so clock gates per group would save nothing. Sign-magnitude sums cut only 7 % of the toggles. A split
  adder for the accumulators measured +0.8 % with 10 900 more cells. Latches leak only about 6 % less than flip-flops.
* **Work that is not needed.** In the last pass of a step only about one unit in six has a new output; skipping the
  rest saves about 21 cycles a step and 17 % of the mean latency.
* **Settings that never change.** 35 % of the per-session settings bits are the same in the three images. As
  constants, the synthesis removes their flip-flops and the logic behind them.
* **Clock-gate depth is a layout risk.** Flip-flops behind three levels of clock gates are the hardest for hold repair.
  Nahata's circuit has about 18 300 of them, this one about 10 000, because Mingyu Jeong's spiking and filter
  circuits keep every clock to two levels.

## The pipeline

The training is Nahata's, unchanged. `generate` differs in two places: the filter ROMs hold 2-bit codes
(`pipeline/shared_filter_roms.py`, `fb_roms_ternary`), and the constant settings bits are found over the images of the
three sessions (`pipeline/gen_joint.py`, `pipeline/const_bits.py`). Like Nahata's, the pipeline takes about 2 to 3
hours on one CPU thread and needs about 3 GB of memory.

    pipeline/run_pipeline.sh all <data_dir>

## Files that differ from Nahata's

| File | Change |
|---|---|
| `rtl/neat_snn.v`, `rtl/neat_fb.v` | Mingyu Jeong's circuits with Nahata's read-out change |
| `rtl/neat_mem.v` | clock gates per phase, the jump of the last pass, constant read-out bits |
| `rtl/neat_decoder.v` | the ports of the new filter bank, tied off |
| `pipeline/shared_filter_roms.py` | 2-bit filter ROMs |
| `pipeline/gen_joint.py`, `pipeline/const_bits.py` | the constant settings bits |

Each changed file says so at the top or where it changes. `evaluate/lint_constants.py` counts 307 numeric literals in
`rtl/neat_fb.v`, just over its limit of 300 for inspection: they are bit widths and gate constants of the circuit
(`1'b0`, `7'd127`, ...). No trained number is outside `rtl/gen/`.

## Credits

The design, the networks and the training are Nahata's (UC San Diego), under Apache-2.0. The spiking and filter
circuits are Mingyu Jeong's, under Apache-2.0. Both build on
[doublemlabs' decoder](https://github.com/doubleMcyber/neat-doublemlabs/tree/ee552fb5721d1dd01e35e52d3641534a577b9200), and through it on the Apache-2.0 work of
KS^2, Hyper Grey, MASIHA, Akshobhya, smallwave and J.d'Arc, as Nahata's README describes. IrajPatel made the power
changes listed above and checked them.

Licence: [Apache-2.0](LICENSE).
