# Lessons from the entries: networks and training

This file collects what the entries of the NEAT Open Hardware Challenge taught us about the decoder itself: the kind
of network, its training and its read-out. The circuits are in [LESSONS_HARDWARE.md](LESSONS_HARDWARE.md).

**Covers:** the 29 team entries and our 3 own designs published up to 1 January 2027. The last entry covered is
the second of IrajPatel. Entries that are still in evaluation are not in this file.

**Where the numbers come from.** Each statement carries one of three marks.

- **[M]** We measured it in our evaluation. Scores and power are ours, from the published result files.
- **[T]** The team reports it from its own test. We quote it from our published note and did not repeat it.
- **[O]** It comes from our own designs: the baseline, the alternative baseline and the starter design.

Every entry named here has a note with the details: see [the entries](#the-entries) at the end of this file.

**Small differences mean little.** Ten seeds of the baseline's recipe gave a standard deviation of 0.0095 in R²
[O]. The rules let a team choose seeds and settings by the test score. So a gap of a few thousandths between two
entries is weak evidence. The strongest evidence is a pair of entries that differ in one thing, and we name such
pairs.

## The task in short

The circuit receives the spikes of 96 electrodes and gives the velocity of the hand in x and y every 4 ms. There are
3 recording sessions. One circuit must serve all three, with a small image of numbers loaded for each session. The
score is the mean R² of the three test blocks. The second session is the hardest for every one of the 30 evaluated
designs: the record scores 0.851, 0.737 and 0.829 in the three sessions [M].

## The chain of records

| arrived | entry | R² | power µW | what changed in the decoder |
|---|---|---|---|---|
| 27 Nov | baseline | 0.7259 | 5.99 | 2 recurrent spiking networks of 128 neurons, weights shared and fixed |
| 3 Dec | J.d'Arc | 0.7447 | 6.37 | input projection per session, fixed filter bank, shared integer network |
| 4 Dec | smallwave, 2nd | 0.7614 | 8.69 | spiking networks and a filter-bank network together, one read-out |
| 6 Dec | Akshobhya, 2nd | 0.7614 | 7.56 | the same decoder, a better circuit |
| 7 Dec | MASIHA, 3rd | 0.7625 | 5.20 | the same kind of hybrid, a dead-band, a leaner circuit |
| 21 Dec | KS^2, 2nd | 0.7756 | 7.48 | the network of Hyper Grey's 3rd entry: 3 spiking networks, 2 filter banks, a grouped read-out, pruning |
| 23 Dec | doublemlabs | 0.7766 | 4.06 | filter banks that step only when enough events have arrived |
| 26 Dec | Nahata, UC San Diego | 0.7933 | 9.64 | 2 small recurrent networks that step on event counts |
| 28 Dec | salman\_rks | 0.8058 | 7.37 | a ReLU network and gated recurrent units on one filter bank, one engine for both |

Five steps raised the score: the filter-bank network (+0.019), the hybrid (+0.017), the larger hybrid with a better
read-out (+0.013), the recurrent networks (+0.017) and the gated recurrent units (+0.013). The other three records
kept the score and cut the power. The last record is provisional while a submission that arrived before it is still
in evaluation.

## Lessons

### 1. Adapt the input to the session, and share the network

The baseline shares its hidden weights and adapts only a bias row and the read-out to a session. J.d'Arc turned this
round. A small matrix, loaded for each session, maps the 96 electrodes onto 20 common channels, and one fixed network
does the rest. Both designs load about the same number of bytes. The whole design scored 0.019 above the baseline,
and the gain came from the first two sessions [M]. The team did not test each of its ideas alone.

- 4 bits per weight are enough for this matrix. MASIHA went from 6 bits to 4. In its tests this and more weight on
  recent data even added about 0.002 [T].
- It also works much smaller. Jiachen Li maps the 96 electrodes onto 8 signals and reaches 0.6810 [M].
- A matrix shared by the sessions and fixed in the circuit works too: smallwave's hybrid set a record with it [M].
  MASIHA's hybrid with a loaded matrix scored 0.0014 more, which is within the noise.

### 2. Keep the memory in fixed leaky filters at several time scales

A leaky filter is a shift and an add, and it needs no training. Every strong entry since J.d'Arc has a bank of them.

- 4 time scales from about 30 ms to about 1 s on each channel are the common choice. doublemlabs uses 5.
- Even a linear decoder gains from them. With 4 time scales in place of 1, CityU-Optima-Ruoyu's linear decoder scores
  0.4966, against 0.408 for the starter design [M]. AnasBedr's second, delayed path per channel gave 0.4724 [M].
- Keep the remainder of each shift, so that weak signals are not lost to rounding (J.d'Arc).
- A very slow filter of about 8 s, subtracted from the others, removes drift. BANDPASS\_LEAN matched MASIHA's score
  with it on smaller networks, in a circuit with 9 % fewer cells [M]. The team did not test the filter alone.

### 3. A small hidden layer buys the most accuracy per µW

In Jiachen Li's validation runs, linear decoders on the filters reach about 0.54, and a hidden layer of 16 units takes
the score to 0.695 [T]. Our test score of this entry is 0.6810 at 0.47 µW [M]. Bandpass-16's second layer and faster
filters raised its score from 0.6365 to 0.6778 [T].

Along the frontier of score against power, the price of accuracy rises fast [M]:

| entry | R² | power µW |
|---|---|---|
| Jiachen Li, UT Austin | 0.6810 | 0.47 |
| SendaiSpikes | 0.7360 | 2.70 |
| Mingyu Jeong, 2nd | 0.7766 | 3.38 |
| salman\_rks | 0.8058 | 7.37 |

Every other eligible entry is matched or beaten by one of these four in both score and power. The last 0.029 of score
costs 4.0 µW.

### 4. Join decoders of different kinds with one read-out

A spiking network and a filter-bank network make different errors. One read-out over both decodes better than either.
This is the idea behind every record since smallwave's.

- smallwave, over 8 seeds: the spiking part alone 0.740, with the joint read-out 0.759 [T].
- MASIHA: the filter-bank network alone 0.7448, the three spiking networks of its first entry 0.7383, the hybrid
  with two of them 0.7628 [T].
- Nahata, on the test block before the read-out was rounded: the parts taken from doublemlabs 0.773, the new
  recurrent networks 0.777, all four parts 0.794 [T].
- salman\_rks: networks of one kind stop near 0.80, however many are averaged, and a recurrent part beside the ReLU
  network brought 0.806 [T].

Fit the joint read-out by ridge regression on the exact integer outputs of the circuit's model, on the training and
validation blocks.

### 5. More of the same kind gives little

- A second filter bank adds 0.0034 and costs about 2 µW (KS^2) [T].
- D1 crashouts removed one of 2 filter banks and one of 3 spiking networks from KS^2's record. The score fell by
  0.006 and the power by 44 % [M].
- doublemlabs matched the score of KS^2's 3 + 2 hybrid with 2 sparse spiking networks and 2 filter banks [M].
- Under the limit of 300 000 cells, MASIHA found no room for a third spiking network in its hybrid.

### 6. Coarse and sparse weights are cheap in accuracy

- **Powers of two.** The filter-bank networks use the weights 0, ±1, ±2 and ±4, so every product is a shift. In
  doublemlabs' trained filter banks the hidden weights are only −4, 0 and +4 [M]. Jiachen Li allows the magnitudes
  1, 2, 3, 4, 6, 8 and 12, which need at most two shifted copies.
- **A coarse grid** for the spiking weights, multiples of 8 or 16. MASIHA measured a cost of 0.006 [T].
- **Most weights at zero.** With three quarters of the spiking weights at zero, MASIHA measured a cost of
  0.006 [T]. IrajPatel trained Hyper Grey's third entry with 75 % of the input weights, 50 % of the recurrent weights
  and half of the hidden weights of the filter banks at zero. On our computer and with the same seeds this cost
  0.0046 [M]. This is the cleanest pair we have.
- **How to prune.** Set the smallest weights to zero during the training, and let their share grow from zero over the
  first seven tenths of the steps. Ranking the weights by more than their size brought no gain (SendaiSpikes) [T].
- **Remove what is dead.** After the training, neurons without weights or without spikes on the training and
  validation blocks are left out: 14 of 240 in Hyper Grey's third entry, 52 of 240 with KS^2's penalty on spikes, 26
  of 160 for doublemlabs [M].

A longer training, a third network or a wider read-out wins the lost accuracy back, as in MASIHA's first entry.

### 7. Train with the arithmetic of the circuit

- **Rounding in the loop.** Train with the rounded weights and the integer activations in the forward pass.
- **Steps on the grid.** After the normal training, 400 to 600 more steps with the hidden weights held on the grid
  that the circuit stores (Hyper Grey, Mingyu Jeong).
- **The rules of the circuit in the training.** doublemlabs trains its filter banks with the stepping rule of the
  circuit, and gives them an input that fires once per bin so that a bank knows how long ago it last stepped.
- **A model in Python that equals the circuit bit for bit.** Every entry has one. The read-out is fitted to its
  outputs, and the Verilog only has to confirm it.
- **No saturation in training that the circuit does not have.** Train at widths where nothing saturates, then check
  the circuit's own widths with the integer model [O]. Several teams prove from the weights that a register cannot
  overflow, and then drop its upper limit.

### 8. Make the activity a target of the training

In these circuits every hidden spike costs a clock cycle, so fewer spikes mean less power.

- **A penalty on spikes.** KS^2 lets the loss grow with the square of the spikes above 3 per bin. The network then
  fires about 45 % fewer hidden spikes, scores 0.011 above the baseline and draws 21 % less power [M]. On 15 other
  pairs of seeds the recipe beat the baseline's on the validation block each time [T].
- **A price in energy.** SendaiSpikes adds to the loss the energy that a spike is expected to cost. In its validation
  runs this cut the hidden spikes by 26 % [T].
- **A dead-band.** MASIHA passes a filter signal on only when it has moved two steps. The first layer then takes 4 to
  6 signals per bin, not 13 to 16, at a cost of 0.0001 in R² [T].
- **Steps on demand.** doublemlabs' filter banks do a full step only when the count of input events reaches a
  threshold, 4 times the mean number of events per bin. A bank then steps in 22 to 26 % of the bins. The entry scored
  0.0010 above the record with 46 % less power [M]. salman\_rks loads such thresholds for each session. A denser pace
  gave it 0.0002 more for about 1 µW [T].

### 9. Recurrent networks that step on events

Nahata put 2 small recurrent networks in place of one filter bank. Each takes a step when its count of events reaches
a threshold, about every 6 or 8 bins. In a step, 32 weighted sums with 4 leaky filters each feed a layer of about 100
rectified units, and a second layer reads the first and its own last output. There are no gates and no products of
two signals. The weights are 0 or ±1, ±2 or ±4 times a power of two, and three quarters of them are zero.

This gave +0.0166, as much as the first hybrid gave, and most of it in the second and third sessions: +0.027 and
+0.020 [M]. Our retraining gave other networks, as other seeds would, and the same score. So the gain does not hang
on one lucky pair of seeds [M]. The price is power: 2.4 times that of the record before it.

salman\_rks went one step further with gates. Beside a ReLU network of 160 and 64 units, 96 gated recurrent units
with a reset gate and an update gate read the same filter bank. Their gates are small tables, and their sums are
divided by the total of their input layer. One read-out mixes the two parts. The entry scored 0.0126 above Nahata's
record, higher in every session, with 24 % less power [M]. Our retraining gave the team's files bit for bit [M].

### 10. The read-out carries several small gains

- Several leaky traces of each signal with different leaks, and a slow high-pass against drift (baseline, J.d'Arc).
- A ridge penalty that treats the time traces of one neuron as a group, with a strength that depends on the number of
  bins of the session (Hyper Grey). With training on the grid and a dead-band, this gave +0.0065 [T].
- More weight on recent bins. MASIHA weighs the last bin up to 4 times the first. With the 4-bit inputs this gave
  about 0.002 [T].
- Rounding with care. KS^2 rounds the read-out weights one at a time and passes each error on to the weights not yet
  rounded. smallwave tries 7 ranges for the 8-bit weights of each session and axis.
- For a linear decoder, fit once more on the training and validation blocks together after the strength of the ridge
  is chosen. CityU-Optima-Ruoyu gained about 0.03 [T].

### 11. What did not help

- **A new read-out fit alone.** Hyper Grey's first entry: +0.0004 [M].
- **A new recipe on the same networks.** Mingyu Jeong's first entry scored 0.005 below Hyper Grey's third [M].
- **A penalty on spikes on top of the large hybrid.** From 0.7748 to 0.7756, within the spread of seeds [M].
- **Corrections on top of the decoder.** Hyper Grey's fifth entry adds a forest of decision trees, an observer and an
  event-history branch. By the pipeline's own measures on the validation block they add at most 0.0003, 0.00005 and
  0.00001. The Verilog scored 0.7960, 0.0027 above the record [M]. The entry also has a third recurrent network, whose
  gain nobody measured. The layout had 341 257 cells and was rejected, so the entry is not eligible.
- **Three networks of 80 instead of two of 128.** smallwave's first entry: +0.005, within the spread of seeds [M].

### 12. Choosing and reporting

The rules allow a choice by the test score, and many teams used it: the best of 50 pairs of seeds, or 2 of 12 trained
networks of each kind. Such a choice can be worth as much as a real change. Three ways to show that a gain is real:

- repeat it on other seeds and score on the validation block, as KS^2 reports for 15 pairs;
- write the rule of the choice down before training, as SendaiSpikes reports;
- choose every setting on the validation block before the test block is scored, as Jiachen Li reports.

Report the spread of a recipe over many seeds. Three seeds of the baseline suggested 0.017, ten gave 0.0095 [O].

### 13. A training that others can repeat

Our retraining gave the team's files bit for bit for 22 of the 29 entries [M]. For 6 of the others our computer gave
other weights. Where we know the reason, the team had trained on another kind of processor, such as an AMD processor
or a Mac. Our scores of these 6 differ from the teams' own by 0.0001 to 0.004. The seventh, IrajPatel's second entry,
keeps Nahata's training and came with the numbers of Nahata's own files. Our retraining gave the trained numbers of
our evaluation of Nahata's entry bit for bit, so on one computer the training repeats [M]. What made a training
repeatable:

- fixed seeds, one thread, and every switch for deterministic algorithms set;
- pinned versions of the libraries, here torch 2.2.2 and numpy 1.26.4;
- statistics such as mean and standard deviation in float64, then rounded: float32 sums depend on the memory
  layout [O];
- a pipeline that makes every trained number from the data in one run.

Training is cheap. Where our notes give a time, it is from under a minute for the linear decoders to 81 minutes
for the largest entry, mostly on one CPU thread [M].

## The entries

Every team entry behind this file has a note. It gives the numbers of the entry, what the committee checked and where
its parts come from, and it links to the full report of the evaluation.

| team | entries, in the order of arrival |
|---|---|
| J.d'Arc | [1st](submissions/jdarc_1/EVALUATION.md) |
| smallwave | [1st](submissions/smallwave_1/EVALUATION.md), [2nd](submissions/smallwave_2/EVALUATION.md) |
| MASIHA | [1st](submissions/masiha_1/EVALUATION.md), [2nd](submissions/masiha_2/EVALUATION.md), [3rd](submissions/masiha_3/EVALUATION.md) |
| KS^2 | [1st](submissions/ks2_1/EVALUATION.md), [2nd](submissions/ks2_2/EVALUATION.md) |
| Akshobhya | [1st](submissions/akshobhya_1/EVALUATION.md), [2nd](submissions/akshobhya_2/EVALUATION.md) |
| Bandpass-16 | [1st](submissions/bandpass16_1/EVALUATION.md) |
| Hyper Grey | [1st](submissions/hypergrey_1/EVALUATION.md), [2nd](submissions/hypergrey_2/EVALUATION.md), [3rd](submissions/hypergrey_3/EVALUATION.md), [4th](submissions/hypergrey_4/EVALUATION.md), [5th](submissions/hypergrey_5/EVALUATION.md) |
| IrajPatel | [1st](submissions/irajpatel_1/EVALUATION.md), [2nd](submissions/irajpatel_2/EVALUATION.md) |
| CityU-Optima-Ruoyu | [1st](submissions/cityu_1/EVALUATION.md) |
| doublemlabs | [1st](submissions/doublemlabs_1/EVALUATION.md) |
| D1 crashouts | [1st](submissions/d1crashouts_1/EVALUATION.md) |
| Mingyu Jeong | [1st](submissions/mingyujeong_1/EVALUATION.md), [2nd](submissions/mingyujeong_2/EVALUATION.md) |
| Nahata, UC San Diego | [1st](submissions/nahata_1/EVALUATION.md) |
| SendaiSpikes | [1st](submissions/sendaispikes_1/EVALUATION.md) |
| Jiachen Li, UT Austin | [1st](submissions/jiachenli_1/EVALUATION.md) |
| BANDPASS\_LEAN | [1st](submissions/bandpasslean_1/EVALUATION.md) |
| salman\_rks | [1st](submissions/salmanrks_1/EVALUATION.md) |
| AnasBedr | [1st](submissions/anasbedr_1/EVALUATION.md) |

Our own designs are the [baseline](submissions/baseline/README.md), the
[alternative baseline](submissions/alternative_baseline/README.md) and the
[starter design](submission_template/README.md).

## Changes of this file

- 31 December 2026: first version, from the 27 team entries and 3 own designs published up to 30 December 2026.
- 1 January 2027: the first entry of salman\_rks, a new record. Changed: the chain of records, the frontier, and
  lessons 4, 8, 9 and 13.
- 1 January 2027: the second entry of IrajPatel. Changed: lesson 13.
