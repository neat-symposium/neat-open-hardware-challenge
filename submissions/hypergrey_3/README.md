# Hyper Grey · Three-bank directional readout

This decoder estimates horizontal and vertical finger velocity every 4 ms from the events on 96 electrodes. The same circuit serves all three recordings. Each session loads its input projections, spiking biases, output weights and mixing shifts through the configuration port. The per-axis affine constants are in `submission.json`.

## Design

Three spiking groups start with 80 cells each and run in parallel with two independently trained filter banks. A filter bank projects 96 event channels onto 20 values with signed four-bit weights. Four causal views of each projection feed hidden layers of 96 and 48 neurons. A neuron sends an update only when its value changes. The thresholds for the four filter views are 2, 2, 1 and 2 integer units. This reduces small updates in the slowest path.

The two banks contribute to a common output dot product before rounding. Filter readout traces use leak shifts 0, 4 and 7. Spiking readout traces use 3 and 5. The filter accumulators retain 29 bits. The exporter checks coefficient bounds. Each filter ROM shares row decoding across groups of up to 24 columns. The spiking path also uses shared row decoding and a bound on each neuron's positive membrane voltage.

## Training

The base recurrent model uses seeds 801, 802 and 803. After 3,000 updates, the trainer starts a 400-step refinement from its moving-average weights with a new Adam state. Every refinement step rounds the input and recurrent weights directly to the deployed grid of multiples of eight. The two filter banks use seeds 2 and 17 with 2,400 updates each.

The readout groups the different time traces of a single neuron when fitting coefficients. An independent ridge penalty charges separately for each trace. Here, off-diagonal terms use 97% of the measured covariance of those traces, which lets the readout combine related signals while regularizing the total contribution from each neuron. A lower bound of 3% of the median active variance within each tap and bank helps prevent rarely active features from consuming the available integer range.

Training and validation are both used for the final fit. Each is replayed separately from reset. The fit samples every fourth bin and weights the 12 time windows toward recent data. A single formula scales the filter and spiking penalties with the number of available fitting bins in the recording. See [recipe.py](pipeline/recipe.py) for the schedule and [fit.py](pipeline/fit.py) for the exact computation. All fitting, including the affine calibration, uses permitted labels only. Local comparisons among frozen settings included test scores, as permitted by [the training rules](https://github.com/neat-symposium/neat-open-hardware-challenge/blob/main/RULES.md#5-training-rules).

## Directional readout

The training loss and the per-neuron penalty depend on the number of available fitting bins. In the longest recording (over 350,000 bins), high-variance units receive a smaller penalty multiplier. The loss for X emphasizes horizontal movements and the loss for Y emphasizes vertical movements. Both use the standardized training velocities. Their direction contrast is the difference of squared X and Y velocities divided by the sum of those squares plus 0.4. The directional moments are normalized to the original sample weight and mixed at 35% with opposite signs for the two outputs.

For 160,001 to 350,000 bins the fit strengthens the penalty by a factor of 1.6. Spiking cells with stronger feature-to-velocity covariance receive a lower relative penalty. With fewer bins the original temporal covariance fit is retained. All of these changes apply during training. The circuit receives only the two fitted output tables, per-session input settings and calibration.

## Sparse implementation

The trainer fits the output on the unpruned model. It counts spikes on the permitted training and validation streams, restarting the model at each block. It disconnects neurons that never fired in any of the three sessions. Next it removes recurrent weights with integer magnitude up to 8 and retains the other biases and input weights. The generator omits the disconnected neurons and shares common row selections among ROM outputs. All three sessions use the same mask and weights.

## Filter implementation

Each bank updates 20 projection channels with five lanes over four cycles. Each channel owns its five filter states and four output bytes. The bank clears the input accumulator only after all four groups finish. The two banks run concurrently. Both share the same spiking readout timing and a single circuit handles the three sessions.

Configuration clocks operate on complete projection rows and output words. During inference, each hidden accumulator updates its six low bits on every active row. A group clocks its ten high bits when the next value can change them. For magnitudes below 16, the largest synaptic step is 60, so an upper change toggles bit 6. Larger magnitudes and reset always enable the high bits.

The first hidden activation in both banks is rounded to the nearest multiple of two before saturation. The joint readout is refitted with these quantized activations. The rounding reduces small changes sent to the second hidden layer.

## Accumulator implementation

The synthesis branch uses full-adder cells in the 16-bit accumulator. The behavioral expression stays unchanged. A Boolean equivalence check covers every input magnitude, sign, weight code, previous sum and reset value. Reduced cell count alone does not establish a reduction in physical area or power.

Hyper Grey also uses full adders in the membrane update where the generated upper bound permits a single clamp. Each filter lane computes the signed sum of state, input and negative decay with a carry-save stage followed by carry propagation. This changes the synthesis implementation while retaining every state width, shift and clock schedule.

## Local checks

The compact control scored 0.776742 on the three public test recordings. This version reached 0.777310 after fitting normalization, weights and output calibration on training and validation data. Multiple fixed recipes were compared using the public scores. The final schedule reflects those comparisons. The test recordings supply no inputs or labels to the training pipeline.

All 292,305 test bins and 15,000 empty bins matched in the local fixed-point, behavioral and synthesis simulations. No bin missed the functional deadline. A masked offline rebuild from earlier hidden checkpoints reproduced the refinement, output fit and generated configuration. A full cold run on a different CPU could produce different weights.

Local SKY130 synthesis used 193,207 cells. The controller and filter update counts were unchanged over 5,000 test bins per session. Final layout, routed timing, routed output agreement and mean power have yet to be verified.

## Reproduction

Use the challenge Python environment and its masked data directory. Run the following from this directory.

```sh
NEAT_PYTHON=/path/to/python3 pipeline/run_pipeline.sh all /path/to/data/sandbox
```

The train command produces fresh model files in `models/`. Generate writes the configuration image and headers under `rtl/gen/<session>/` and the session affine in `submission.json`. The generated headers are common across sessions. The image uses base addresses 0x0000 for the first bank, 0x0400 for the spiking path, 0x0800 for mixing and 0x0c00 for the second bank. The training procedure requires no network access or stored checkpoint. Floating-point training can yield different weights across CPU families.

## Attribution

The implementation adapts Apache-2.0 work from [Akshobhya's 3×80 SNN](https://github.com/noahwithoutark22/neat-snnfb-lowpower-akshobhya/tree/64db8d9fa324dc082506ce8ba53dcbb13a9bb921), which builds on [smallwave’s SNN-FB](https://github.com/joeldanphilip/neat-submission/tree/346d5d8cbf0ebd22da6f0d815fb40355822236c1), and [MASIHA's event-driven hybrid](https://github.com/aminyld/MASIHA/tree/0829bdd2f2ba544d4d19cb6a7d2c856648a9ce3d). The spiking training code comes from smallwave through Akshobhya. The recurrent architecture traces back to the [NEAT baseline](https://github.com/neat-symposium/neat-open-hardware-challenge/tree/main/submissions/baseline). The filter trainer derives from [J.d'Arc's GamAM-MLP](https://github.com/bochencs/neat-gamam-pot3/tree/6d2ed863b21c007bbc6e80ac60e2376f36558513).

Hyper Grey adds pruning and ROM logic sharing to its two-filter build. That build combines two filter banks with the three spiking groups, changes the readout timing, trains on the deployed spiking grid, fits a joint temporal covariance penalty, and shares row decoding within the filter ROMs.

## Qualification

Results on a local build depend on its training platform. The organizers retrain the network and score the regenerated circuit. Physical layout acceptance, routed equivalence and average routed power remain unverified locally.
