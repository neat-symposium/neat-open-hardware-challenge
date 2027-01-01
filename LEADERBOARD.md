# Leaderboard

Submissions are still very welcome. The challenge goes on, and every record still counts. All the prizes we had are now
awarded, and we will award prizes again as soon as we find new sponsors. Record holders are still invited to present at
the next NEAT symposium.

**Current record: 0.8058 at 7.37 µW (salman\_rks), provisional.** The next record needs a score of 0.8159 or more, or at least the record's score at 6.63 µW or less. The comparison uses the unrounded numbers. A provisional record becomes final once every submission received before it has been evaluated.

## Records

The records, newest first. The first row is the current record. A record is an eligible entry that scores at least 0.01 above the record before it, or that matches its score with at most 90 % of its power ([RULES.md](RULES.md), section 3). A provisional record can still be replaced by a submission that arrived before it and waits for its evaluation or for our review.

| received (UTC) | team | design | score R² | power µW | cells | area mm² (utilisation) | clock | improvement |
|---|---|---|---|---|---|---|---|---|
| 2026-12-28 15:57:00 | salman\_rks | [Filter bank and one engine for a small ReLU network with a gated recurrent part](submissions/salmanrks_1/EVALUATION.md) | 0.8058 | 7.37 | 102 388 | 3.24 (30 %) | 5 MHz | +0.013 R² (provisional) |
| 2026-12-26 11:12:28 | Nahata, UC San Diego | [Sparse SNN + event-paced filter bank + two gate-free recurrent networks](submissions/nahata_1/EVALUATION.md) | 0.7933 | 9.64 | 256 872 | 9.39 (20 %) | 5 MHz | +0.017 R² |
| 2026-12-23 20:03:03 | doublemlabs | [Activity-paced hybrid: 2x80 sparse SNN + two event-counting filter banks](submissions/doublemlabs_1/EVALUATION.md) | 0.7766 | 4.06 | 220 187 | 8.83 (20 %) | 5 MHz | 46 % less power |
| 2026-12-21 16:45:52 | KS^2 | [Two-bank hybrid, hold-safe clock gating: 3x80 SNN + two 20-wide filter banks](submissions/ks2_2/EVALUATION.md) | 0.7756 | 7.48 | 262 971 | 10.34 (20 %) | 5 MHz | +0.013 R² |
| 2026-12-07 00:34:00 | MASIHA | [hybrid: filter-bank network with a dead-band on a lean circuit + 2 sparse SNNs](submissions/masiha_3/EVALUATION.md) | 0.7625 | 5.20 | 243 892 | 7.88 (20 %) | 5 MHz | 31 % less power |
| 2026-12-06 04:07:19 | Akshobhya | [SNN-FB, lower power: 3x80 recurrent SNN + filter-bank PoT net, rebuilt netlists](submissions/akshobhya_2/EVALUATION.md) | 0.7614 | 7.56 | 271 693 | 7.15 (22 %) | 5 MHz | 13 % less power |
| 2026-12-04 12:26:10 | smallwave | [SNN-FB: 3x80 recurrent SNN + filter-bank PoT net, joint integer read-out](submissions/smallwave_2/EVALUATION.md) | 0.7614 | 8.69 | 280 978 | 8.30 (20 %) | 5 MHz | +0.017 R² |
| 2026-12-03 13:34:19 | J.d'Arc | [GamAM-MLP (Delta-Event PoT3)](submissions/jdarc_1/EVALUATION.md) | 0.7447 | 6.37 | 180 754 | 5.96 (20 %) | 5 MHz | +0.019 R² |
| 2026-11-27 | baseline | [recurrent SNN 96-256-2, hardwired hidden layers, read-out in flip-flops](submissions/baseline/EVALUATION.md) | 0.7259 | 5.99 | 260 250 | 7.13 (20 %) | 5 MHz | first record |

## Other eligible entries

Every other eligible entry, ordered by score. An entry that sets no record can still bring a useful idea, such as a new kind of network or a circuit that needs much less power. All of them are published, and all teams are invited to the summary paper.

| received (UTC) | team | design | score R² | power µW | cells | area mm² (utilisation) | clock |
|---|---|---|---|---|---|---|---|
| 2026-12-29 09:11:40 | IrajPatel | [V1: Nahata's memory decoder with a lower-power circuit, bit-exact](submissions/irajpatel_2/EVALUATION.md) | 0.7933 | 8.74 | 244 865 | 8.93 (20 %) | 5 MHz |
| 2026-12-27 15:40:57 | Mingyu Jeong | [Phase-split 15-root clocks + 14-bit ternary FB + 2x80 sparse SNN hybrid](submissions/mingyujeong_2/EVALUATION.md) | 0.7766 | 3.38 | 215 279 | 8.07 (22 %) | 5 MHz |
| 2026-12-21 20:23:07 | Hyper Grey | [HYPER GREYY](submissions/hypergrey_4/EVALUATION.md) | 0.7748 | 8.51 | 278 067 | 10.67 (20 %) | 5 MHz |
| 2026-12-20 15:17:56 | IrajPatel | [D2: Hyper Grey 3's three-bank decoder trained with sparse connections](submissions/irajpatel_1/EVALUATION.md) | 0.7702 | 7.27 | 265 994 | 10.35 (20 %) | 5 MHz |
| 2026-12-25 08:39:39 | Mingyu Jeong | [Sparse QAT hybrid SNN and dual PoT filter bank](submissions/mingyujeong_1/EVALUATION.md) | 0.7699 | 8.13 | 284 741 | 11.04 (20 %) | 5 MHz |
| 2026-12-24 03:18:48 | D1 crashouts | [Lean hybrid: 2x80 recurrent SNN + one 20-wide filter bank (KS2, low power)](submissions/d1crashouts_1/EVALUATION.md) | 0.7694 | 4.19 | 147 833 | 5.85 (20 %) | 5 MHz |
| 2026-12-11 18:39:20 | Hyper Grey | [Shared-row hybrid](submissions/hypergrey_1/EVALUATION.md) | 0.7629 | 5.04 | 229 889 | 7.60 (20 %) | 5 MHz |
| 2026-12-27 20:25:59 | BANDPASS\_LEAN | [Lean Bandpass + 2x80-Neuron LIF (20/80/40, DB 2-2-1-1)](submissions/bandpasslean_1/EVALUATION.md) | 0.7628 | 4.62 | 220 843 | 7.13 (20 %) | 5 MHz |
| 2026-12-05 22:53:00 | MASIHA | [hybrid: 4-bit filter-bank network + two sparse spiking networks, one read-out](submissions/masiha_2/EVALUATION.md) | 0.7628 | 8.63 | 265 819 | 8.71 (20 %) | 5 MHz |
| 2026-12-04 08:40:45 | MASIHA | [sparse recurrent SNN 96-288-2, coarse weights, one clock gate per neuron](submissions/masiha_1/EVALUATION.md) | 0.7383 | 3.61 | 162 388 | 5.81 (20 %) | 5 MHz |
| 2026-12-04 15:44:29 | KS^2 | [recurrent SNN 96-256-2, spike-rate-penalised training, shared ROM row decoders](submissions/ks2_1/EVALUATION.md) | 0.7372 | 4.74 | 232 978 | 6.20 (20 %) | 5 MHz |
| 2026-12-26 14:58:10 | SendaiSpikes | [sparse recurrent SNN 96-240-2, energy-priced spikes, one clock per group](submissions/sendaispikes_1/EVALUATION.md) | 0.7360 | 2.70 | 121 211 | 4.17 (20 %) | 5 MHz |
| 2026-12-04 06:59:15 | smallwave | [SNN-3x80: recurrent SNN 96-240-2, three networks of 80, weights x8](submissions/smallwave_1/EVALUATION.md) | 0.7309 | 4.46 | 181 432 | 5.28 (20 %) | 5 MHz |
| 2026-12-05 04:57:07 | Akshobhya | [Recurrent SNN 96-256-2: ABC-searched neuron netlists, 7x32 one-hot row select](submissions/akshobhya_1/EVALUATION.md) | 0.7259 | 4.94 | 250 867 | 6.22 (22 %) | 5 MHz |
| 2026-12-27 09:13:00 | Jiachen Li, UT Austin | [filter-bank network with 4-bit float weights, fixed layers used once per bin](submissions/jiachenli_1/EVALUATION.md) | 0.6810 | 0.47 | 37 900 | 1.73 (15 %) | 250 kHz |
| 2026-11-27 | alternative baseline (organisers) | [recurrent SNN 96-96-2, input weights of 80 neurons in SRAM22, latch read-out](submissions/alternative_baseline/EVALUATION.md) | 0.6489 | 7.59 | 61 831 | 2.98 (20 %) | 5 MHz |
| 2026-12-21 15:20:25 | CityU-Optima-Ruoyu | [MTL: 4-timescale linear filter-bank decoder, multiplier-free](submissions/cityu_1/EVALUATION.md) | 0.4966 | 0.57 | 39 172 | 0.59 (50 %) | 5 MHz |
| 2026-12-29 13:35:42 | AnasBedr | [TwinTrace - fast and delayed spike projections with integer calibration](submissions/anasbedr_1/EVALUATION.md) | 0.4724 | 1.23 | 18 420 | 0.31 (50 %) | 500 kHz |

## The queue

The submissions that wait for their evaluation, are in evaluation, or are evaluated and in our review, in the order in which they arrived. We start their evaluations in this order. The name of a design links to the team's repository at the submitted commit. After the review, an eligible entry moves to the tables above. A team has one submission waiting at a time: a newer one replaces it.

| received (UTC) | team | design | status |
|---|---|---|---|
| 2026-12-26 16:01:32 | CityU-Optima-Ruoyu | [Current, an event-driven recurrent decoder with causal velocity correction](https://github.com/THUROI0787/neat-current-decoder/tree/19ab4dde058fab5f31358dcbd08f7d3e241150b9) | in evaluation |
| 2027-01-01 20:21:35 | Hyper Grey | [Event-paced motion hold with causal trend correction](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/fa8b4df5e7f17079b62d8f3c43c0d7bea824c54e) | in evaluation |

## All submissions

Every submission we received, newest first.

| received (UTC) | team | design | status |
|---|---|---|---|
| 2027-01-01 20:21:35 | Hyper Grey | [Event-paced motion hold with causal trend correction](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/fa8b4df5e7f17079b62d8f3c43c0d7bea824c54e) | in evaluation |
| 2026-12-29 13:35:42 | AnasBedr | [TwinTrace - fast and delayed spike projections with integer calibration](https://github.com/AnasBedr/TwinTrace-NEAT/tree/61e542777aae61326b27f9f8506f8ee44720fe5c) | [evaluated](submissions/anasbedr_1/EVALUATION.md) |
| 2026-12-29 09:11:40 | IrajPatel | [V1: Nahata's memory decoder with a lower-power circuit, bit-exact](https://github.com/irajPatel/neat-v1-lowpower-memory-decoder/tree/64d442cb43ccf64dfac3a585f5433f59ecbd21da) | [evaluated](submissions/irajpatel_2/EVALUATION.md) |
| 2026-12-28 15:57:00 | salman\_rks | [Filter bank and one engine for a small ReLU network with a gated recurrent part](https://github.com/MMSalman26/salman-rks-neat-decoder/tree/c7ab512bdc6a0479e77de87db56110fad81a5f48) | [evaluated](submissions/salmanrks_1/EVALUATION.md) |
| 2026-12-27 20:25:59 | BANDPASS\_LEAN | [Lean Bandpass + 2x80-Neuron LIF (20/80/40, DB 2-2-1-1)](https://github.com/kgokul-23/bandpass-lean/tree/30ed855d4d3f3331d5b504589632ed1435fffdf9) | [evaluated](submissions/bandpasslean_1/EVALUATION.md) |
| 2026-12-27 17:32:01 | Hyper Grey | [Sparse recurrent decoder with event-history correction](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/9752893a616a52fc8e54db9407c42106edbc3e5f) | [evaluated](submissions/hypergrey_5/EVALUATION.md) |
| 2026-12-27 15:40:57 | Mingyu Jeong | [Phase-split 15-root clocks + 14-bit ternary FB + 2x80 sparse SNN hybrid](https://github.com/rathmango/neat-decoder-v2/tree/4a840d021171d09212c4e23009f6770f68e46efe) | [evaluated](submissions/mingyujeong_2/EVALUATION.md) |
| 2026-12-27 09:13:00 | Jiachen Li, UT Austin | [filter-bank network with 4-bit float weights, fixed layers used once per bin](https://github.com/utjiachenli2001/neat-spike-decoder/tree/6389f0f3ec9f29412f213f8d89c89f359803c311) | [evaluated](submissions/jiachenli_1/EVALUATION.md) |
| 2026-12-26 16:01:32 | CityU-Optima-Ruoyu | [Current, an event-driven recurrent decoder with causal velocity correction](https://github.com/THUROI0787/neat-current-decoder/tree/19ab4dde058fab5f31358dcbd08f7d3e241150b9) | in evaluation |
| 2026-12-26 14:58:10 | SendaiSpikes | [sparse recurrent SNN 96-240-2, energy-priced spikes, one clock per group](https://github.com/dengzhe-hou/neat-energy-priced-snn/tree/77282632dd740f73eec12f42fcfaae0c9aafce23) | [evaluated](submissions/sendaispikes_1/EVALUATION.md) |
| 2026-12-26 11:12:28 | Nahata, UC San Diego | [Sparse SNN + event-paced filter bank + two gate-free recurrent networks](https://github.com/nahatav/neat-memory-decoder/tree/02d9395bb24a683d9e471bf83247420a2b8280c9) | [evaluated](submissions/nahata_1/EVALUATION.md) |
| 2026-12-25 08:39:39 | Mingyu Jeong | [Sparse QAT hybrid SNN and dual PoT filter bank](https://github.com/rathmango/neat-decoder-v1/tree/d202aae59fc8c0f41cf973616f905b7332cd2084) | [evaluated](submissions/mingyujeong_1/EVALUATION.md) |
| 2026-12-24 03:18:48 | D1 crashouts | [Lean hybrid: 2x80 recurrent SNN + one 20-wide filter bank (KS2, low power)](https://github.com/phoenix1803/neat-d1-decoder/tree/2aadcf2a47f120cf6fc0c1f923cdea2c57f2d575) | [evaluated](submissions/d1crashouts_1/EVALUATION.md) |
| 2026-12-23 20:03:03 | doublemlabs | [Activity-paced hybrid: 2x80 sparse SNN + two event-counting filter banks](https://github.com/doubleMcyber/neat-doublemlabs/tree/ee552fb5721d1dd01e35e52d3641534a577b9200) | [evaluated](submissions/doublemlabs_1/EVALUATION.md) |
| 2026-12-21 20:23:07 | Hyper Grey | [HYPER GREYY](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/5b3c5b5fe9289be00c61120705a9c29a753ccb7f) | [evaluated](submissions/hypergrey_4/EVALUATION.md) |
| 2026-12-21 16:45:52 | KS^2 | [Two-bank hybrid, hold-safe clock gating: 3x80 SNN + two 20-wide filter banks](https://github.com/Krithik4/neat-ks2-decoder/tree/908181237387f12cda8ac7121573dd46411a39a4) | [evaluated](submissions/ks2_2/EVALUATION.md) |
| 2026-12-21 15:20:25 | CityU-Optima-Ruoyu | [MTL: 4-timescale linear filter-bank decoder, multiplier-free](https://github.com/THUROI0787/neat-mtl-decoder/tree/28a37de14044444f48bea00814000383f4230681) | [evaluated](submissions/cityu_1/EVALUATION.md) |
| 2026-12-20 15:17:56 | IrajPatel | [D2: Hyper Grey 3's three-bank decoder trained with sparse connections](https://github.com/irajPatel/neat-d2-irajpatel/tree/77a58fc1a4388fa67afedd5ce01428d17a21e287) | [evaluated](submissions/irajpatel_1/EVALUATION.md) |
| 2026-12-14 11:18:48 | Hyper Grey | [Three-bank directional readout](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/fe948f3140da8b928bf40ca221fbdccd735f38a3) | [evaluated](submissions/hypergrey_3/EVALUATION.md) |
| 2026-12-12 19:26:32 | Hyper Grey | [Three-bank temporal covariance](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/153ff252e521bc1cd52431fe6a814fd003599fe8) | [evaluated](submissions/hypergrey_2/EVALUATION.md) |
| 2026-12-11 18:39:20 | Hyper Grey | [Shared-row hybrid](https://github.com/Pulkit-10-0/hyper-grey-neat/tree/d56e65dee2a3ab99b20990afcbfbac55af15db15) | [evaluated](submissions/hypergrey_1/EVALUATION.md) |
| 2026-12-09 21:19:53 | Bandpass-16 | [Bandpass-16 Deep](https://github.com/Pulkit-10-0/bandpass-16-deep/tree/0ae593495123c6e1ab0f131c363801521d6f7593) | [evaluated](submissions/bandpass16_1/EVALUATION.md) |
| 2026-12-07 00:34:00 | MASIHA | [hybrid: filter-bank network with a dead-band on a lean circuit + 2 sparse SNNs](https://github.com/aminyld/MASIHA/tree/0829bdd2f2ba544d4d19cb6a7d2c856648a9ce3d) | [evaluated](submissions/masiha_3/EVALUATION.md) |
| 2026-12-06 04:07:19 | Akshobhya | [SNN-FB, lower power: 3x80 recurrent SNN + filter-bank PoT net, rebuilt netlists](https://github.com/noahwithoutark22/neat-snnfb-lowpower-akshobhya/tree/64db8d9fa324dc082506ce8ba53dcbb13a9bb921) | [evaluated](submissions/akshobhya_2/EVALUATION.md) |
| 2026-12-05 22:53:00 | MASIHA | [hybrid: 4-bit filter-bank network + two sparse spiking networks, one read-out](https://github.com/aminyld/MASIHA_v2/tree/2c44744915b677c7564fb0bbcecf0516ba866663) | [evaluated](submissions/masiha_2/EVALUATION.md) |
| 2026-12-05 04:57:07 | Akshobhya | [Recurrent SNN 96-256-2: ABC-searched neuron netlists, 7x32 one-hot row select](https://github.com/noahwithoutark22/neat-submission-akshobhya/tree/73fc299e365611bd81da5f418443667d7b5d80c3) | [evaluated](submissions/akshobhya_1/EVALUATION.md) |
| 2026-12-04 15:44:29 | KS^2 | [recurrent SNN 96-256-2, spike-rate-penalised training, shared ROM row decoders](https://github.com/Krithik4/neat-ks2-decoder/tree/c73c9ae706eca5c37befe565fbc017bfe85a3405) | [evaluated](submissions/ks2_1/EVALUATION.md) |
| 2026-12-04 12:26:10 | smallwave | [SNN-FB: 3x80 recurrent SNN + filter-bank PoT net, joint integer read-out](https://github.com/joeldanphilip/neat-submission/tree/346d5d8cbf0ebd22da6f0d815fb40355822236c1) | [evaluated](submissions/smallwave_2/EVALUATION.md) |
| 2026-12-04 08:40:45 | MASIHA | [sparse recurrent SNN 96-288-2, coarse weights, one clock gate per neuron](https://github.com/aminyld/MASIHA/tree/c5b35c09d9e928a38f1308e232e0fb653360b680) | [evaluated](submissions/masiha_1/EVALUATION.md) |
| 2026-12-04 06:59:15 | smallwave | [SNN-3x80: recurrent SNN 96-240-2, three networks of 80, weights x8](https://github.com/joeldanphilip/neat-submission/tree/a119420929f1b074275f77764edafeeb4002406c) | [evaluated](submissions/smallwave_1/EVALUATION.md) |
| 2026-12-03 13:34:19 | J.d'Arc | [GamAM-MLP (Delta-Event PoT3)](https://github.com/bochencs/neat-gamam-pot3/tree/6d2ed863b21c007bbc6e80ac60e2376f36558513) | [evaluated](submissions/jdarc_1/EVALUATION.md) |

## How to read the columns

- **received (UTC)**: when the submission arrived. We judge records in this order.
- **score R²**: the mean R² over the test blocks of the three sessions.
- **power µW**: the average power over the first 5000 test bins, the mean of the three sessions.
- **cells**: the standard cells of the layout, tap and fill cells not counted.
- **area**: the area of the die, with the utilisation at which it was placed.
- **clock**: the clock frequency while the circuit works.

The name of a design links to the note on its evaluation, in the folder of its evaluated files. The note also explains the design in brief.
