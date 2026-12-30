# BANDPASS_LEAN — Bandpass PoT3 MLP + 2×80 Sparse LIF Hybrid Decoder

Single-netlist, flip-flop/ROM-only neural velocity decoder targeting Sky130 (`sky130_fd_sc_hd`, 200 ns clock, 20% target utilisation, no SRAM).

## Architecture

Built on the Apache-2.0 hybrid RTL of `masiha_3` (itself building on `smallwave`, `J.d'Arc`, and `Akshobhya`), `BANDPASS_LEAN` sums two event-driven, clock-gated integer branches per 4 ms bin via per-session right-shifts (`Q_x`, `Q_y`):

1. **Lean Bandpass Filter-Bank MLP (`rtl/neat_fb.v`):** 96-to-20 signed 4-bit per-session input projection (`Win`) into cascaded leaky filters (`k = 3, 4, 5, 6`), slow stage (`k = 8`), and a `k = 11` baseline integrator subtracted prior to 8-bit quantization (`QS = 8, 7, 7, 6`). A per-block dead-band (`DB = 2, 2, 1, 1`) suppresses fast-tap jitter before a compact hardwired `{0, ±1, ±2, ±4}` PoT3 MLP (`80 -> 80 -> 40`, trained with switching regularization `h1_reg = 0.030`, `f_reg = 0.006`), 3-tap (`S = 0, 1, 2`) 8-bit readout, and `k = 11` high-pass.
2. **2×80 Block-Diagonal 75%-Sparse LIF SNN (`rtl/neat_snn.v`):** Two 80-neuron recurrent groups (`H = 160`, `NEAT_GROUP = 80`) with hardwired 4-bit-step `W1`/`Wr` (`k1 = {3, 4, 5, 6}`, `v_bits = 14`, hard reset `θ = 256`), per-neuron clock gates, 2-tap (`k2 = {4, 8}`, `s2 = {0, 2}`) 10-bit session readout (`w_bits = 10`), and `k = 11` high-pass. Offline training (`pipeline/train.py`) trains strictly on `ind_train..ind_val`, selects the best SNN pair by joint integer `train+val` $R^2$, and fits one joint ridge readout (`pipeline/hybrid_export.py`).

## Verified Results

- **Sandbox regeneration (`evaluate/regenerate.sh`):** `identical` bit-for-bit on all 3 sessions.
- **Physical signoff (`u20_firm`, LibreLane 3.0.16, `sky130A`):** `218,957` non-tap cells (`100,040` tap), `7.11 mm²` die (`28.7%` final util); 9-corner worst setup `+115.52 ns` (`max_ss_100C_1v60`), worst hold `+0.195 ns` (`max_ff_n40C_1v95`); `0` DRC, `0` PG violations, `0` unclocked pins, `0` SDF errors, `0` overruns, `0 / 5,000` GLS-vs-RTL mismatches per session, and bit-exact synth-view parity.

| Session | Test $R^2$ ($x$ / $y$) | Total Power | Leak / Dyn | Cyc / Bin | Energy / Bin | GLS Lat (mean / max) |
|---|---:|---:|---:|---:|---:|---:|
| `indy_20160622_01` | 0.81891 (0.827 / 0.811) | 5.2638 µW | 0.7988 / 4.4650 µW | 65.16 | 21.06 nJ | 8.48 / 18.60 µs |
| `indy_20160630_01` | 0.67957 (0.602 / 0.757) | 4.2729 µW | 0.7971 / 3.4759 µW | 54.74 | 17.09 nJ | 7.65 / 19.00 µs |
| `indy_20170131_02` | 0.79033 (0.803 / 0.778) | 4.2614 µW | 0.7976 / 3.4639 µW | 50.39 | 17.05 nJ | 7.32 / 17.40 µs |
| **Mean** | **0.76293** | **4.5994 µW** | **0.7978 / 3.8016 µW** | **56.76** | **18.40 nJ** | **7.82 / 19.00 µs** |

## What We Learned

Subtracting a `k = 11` slow baseline integrator before filter-bank quantization lets an `80 -> 80 -> 40` PoT3 MLP match deeper trunks at lower area and capacitance. Pairing it with a `2×80` block-diagonal sparse LIF SNN and `(2, 2, 1, 1)` dead-band achieves `0.76293` mean $R^2$ (`+0.00043` over `0.7625`) at `4.5994 µW` (`-11.55%` below `5.20 µW`).

## Reproduce

```bash
submissions/bandpass_lean/pipeline/run_pipeline.sh train data/sandbox
for s in indy_20160622_01 indy_20160630_01 indy_20170131_02; do
  submissions/bandpass_lean/pipeline/run_pipeline.sh generate "$s"
done
```
