# TwinTrace • event-driven velocity decoder

A CPU-trained entry for the NEAT Open Hardware Challenge. Each electrode has two projections per velocity axis. One responds on the current tick. The second follows a cascade with a later peak. Fitting the two weights independently allows opposite signs, so a channel can contribute a transient response even when the firing rate has a large steady component.

## Model and hardware

For each axis, A and B are sums of signed bytes over firing channels in the current 4 ms bin. With all states initially zero and arithmetic right shifts rounding toward minus infinity, each tick simultaneously updates

    F' = F - (F >> kf) + A
    S' = S - (S >> ks) + B
    Z' = Z - (Z >> ks) + S
    output = F' + (Z' >> ks)

Z consumes the previous S. This delay is also present in the regression features. All synaptic weights reside in 96 configuration words. The lower bank stores channels 0–63 and the upper bank stores 64–95. Unused event addresses return zero. From least to most significant byte the order is fast X, fast Y, slow X, slow Y. Four signed 15-bit event sums and six signed 32-bit states use additions and fixed shifts. The 2 µs clock allows 2,000 cycles per 4 ms bin for at most 96 events and one tick. The clock request covers the tick and output cycle. Configuration and event ports accept one word per cycle. No session identifier or time counter is used.

With at most 96 active channels, a sum has magnitude at most 12,288. For input bounded by M, the monotone leak recurrence stays within (M+1) times 2^k from zero. With shifts at most six, the second stage remains below 51 million. Even the pre-shift internal state fits signed 32 bits.

## Learning and reproduction

Run pipeline/run.sh train with an absolute path to the prepared data folder, then pipeline/run.sh generate with each session name. The pipeline uses only Python and NumPy. The organisers can delete models/, rtl/gen/ and the affine constants before training.

Fit a two-bank 192-feature ridge model to the training block of each session. Centre features and equalise bank energies using training statistics. Choose ridge per axis on validation using the continuous model. Compare three clipping ranges on integer validation predictions with affine readouts calibrated exclusively on integer training outputs. Choose one filter pair by the equal-weighted mean validation R² across sessions. Both blocks start at rest. No test data are needed for any choice. The validation score is a selection metric. The test score is measured separately.

The design trades an additional 1,536 loaded bits and extra filter state against a wider family of temporal responses. A detail that affects bit-level reproducibility is the floor on negative shifts. Rounding towards zero changes the tail of the response. Power and timing after routing require the challenge flow.

## Provenance

Based on the port contract, event handling and packaging of the NEAT submission_template at https://github.com/neat-symposium/neat-open-hardware-challenge/tree/4342408edbddaa91f5e7aacb435d884ddcb8fd93/submission_template (Apache-2.0). The coefficient format, temporal model, regression search and fixed-point implementation were developed for TwinTrace with OpenAI Codex assistance. The challenge data are the three Indy sessions from O'Doherty et al., Nonhuman primate reaching with multichannel sensorimotor cortex electrophysiology, https://doi.org/10.5281/zenodo.583331 (CC BY 4.0). No raw recordings are included.

## Local preflight on the three official recordings

| Session | Validation R² | Test R² | Starter test R² | Max output time after tick (ns) |
|---|---:|---:|---:|---:|
| indy_20160622_01 | 0.58101 | 0.54739 | 0.45698 | 2000.0 |
| indy_20160630_01 | 0.42382 | 0.33014 | 0.31594 | 2000.0 |
| indy_20170131_02 | 0.53447 | 0.53975 | 0.45126 | 2000.0 |

Mean RTL test R² 0.472426. Retrained starter software R² 0.408059. Difference +0.064367. Shared shifts [5, 5]. All RTL outputs matched the integer model and generic Yosys simulation. The official synthesis view, routing and power evaluation remain pending.
