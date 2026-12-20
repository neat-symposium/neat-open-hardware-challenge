# Hyper Grey · Three-bank temporal covariance

This decoder estimates horizontal and vertical finger velocity every 4 ms from the events on 96 electrodes. The same circuit serves all three recordings. Each session loads its input projections, spiking biases, output weights and mixing shifts through the configuration port. The per-axis affine constants are in `submission.json`.

## Design

Three recurrent spiking groups of 80 cells run in parallel with two independently trained filter banks. A filter bank projects 96 event channels onto 20 values with signed four-bit weights. Four causal views of each projection feed hidden layers of 96 and 48 neurons. A neuron sends an update only when its value changes. The thresholds for the four filter views are 2, 2, 1 and 2 integer units. This reduces small updates in the slowest path.

The two banks contribute to a common output dot product before rounding. Filter readout traces use leak shifts 0, 4 and 7. Spiking readout traces use 3 and 5. The filter accumulators retain 29 bits. The exporter checks coefficient bounds. Each filter ROM shares row decoding across groups of up to 24 columns. The spiking path also uses shared row decoding and a bound on each neuron's positive membrane voltage.

## Training

The base recurrent model uses seeds 801, 802 and 803. After 3,000 updates, the trainer starts a 400-step refinement from its moving-average weights with a new Adam state. Every refinement step rounds the input and recurrent weights directly to the deployed grid of multiples of eight. The two filter banks use seeds 2 and 17 with 2,400 updates each.

The readout groups the different time traces of a single neuron when fitting coefficients. An independent ridge penalty charges separately for each trace. Here, off-diagonal terms use 97% of the measured covariance of those traces, which lets the readout combine related signals while regularizing the total contribution from each neuron. A lower bound of 3% of the median active variance within each tap and bank helps prevent rarely active features from consuming the available integer range.

Training and validation are both used for the final fit. Each is replayed separately from reset. The fit samples every fourth bin and weights the 12 time windows toward recent data. A single formula scales the filter and spiking penalties with the number of available fitting bins in the recording. See [recipe.py](pipeline/recipe.py) for the schedule and [fit.py](pipeline/fit.py) for the exact computation. All fitting, including the affine calibration, uses permitted labels only. Local comparisons among frozen settings included test scores, as permitted by [the training rules](https://github.com/neat-symposium/neat-open-hardware-challenge/blob/main/RULES.md#5-training-rules).

## What we learned

On our local Mac build, the earlier two-filter model scored 0.768892 mean test R². After fitting the related time traces together, refining the spiking weights on the circuit's integer grid and adjusting the filter thresholds, the score rose to 0.775412. Both axes improved in all three recordings. January 31 contributed the most, with a session gain of 0.012623.

We kept the same spiking weights and refitted the readout at two thresholds for the slowest filter trace. The local score rose from 0.774938 at one unit to 0.775412 at two units. The higher threshold also avoids small updates. The effect on routed power remains unmeasured.

## Reproduction

Use the challenge Python environment and its masked data directory. Run the following from this directory.

```sh
NEAT_PYTHON=/path/to/python3 pipeline/run_pipeline.sh all /path/to/data/sandbox
```

The train command produces fresh model files in `models/`. Generate writes the configuration image and headers under `rtl/gen/<session>/` and the session affine in `submission.json`. The generated headers are common across sessions. The image uses base addresses 0x0000 for the first bank, 0x0400 for the spiking path, 0x0800 for mixing and 0x0c00 for the second bank. The training procedure requires no network access or stored checkpoint. Floating-point training can yield different weights across CPU families.

## Attribution

The implementation adapts Apache-2.0 work from [Akshobhya's 3×80 SNN](https://github.com/noahwithoutark22/neat-snnfb-lowpower-akshobhya/tree/64db8d9fa324dc082506ce8ba53dcbb13a9bb921), which builds on [smallwave’s SNN-FB](https://github.com/joeldanphilip/neat-submission/tree/346d5d8cbf0ebd22da6f0d815fb40355822236c1), and [MASIHA's event-driven hybrid](https://github.com/aminyld/MASIHA/tree/0829bdd2f2ba544d4d19cb6a7d2c856648a9ce3d). The spiking training code comes from smallwave through Akshobhya. The recurrent architecture traces back to the [NEAT baseline](https://github.com/neat-symposium/neat-open-hardware-challenge/tree/main/submissions/baseline). The filter trainer derives from [J.d'Arc's GamAM-MLP](https://github.com/bochencs/neat-gamam-pot3/tree/6d2ed863b21c007bbc6e80ac60e2376f36558513).

Hyper Grey combines two filter banks with the three spiking groups, changes the readout timing, trains on the deployed spiking grid, fits a joint temporal covariance penalty, and shares row decoding within the filter ROMs.

## Qualification

Results on a local build depend on its training platform. The organizers retrain the network and score the regenerated circuit. Physical layout acceptance, routed equivalence and average routed power remain unverified locally.
