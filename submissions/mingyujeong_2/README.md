# Phase-Split Balanced-Depth-2 Hybrid Neural Decoder (`neat-decoder-v2`)

Solo Apache-2.0 submission by **Mingyu Jeong** for the [NEAT Open Hardware Challenge](https://github.com/neat-symposium/neat-open-hardware-challenge) (`sky130A`, 5 MHz, one circuit across all three sessions, no SRAM macros).

## Hardware Architecture

Built upon `doublemlabs`'s Apache-2.0 activity-paced hybrid (`2x80` sparse SNN + two event-counting filter banks) and upstream Apache-2.0 challenge work (`KS^2`, `Hyper Grey`, `IrajPatel`, `MASIHA`, `Akshobhya`, `smallwave`, `J.d'Arc` / Bo Chen), this design preserves the trained integer decoding parameters (matching `doublemlabs`'s published full-test `R² = 0.7766142378834261` to all 16 decimal places) while restructuring the clock hierarchy and filter-bank datapath:

1. **15-Root Phase-Split Uniform-Depth-2 Clock Partitioning (`681` `dlclkp_1` ICGs, `0` depth-3+):** Replaces monolithic high-duty depth-1 `u_icg_core` clock trees with phase-selective sibling root `dlclkp_1` gates (`FB={core_ing, core_filt, core_nn} x 2`, `SNN={core_ctrl, core_nrn}`, plus write/readout/capture/Q roots) satisfying `(P & E_i) => G => P`, with uniform Depth-2 sequencers (`u_icg_fsm`).
2. **Balanced Local Leaf-ICG Partitioning & Explicit Hold Shields (`N=4/6/8/9/10`):** Splits filter-bank leaf clock domains per bank into balanced local depth-2 ICGs (`a_in` `10x22`, low accumulators `m1` `6x64` and `m2` `3x64`, upper accumulators `24x40` and `12x40`, readout `u` `3x48`) and inserts explicit `neat_hold` (`sky130_fd_sc_hd__dlygate4sd3_1`, lengths `4/6/8/9/10`) shields across root-skew boundaries for single-pass `flow/harden.sh` acceptance at `22%` utilisation.
3. **Shifterless 14-Bit Ternary Filter-Bank Cones & 2-Bit `{sign, nz}` ROMs:** Exploits exact ternary `{-4, 0, +4}` filter-bank hidden weights to remove variable shifters in the hidden adder cones, isolate zero-weight operands, and pack ROMs as 2-bit `{sign, nz}` codes with `4+10` split accumulators.
4. **Shared `7->97` Input-Channel Decoder (`SHARED_IN_DEC=1`):** Shares the one-hot input-channel decoder across both filter banks.

## Local Self-Verification Summary (Official `LibreLane 3.0.16` + `sky130A` Flow)

All physical metrics below were measured locally with the official `flow/harden.sh` (single netlist) and `flow/measure.sh` (`5,000`-bin SDF-annotated GLS + OpenSTA) on Linux `x86_64`. Full-test-block `R²` values were computed via official `tb/score.py` from the Python integer model; the integer model agreed **`0`-LSB on `(bin, x, y)`** across the first `5,000` bins per session (`15,000` bins total, integer model outputs `0` in timestamp columns), while **`RTL`, `--synth-view`, and `SDF GLS` agreed `0`-LSB on `(bin, x, y)` and `0`-cycle on latency/timing** across all `15,000` measured bins.

| Session | Full-Test `R²` (Python int model; `0`-LSB verified on first 5,000 bins/session) | Total Power (`µW`) | Leakage (`µW`) | Dynamic (`µW`) | Cycles / Bin | `RTL == SV == GLS` (`x/y` & timing) |
|---|---:|---:|---:|---:|---:|---:|
| `indy_20160622_01` | `0.8325616298433582` (132,745 bins) | `3.854383` | `1.008938` | `2.845445` | `60.6236` | `0 / 5,000` |
| `indy_20160630_01` | `0.6986236785902330` (107,444 bins) | `3.156428` | `1.007646` | `2.148782` | `48.9584` | `0 / 5,000` |
| `indy_20170131_02` | `0.7986574052166870` (52,116 bins) | `3.124090` | `1.007990` | `2.116100` | `46.6360` | `0 / 5,000` |
| **3-Session Mean** | **`0.7766142378834261`** | **`3.378300`** | — | — | — | **`0 / 15,000`** |

- **Official `flow/harden.sh` Layout Acceptance (`u22`, `293 min`):** `215,166` counted standard cells (`<= 300,000`; `329,046` minus `113,880` tap cells), `8.072 mm²` die (`30.5%` final utilisation), `0` detailed-route DRC errors, `0` PDN violations, `0` unclocked register pins, `0` unmatched SPEF nets, **`9/9` PVT corners passing** (worst setup `+114.7955 ns` at `max_ss_100C_1v60`, worst hold `+0.1109 ns` at `min_ff_n40C_1v95`). *(Flow acceptance criteria only; raw OpenROAD metrics retain non-gated antenna/slew/cap warnings as in standard Sky130 challenge layouts.)*
- **Cold `x86_64` Regeneration (`evaluate/regenerate.sh` on test-blanked `data/sandbox/`):** **`"identical"` on all 3 sessions** (`0` byte differences against committed `rtl/gen/`).
- **Sanity Checks (`5,000` bins `--synth-view` × 3 sessions):** `empty-stream` (`R²`: `-0.0030`, `-0.0017`, `-0.0002`) and `zero-image` (`R²`: `-0.0020`, `-0.0002`, `-0.0002`) all pass real-time with `0` overruns.
- **Full-Test-Block Register-Width Check (`292,305` bins, spike streams only):** `fbs_int.check_widths` and exact incremental 14-bit accumulator checks pass with `0` overflows across all 3 sessions (max `|drive| = 114/1024`, max `|filt| = 638/2048`, max intermediate `|m1| = 243/8192`, max intermediate `|m2| = 284/8192`, max bins between steps `<= 20`).
- **Recorded Local Verification SHA-256 Digests:** `submission.json` `8fc0962badaa445e…`, `rtl/neat_fb.v` `87cf3f861652ba63…`, `rtl/gen/*/neat_weights.vh` `631afba2256b8142…`, hardened `final/nl` `d5d790488ef92977…`, `final/spef` `cd2d7975eb5be4b5…`, `final/sdf` `b03088a86ccbfac3…`.

## Reproducibility

```bash
bash pipeline/run_pipeline.sh all /path/to/neat/data/sandbox
```

## License

Apache License 2.0 (see `LICENSE` and `NOTICE`).
