# Hyper Grey

## Sparse recurrent decoder with event-history correction

The circuit decodes two velocity features from ordered 4 ms bins of electrode spikes. Its base combines two spiking populations, an event-paced filter and three sparse recurrent branches. A causal forest refines the native output. A compact observer and an event-history branch then apply two integer corrections. The largest history counters hold their high-word clocks when the update cannot change those bits. All three sessions use the same hardwired circuit and load their parameters through the configuration port.

The training pipeline runs on CPU using the organizer’s masked recordings and pinned Python environment. It fits the native networks and exact integer readouts, trains the software teachers, fits the forest and both correction heads, and writes the generated RTL and each session’s packed configuration. The software teachers are used during training. The models only see current and previous bins at inference. The recipe restricts fitted parameters to the ranges and features supported by the circuit.

The included files were regenerated from a clean Mac CPU run on the masked recordings. Full fixed-point replay scored 0.791722361 mean R² across 292,305 held-out bins. The exporter derives the optimized arithmetic masks from each newly fitted memory network, and short Icarus checks verify the resulting RTL against the fixed-point decoder. A clean run on the evaluator’s Linux platform, routed timing and routed power remain to be verified.

The inherited core is based on Valmik Nahata’s Apache-2.0 submission. Nahata’s filter and spiking networks build on the open doublemlabs implementation. The licence accompanies the source. [Nahata’s pinned source](https://github.com/nahatav/neat-memory-decoder/tree/02d9395bb24a683d9e471bf83247420a2b8280c9) · [doublemlabs’ decoder](https://github.com/doubleMcyber/neat-doublemlabs/tree/ee552fb)

The RTL retains the component-level attribution to MASIHA, KS², smallwave and J.d’Arc’s GamAM-MLP. [NEAT’s evaluated entries](https://github.com/neat-symposium/neat-open-hardware-challenge/blob/main/LEADERBOARD.md)
