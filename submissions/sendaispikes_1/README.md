# A spiking decoder trained with the energy price of its spikes

Entry of team SendaiSpikes to the [NEAT Open Hardware Challenge](https://www.neat-symposium.org/Challenge/).

The circuit decodes two-dimensional finger velocity from the spikes of 96 electrodes. It is a recurrent spiking network of 240 neurons for sky130, placed and routed once for the three recording sessions. It builds on two earlier entries and aims at low power. Its hidden spikes are charged for their energy during training.

| | test R² | power, µW | cells | die, mm² |
|---|---:|---:|---:|---:|
| **this design** (our run of the official scripts) | **0.7360** | **2.70** | 121 211 | 4.17 |
| masiha_1 (official) | 0.7383 | 3.61 | 162 388 | 5.81 |
| smallwave_1 (official) | 0.7309 | 4.46 | 181 432 | 5.28 |
| baseline (official) | 0.7259 | 5.99 | 260 250 | 7.13 |

Our numbers are local measurements and await the evaluation of the organisers. The design is less accurate than masiha_1 by 0.0023 and it does not reach the score of the current record, so it claims no record.

## Where it comes from

Everything we build on is published under Apache-2.0, and so is this entry (`LICENSE`).

- **masiha_1** by MASIHA (aminyld/MASIHA, commit c5b35c09), itself derived from the baseline of the organisers. We took its circuit, its training and export code, its sparse weights with a gradual schedule, its clock gate per neuron and its read-out fit after the high-pass.
- **smallwave_1** by smallwave (joeldanphilip/neat-submission, commit a1194209). We took the topology of three networks of 80 neurons, the weight grid of 8 and the search for the clipping of the read-out weights.
- **ks2_1** by KS^2 (Krithik4/neat-ks2-decoder, commit c73c9ae7) trained with a penalty on the spike rate before us. We used the idea and none of its code. Its penalty acts on the mean rate of a network above a limit and treats all neurons alike.
- **Data** are three sessions of O'Doherty et al., *Nonhuman primate reaching with multichannel sensorimotor cortex electrophysiology*, Zenodo record 583331, CC BY 4.0. They are not included here.

## What we changed

**1. Spikes cost energy in the loss.** We fitted the dynamic energy of the twelve published power measurements of baseline, smallwave_1, ks2_1 and masiha_1. A clock cycle costs about 0.115 nJ and a clocked membrane update about 0.0033 nJ. A hidden spike takes one cycle and updates the neurons it is connected to. The loss therefore gets the term

    λ · Σ_k r_k · (0.115 + 0.0033 · fan-out_k)        with r_k the spikes per bin of neuron k

in nJ per bin, so a neuron with many targets pays more for a spike. λ rises from 0 to 0.008 over the first 30 % of the 4500 steps. The fit is within 15 % on its own twelve points. For a circuit left out of the fit it is off by up to 38 %, so we used it to rank designs of one circuit family and not as a measurement.

**2. One ranking for the zeros of a network.** 70 % of the hidden weights are zero. masiha_1 cuts the smallest weights of every matrix. We rank the input and the recurrent weights of a network together by |w|·sqrt(r / (r + 0.02)), where r is the activity of the row. The validation runs below show no benefit from this change.

**3. One clock per group of neurons.** In masiha_1 the core clock drives the clock gate of every neuron in every active cycle. Here each network of 80 neurons has its own gated clock, which runs only in cycles that may change one of its membranes. It branches from the root clock beside the core clock. The function is unchanged. We did not measure this change by itself.

Everything else, such as the 14-bit membranes, the three read-out integrators with leak shifts 4, 6 and 8, the 8-bit read-out weights and the output high-pass, follows the sources above.

## How the design was chosen

Before training we wrote down five configurations and the rule. All were trained on the training block only and scored with the integer model on the validation block, with the same three seeds (401, 402, 403). Eligible were λ = 0 to 0.030 with our ranking, a validation score of at least 0.7476 and an estimated power of at most 3.6 µW. The lowest estimated power among them would win.

| run | λ | zeros ranked by | validation R² | hidden spikes per bin | estimated µW | |
|---|---:|---|---:|---:|---:|---|
| L0 | 0 | activity | 0.7482 | 12.76 | 3.36 | eligible |
| **L1** | **0.008** | **activity** | **0.7517** | **9.48** | **3.21** | **chosen** |
| L2 | 0.016 | activity | 0.7475 | 7.90 | 3.13 | 0.0001 below the limit |
| L3 | 0.030 | activity | 0.7456 | 6.13 | 3.05 | below the limit |
| M2 | 0.016 | magnitude, as masiha_1 | 0.7524 | 8.00 | 3.06 | control, not eligible |

The energy term does its work. From L0 to L1 the spikes fall by 26 %, and the estimated power falls by 5 %. The gain is small because input events and the fixed cycles of a bin cost most of the energy.

M2 was declared a control before the runs, and it came out better than the chosen design in validation score and in estimated power. With the same λ it scored 0.0050 above L2 and needed fewer membrane updates. We kept the rule and submit L1, and we report that our ranking of the zeros did not help. Every row is one set of seeds, so differences of a few thousandths may be noise.

The shipped network was trained again with the recipe of L1 on the training and validation blocks, as the rules allow. The validation scores above belong to the earlier runs and not to the shipped weights. Only this one frozen design was scored on the test block, and nothing was changed afterwards. The power estimates above also used the number of input events in the public test windows, but no test labels.

## Results of the official scripts on our machine

| session | test bins | test R² (x, y) | power, µW | leakage, µW | clock cycles per bin (power window) |
|---|---:|---:|---:|---:|---:|
| indy_20160622_01 | 132745 | 0.7794 (0.778, 0.781) | 3.154 | 0.446 | 39.0 |
| indy_20160630_01 | 107444 | 0.6606 (0.571, 0.750) | 2.449 | 0.449 | 28.5 |
| indy_20170131_02 | 52116 | 0.7679 (0.774, 0.762) | 2.486 | 0.446 | 29.4 |
| **mean** | | **0.7360** | **2.70** | | |

- The regeneration in the sandbox gave identical files for the three sessions (35 minutes on one core of an Intel Xeon Gold 6126).
- RTL, synthesis view and the integer model agree on every bin of the three test blocks, with no late output. The largest latency is 12.8 µs of the 4 ms allowed.
- The outputs of the routed circuit equal those of the RTL on the 5000 bins of each power window, with no error in the delay annotation.
- The measured power is 16 % below the estimate of 3.21 µW that we used to choose the design. The estimate left out the clock per group, but we did not test whether that explains the difference.
- The layout was accepted at the first attempt at 20 % utilisation, with no routing or power-grid violation. The worst slack over the nine corners is 116.8 ns for setup and 0.155 ns for hold. 1187 nets violate the antenna rule. At the typical corner the clock port and 1069 other pins have slow signal edges, and many more do at the slow corners. The challenge reports both and rejects neither. The layout is not ready for fabrication.
- Empty stream and zero image give an R² of at most 0.000 in every session, as it should be.

## Run it

    pipeline/run_pipeline.sh all <data_dir>

needs Python with NumPy and PyTorch and runs on one CPU thread. `pipeline/snn_train.py` trains the hidden layer, `pipeline/export.py` fits the integer read-out and `pipeline/gen_rtl.py` writes `rtl/gen/<session>/`. `pipeline/check_bitexact.py` compares a simulation with the integer model.

## Limits

- One set of seeds per configuration, three sessions of one monkey.
- The power is a simulation of the routed circuit over the first 5000 test bins at the typical corner, made with our installation of the tools.
- The effects of the clock per group, of fewer neurons and of longer training are not separated from the rest when the design is compared with masiha_1.
