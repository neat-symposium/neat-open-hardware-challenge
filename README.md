# NEAT Open Hardware Challenge

**Build the most accurate brain-signal decoder that runs on 10 microwatts.**

A brain-machine interface reads the activity of neurons in the motor cortex and decodes the movement a person
intends, for example to steer a cursor or a prosthetic hand. Today the decoder runs on a computer outside the body.
Inside an implant it has to work on very little power, because an implant must not warm the tissue around it and
should run for years. We set the budget at 10 µW, about what the amplifiers of a few electrodes take: a decoder at
this level adds almost nothing to an implant. On an open 130 nm process this budget is hard to meet. The network and
the circuit have to be designed together, and that is what this challenge is about.

You design the decoder as a digital circuit, in Verilog. A fixed flow of open tools places and routes it: it turns
your Verilog into a layout, in which every gate has its place and every wire its path. We measure the power on this
layout, in simulation. Nothing is manufactured, and you can run every tool at home. If you are new to circuit
design, the [word list](FAQ.md#words-used-in-this-repository) explains our terms.

- **In:** the spikes of 96 electrodes in the motor cortex of a monkey that reaches for targets (public recordings).
- **Out:** the velocity of its finger, every 4 ms.
- **Limit:** 10 µW on average, measured on the placed and routed circuit.
- **Score:** the accuracy R² between the decoded and the recorded velocity, averaged over three recording
  sessions. 1 is a perfect decoder, and 0 is no better than always giving the mean velocity. It is computed as in
  NeuroBench [1].

![The spikes of 96 electrodes enter the circuit, and the velocity of the finger leaves it](figures/task.png)

*Two seconds of test data. Over all test data of the three sessions the baseline reaches R² 0.726.*

**The record to beat** is on the [leaderboard page](LEADERBOARD.md). Our baseline, a spiking neural network of 256
neurons, set the first one: R² 0.726 at 5.99 µW. Beat the current record by 0.01, or match its score with 10 % less
power, and your team holds the record.

**What you can win.** Every new record can win a gift card worth EUR 200, as long as the budget of our sponsor
lasts. The [leaderboard](LEADERBOARD.md) says whether prizes are still awarded. Record holders are invited to present
at the next NEAT symposium. Every team with an eligible entry is invited as co-author of the summary paper of the
challenge.

**Three ways in.**

- You are new to the task: copy the starter design in [`submission_template/`](submission_template/) and improve
  it. It is a linear decoder of 8 000 standard cells. It reaches R² 0.408 at 0.6 µW, trains in 20 seconds, and its
  whole evaluation takes half an hour.
- You know machine learning: keep the circuit generator of a baseline and train a better network.
- You know circuits: keep the network of the baseline and build a circuit that needs less power.

**Who can take part.** Anyone, alone or in a team, from any country. The challenge opens on 1 December 2026 and has
no deadline.

**What you need.** A PC with Linux. A first result takes Icarus Verilog (the simulator), Python, 5 GB of disk and
less than half an hour. Place and route also takes LibreLane (the open tool that runs it) and the PDK (the files
that describe the 130 nm process): 8 GB more disk, and 8 GB of memory for a small design. The evaluation of a
design like the baseline needs 24 GB of memory and 27 GB more disk. A GPU is not needed.

**Start here:** [quick start](#quick-start) · [the rules in one page](RULES.md#the-rules-in-one-page) ·
[leaderboard](LEADERBOARD.md) · [questions and answers](FAQ.md) ·
[words we use](FAQ.md#words-used-in-this-repository) ·
[ask us](https://github.com/neat-symposium/neat-open-hardware-challenge/discussions)

The challenge is part of the [NEAT symposium](https://www.neat-symposium.org) (Netherlands Embedded AI
Technologies). [Who we are](#who-we-are).

## How an entry is evaluated

You send us the link to a public git repository with your circuit and the code that trains it. We do four main
things with it, using the scripts of this repository. You can run every one of them at home first.

```mermaid
flowchart LR
  A["Your repository<br/>training code and Verilog"] --> B["1. We train again<br/>without the test data"]
  B --> C["2. Simulation<br/>all test data: R²"]
  C --> D["3. Place and route<br/>fixed open flow"]
  D --> E["4. Simulation of the routed circuit<br/>20 s per recording: power"]
  E --> F["Leaderboard<br/>at most 10 µW, ranked by R²"]
```

1. We train your network again on our computer, without the test data. The result of this run is what counts.
2. We simulate your circuit on the test block of each session, the last quarter of the recording. This gives the
   accuracy.
3. We place and route your circuit with a fixed open flow on the SkyWater 130 nm process.
4. We simulate the routed circuit on 20 seconds of each recording. The circuit gets its inputs at the pace of the
   recording, one bin every 4 ms. This gives the power.

An entry that stays within 10 µW and passes the checks is listed on the [leaderboard](LEADERBOARD.md).
[RULES.md](RULES.md) has every step and check (section 8), and [INTERFACE.md](INTERFACE.md) the ports of the circuit.

## Quick start

### A first result (a laptop is enough)

1. **Get the repository.** The scripts run on Linux.
   ```bash
   git clone https://github.com/neat-symposium/neat-open-hardware-challenge && cd neat-open-hardware-challenge
   ```
2. **Install Icarus Verilog and Python**, steps 1 and 2 of [`env/SETUP.md`](env/SETUP.md) (about ten minutes), then
   `source env/env.sh`. Run this line again in every new terminal. It sets `$NEAT_PYTHON`, the Python of the
   repository, which the commands below use.
3. **Get the data.**
   ```bash
   data/download.sh     # the three recordings from Zenodo, 1.5 GB
   data/make_all.sh     # prepares them, a few seconds
   ```
4. **Train the starter design and score it** (20 seconds):
   ```bash
   cp -r submission_template mysub
   mysub/pipeline/run_pipeline.sh all data/prepared
   "$NEAT_PYTHON" mysub/pipeline/score_model.py data/prepared --test
   ```
   The last line is `mean test R² 0.4081`, the score of the starter design. This is where you start.
5. **Simulate its circuit** on the first 200 bins of one test block (2 seconds):
   ```bash
   S=indy_20170131_02
   tb/run_rtl.sh mysub $S data/streams/$S/test_full.hex work/first 200
   "$NEAT_PYTHON" mysub/pipeline/check_bitexact.py $S data/prepared/$S.npz work/first/out.txt
   ```
   The simulation prints `PASS: 200 bins, real time met` and the check with `BIT-EXACT`: the circuit gives the
   same numbers as its model in Python.
6. **See the record.** Run the baseline on the first 5000 bins of one test block. These are 20 seconds of the
   recording, and the simulation takes about four minutes:
   ```bash
   B=submissions/baseline S=indy_20160630_01
   tb/run_rtl.sh $B $S data/streams/$S/test_w5000.hex work/baseline_5000
   "$NEAT_PYTHON" tb/score.py $B/submission.json $S data/prepared/$S.npz work/baseline_5000/out.txt
   ```
   The second command prints the R² of this window, about 0.56. The score of 0.726 is the mean over the whole test
   blocks of the three sessions.

### Your own design

7. **Make it yours.** `mysub/` is a linear decoder with its training code, small enough to read in an hour.
   [Its README](submission_template/README.md) explains it and lists what to try first. You can also start from a
   baseline. The [alternative baseline](submissions/alternative_baseline/) is trained with PyTorch and is the easier
   one to change. The [baseline](submissions/baseline/) holds the record and is an expert design.
8. **Work in Python first.** Every design in this repository has a model in Python that gives the outputs of the
   circuit bit for bit. Change the network there, compare the versions on the validation block in seconds, and
   confirm the result in the simulator as in step 5. A simulation of a whole test block takes minutes for the
   starter design and up to two hours for the baseline.

### Place and route (a workstation)

9. **Install LibreLane and the PDK**, steps 3 and 4 of [`env/SETUP.md`](env/SETUP.md).
10. **Place, route and measure:**
    ```bash
    flow/harden.sh  mysub indy_20160630_01 work/h630                            # place and route
    flow/measure.sh mysub indy_20160630_01 work/h630/runs/accepted work/m630    # the power of one session
    evaluate/evaluate.sh mysub work/eval                                        # everything, as we run it
    ```
    The second command simulates the routed circuit on 20 seconds of the session and writes the power to
    `work/m630/measure.json` (`p_total_uW`). The limit of 10 µW applies to the mean of the three sessions. The third
    command runs the whole evaluation and writes `work/eval/report.md`. On our computer it takes half an hour for
    the starter design and 17 hours for the baseline. The
    [page of the starter design](submission_template/README.md#run-it) gives every command with its time and with
    what it prints.
11. **Submit.** Your submission is a public git repository of its own, under an open licence. It holds the contents
    of `mysub/`, with `submission.json` at the top. It is not a fork of this repository. Before you push, write the
    names of your team and of your design into `submission.json`, replace its `notes`, and replace `README.md` by
    your own description.
    ```bash
    cd mysub
    git init -b main && git add . && git commit -m "our first submission"
    git remote add origin <the address of your new, empty, public repository>
    git push -u origin main
    git rev-parse HEAD     # the commit hash that you send us
    ```
    Send the address and the commit hash to info@neat-symposium.org. We check the files of your repository and add
    your submission to the queue on the [leaderboard page](LEADERBOARD.md). If something is missing, we tell you as
    soon as possible. We start the evaluations in the order in which the submissions arrive
    ([what happens then](FAQ.md#the-evaluation)).

## What is in this repository

| Path | Contents |
|---|---|
| [`RULES.md`](RULES.md), [`FAQ.md`](FAQ.md) | the rules, and answers to common questions |
| [`INTERFACE.md`](INTERFACE.md) | the ports and the protocol of the circuit |
| [`LEADERBOARD.md`](LEADERBOARD.md) | the records, every other eligible entry, and the submissions we received |
| [`submission_template/`](submission_template/) | the starter design, and the files of a submission |
| [`submissions/`](submissions/) | every evaluated entry with its files and its report; our two baselines |
| [`TIPS.md`](TIPS.md) | ten tips for your design, and where the power of our designs goes |
| [`LESSONS_ALGORITHM.md`](LESSONS_ALGORITHM.md), [`LESSONS_HARDWARE.md`](LESSONS_HARDWARE.md) | what the entries taught us about networks and training, and about low-power circuits |
| [`env/`](env/SETUP.md) | how to install the tools |
| [`data/`](data/README.md) | download and preparation of the recordings |
| [`tb/`](tb/README.md) | the testbench, the simulation script and the scoring |
| [`flow/`](flow/README.md) | the fixed place-and-route flow and the power measurement |
| [`evaluate/`](evaluate/README.md) | what to run before you submit, and what we run on a submission |
| `leaderboard/`, `figures/` | the data behind the leaderboard page; the figures and their scripts |

## The same numbers at home

The flow and the measurement give the same numbers on every run with the same tool versions. Install the versions of
[`env/SETUP.md`](env/SETUP.md) and your numbers match ours. Our numbers are the official ones.
[`flow/README.md`](flow/README.md) describes the one small exception we know.

## Who we are

The challenge is part of the [NEAT symposium](https://www.neat-symposium.org), a community event on embedded AI
technologies in the Netherlands. Amirreza Yousefzadeh (University of Twente) leads it on behalf of the organising
committee of NEAT, answers the questions and runs the evaluations.

## Questions

Ask in the [Discussions](https://github.com/neat-symposium/neat-open-hardware-challenge/discussions) of this repository,
so that every team sees every answer. [FAQ.md](FAQ.md) collects the common ones. Submissions and anything private go to
info@neat-symposium.org.

## Timeline

- **1 December 2026:** the challenge opens.
- **Any time after that:** you submit. We confirm, list and evaluate the submissions in the order in which they
  arrive. We aim to finish each within two weeks of its e-mail. This is a best effort, not a promise.
- **When a record is final:** the committee decides on its prize. A record is final once every submission
  that arrived before it has been evaluated.
- **At the next NEAT symposium:** record holders are invited to present. The last symposium was on 19 June 2026 in
  Utrecht; the date of the next one will be on its website.
- **Once enough entries have come in:** we write the summary paper, with every team that has an eligible entry
  invited as co-author.

## References

References 2 and 4 describe the task and the recordings, 6 and 7 are published decoders on these recordings, 8 lists
the tools of the flow, and 9 holds general guidelines for these tools: optional, and not written for this challenge.

1. J. Yik et al., "The NeuroBench framework for benchmarking neuromorphic computing algorithms and systems,"
   *Nature Communications* 16, 1545 (2025); arXiv:2304.04640. Code and leaderboard:
   https://github.com/NeuroBench/neurobench and https://github.com/NeuroBench/neurobench/blob/main/leaderboard.rst
2. B. Zhou, P.-S. V. Sun, J. Yik, C. Frenkel, V. J. Reddi and A. Basu, "Grand challenge on neural decoding for
   motor control of non-human primates," *2024 IEEE Biomedical Circuits and Systems Conference (BioCAS)*, IEEE,
   2024. doi:10.1109/BioCAS61083.2024.10798373
3. J. E. O'Doherty, M. M. B. Cardoso, J. G. Makin and P. N. Sabes, "Nonhuman primate reaching with multichannel
   sensorimotor cortex electrophysiology," Zenodo, 2017. https://doi.org/10.5281/zenodo.583331 (CC-BY 4.0)
4. J. G. Makin, J. E. O'Doherty, M. M. B. Cardoso and P. N. Sabes, "Superior arm-movement decoding from cortex
   with a new, unsupervised-learning algorithm," *Journal of Neural Engineering* 15(2), 026010, 2018.
5. A. Yousefzadeh et al., *sky130-snn-bmi*: an open, reproducible study of event-driven spiking BMI decoders on
   the SkyWater 130 nm PDK, from which this challenge takes its flow, its measurement method and the techniques of
   its baselines. https://github.com/AmirrezaYousefzadeh/sky130-snn-bmi
6. T. Liu, J. Gygax, J. Rossbroich, Y. Chua, S. Zhang and F. Zenke, "Decoding finger velocity from cortical spike
   trains with recurrent spiking neural networks," *2024 IEEE BioCAS*, 2024; arXiv:2409.01762.
7. F. Rivelli, M. Popov, C. S. Kouzinopoulos and G. Tang, "Adaptively pruned spiking neural networks for
   energy-efficient intracortical neural decoding," 2025; arXiv:2504.11568.
8. LibreLane (https://github.com/librelane/librelane), the SkyWater open PDK (https://github.com/google/skywater-pdk)
   and OpenSTA (https://github.com/parallaxsw/OpenSTA), the open tools of the flow.
9. A. Yousefzadeh, *flow_notes*: general recommendations and guidelines for open-source hardware tools on the
   SkyWater 130 nm and ASAP7 processes, written for engineers and for AI agents.
   https://github.com/AmirrezaYousefzadeh/flow_notes

## Licence and credit

Apache-2.0 (`LICENSE`), except the files of the SRAM22 memory block in `flow/macros/sram22_2048x32m8w8/` and its
layout in the release `macro-views-v1`, which are BSD-3-Clause (`flow/macros/sram22_2048x32m8w8/LICENSE`, from
ucb-substrate/sram22_sky130_macros). The teams' entries stored in `submissions/<id>/` keep their own licences; the
two baselines there and the starter design are part of this repository. The data are by O'Doherty, Cardoso, Makin
and Sabes [3] (CC-BY 4.0). The task follows NeuroBench [1], and `data/prepare_data.py` is a port of NeuroBench's
loader (Apache-2.0). The flow and the measurement method come from the sky130-snn-bmi study [5].

## Sponsor

The challenge is supported by [4TU.NIRICT](https://www.4tu.nl/nirict/), the Netherlands Institute for Research on
ICT of the Dutch universities of technology.
