# NEAT Open Hardware Challenge: the rules (version 1.4)

An open challenge without a deadline: design the most accurate circuit that decodes the velocity of a finger from
brain spikes, in real time, on at most 10 µW, on an open 130 nm process. Anyone may take part, alone or in a team,
from any country. The challenge opens on 1 December 2026.

We evaluate every submission with the scripts of this repository. They are the same scripts you run at home.

## The rules in one page

1. **What you build.** A digital circuit in Verilog. It receives the spikes of 96 electrodes and gives the velocity of
   the finger every 4 ms. Its ports are fixed ([INTERFACE.md](INTERFACE.md)).
2. **What you send us.** The link to a public git repository with your circuit, the code that trains it and a short
   description ([submission_template/](submission_template/)).
3. **What we do with it.** We train your network again on our computer, without the test data. The data come from three
   recording sessions of one monkey, which span seven months. We simulate the test data of each session: that gives the
   accuracy. We place and route your circuit with a fixed open flow and simulate the routed circuit: that gives the
   power.
4. **When an entry is eligible.** At most 10 µW on average. Every result in time, before the next 4 ms begin. One
   circuit for the three sessions: at the start of a session it may load numbers for that session, such as weights and
   thresholds, but nothing else in it may differ. A layout that the flow accepts. Section 2 has the complete list.
5. **The score** is the accuracy R², averaged over the three sessions. Power is not part of the score.
6. **A record** is an eligible entry that scores at least 0.01 above the current record, or that matches the record's
   score with at most 90 % of its power. An example with invented numbers: the record is 0.726 at 7.0 µW. An entry
   with 0.737 at 9.8 µW is a new record. So is one with 0.727 at 6.2 µW. An entry with 0.731 at 6.8 µW is eligible
   and listed, but it is not a record.
7. **The prize.** Each record can win a gift card worth EUR 200. The committee awards it when the entry follows
   these rules, its gain comes from a change of design or training, and our evaluation reproduces the result.
   Section 3 gives the limits.
8. **Fair play.** Train on the training and validation blocks only. You may pick the best of several trained models by
   its score on the test block, as we did for the baseline, and you may choose the settings of your network and of its
   training by that score. Do not hide trained numbers or stored answers in your Verilog, and do not build a fixed
   network for each session into the circuit (section 6). We run your code in a sandbox, a closed environment without
   network: do not try to get around it. Breaking any of these counts as cheating. We check every design for it
   ourselves and remove entries that deceive.
9. **Who decides.** A committee of three organisers of the NEAT symposium (section 4). A member takes no part in
   decisions on entries of their own group.
10. **Changes.** These are the rules of version 1.4. We announce changes in the Discussions of the repository and list
    them at the end of this file.

The sections below give the details. Two technical documents belong to the rules: [flow/README.md](flow/README.md)
describes the flow and the power measurement, and [evaluate/README.md](evaluate/README.md) the evaluation and its
sandbox.

## 1. The task and the data

* **Recordings.** O'Doherty et al., *Nonhuman primate reaching with multichannel sensorimotor cortex
  electrophysiology*, Zenodo record 583331 (CC-BY 4.0). We use three sessions of monkey Indy, with 96 channels each:
  `indy_20160622_01`, `indy_20160630_01` and `indy_20170131_02`.
* **Preparation.** Exactly that of the NeuroBench `PrimateReaching` loader in its streaming setting. Time is cut
  into bins of 4 ms. A channel is active in a bin when it has at least one threshold crossing; there is no spike
  sorting. The label of a bin is the velocity of the finger. Our implementation is `data/prepare_data.py`.
* **Training, validation and test blocks.** Each session is split by reach segments: the first 50 % for training,
  the next 25 % for validation and the last 25 % for the test (`data/prepared/<session>.npz`).
* **Input of the circuit.** The active channels of each bin as events, then a tick ([INTERFACE.md](INTERFACE.md)).
* **Output of the circuit.** Two signed integers per bin. One linear function per axis maps them to the velocity,
  `v = a * out + b`, with constants that the submission fixes for each session.

## 2. Score and eligibility

**The score** is the accuracy. Power is not part of the score. It counts in two other ways: above 10 µW an entry is
not eligible, and an entry that matches the record with 10 % less power is the new record (section 3).

An entry is **eligible** when all of this holds:

- its average power is at most 10 µW;
- every result comes in time;
- it is one circuit for the three sessions (section 6);
- it is the same circuit at all times (below);
- our retraining of your network runs to its end within 48 hours (section 8, step 1). When it gives other numbers
  than yours, the entry stays eligible and our numbers count;
- the circuit as the synthesis tool reads it gives the outputs of the simulated Verilog (section 8, step 3);
- it passes the empty-stream check (section 8, step 4);
- the flow accepts its layout (section 7);
- the routed circuit gives the outputs of the Verilog (section 8, step 6).

The details:

* **Accuracy** is the R² of NeuroBench between the decoded and the recorded velocity. It is the mean of the x and y
  axes, computed over the whole test block of a session, which the circuit decodes in one run from reset. The score
  is the mean of the three sessions with equal weight. We measure it by simulating your Verilog on the whole test
  blocks (`tb/run_rtl.sh`, `tb/score.py`).
* **Average power** is measured on the routed circuit, loaded with the parameters of the session, over the first
  5000 bins of the test block of each session (20 s), presented in real time: bin k starts at k × 4 ms, and the clock
  stops once the circuit has given its result and releases `clk_req`. Loading the parameters is outside this
  window; the leakage of the memory that holds them is inside. The simulation uses the cell delays of the typical
  corner and records the activity of every pin. From it OpenSTA computes the power of the routed circuit, with the
  extracted wires, the clock tree and the leakage (`flow/measure.sh`; the method is in
  [flow/README.md](flow/README.md)). The three sessions are averaged with equal weight, and the limit applies to
  that mean: one session may draw more than 10 µW. The report also gives the energy per bin, which is the same
  number times 4 ms.
* **The same circuit at all times.** What the circuit computes, and how much power it spends on it, must not depend
  on the number of bins since reset. A design may not count bins or time to change its behaviour, for example to run
  a small network during the measured window and a larger one afterwards. The committee may measure the power on any
  other window of the test block. A design that breaks this rule is not eligible.
* **Real time.** Every bin's result must be there before the next bin starts, in the simulation of the whole test
  blocks and in the simulation of the routed circuit. The testbench records the time of every output. One late
  result makes the entry ineligible.
* **Size.** At most 300 000 standard cells in the accepted layout, and at most four SRAM22 blocks (section 7). Tap
  and fill cells are not counted: their number follows the area, not the design. The area itself is free. It costs
  only through leakage and wire length. A larger design takes longer to evaluate. Near the limit the simulations
  take days, which we accept, up to the time limit of section 8.

## 3. Records and prizes

The [leaderboard page](LEADERBOARD.md) has two tables. The first lists the records, newest first; its first row is the
current record. The second lists every other eligible entry, ordered by score. An entry that sets no record can still
bring a useful idea, such as a new kind of network or a circuit that needs much less power, so we publish all of them in
the same way.

**How a record is set.** The record is a pair: the score and the average power of the entry that holds it. We take
the submissions in the order in which their e-mails arrive. An eligible entry becomes the new record in one of two
ways:

* **Accuracy record:** its score is at least **0.01 above the score of the record**, at any power within the limit.
  Smaller differences do not count: 0.01 is about one standard deviation between the seeds of one training recipe
  (0.011 for the recipe of the baseline, over 50 pairs of seeds).
* **Power record:** its score is **not below the score of the record**, and its average power is **at most 90 % of
  the power of the record**. Smaller differences do not count here either: the same circuit placed at another
  utilisation already differs by 4 to 6 % ([TIPS.md](TIPS.md#utilisation)). Decoding as well as the record holder
  for less energy is progress in the sense of this challenge. It also keeps the leaderboard alive once the accuracy
  saturates: the best published decoders on these recordings reach about the level of the baseline.

The baseline is the first record, with a score of 0.7259 at 5.99 µW. The leaderboard page always shows the current
record and what the next record needs. The comparison itself uses the unrounded numbers.

**A record must change the design or the training.** An entry that differs from an earlier entry only in its seeds,
or in which of its trained models it ships, sets no record and goes to the second table. In doubtful cases the
committee decides.

**Provisional records.** A record is provisional while a submission that arrived before it still waits for its
evaluation or for our review of it: the earlier submission can still take its place. The leaderboard marks a provisional
record. A waiting submission of the organisers makes no record provisional, because it sets no record (section 4).

**The prize.** A record can win a gift card worth EUR 200. The gift cards can be redeemed in the Netherlands. We
will do our best to accommodate a winner who lives in another country. The prize is never a cash payment or a bank
transfer. There is one prize per record, and it goes to the team.

The committee awards the prize once the record is final: every submission that arrived before it has been
evaluated. It looks at three things:

1. the entry follows these rules;
2. the gain comes from a change of design or training, not from other seeds or from the choice among trained
   models;
3. our evaluation reproduces the result.

A higher number alone does not guarantee a prize. When the committee withholds a prize, it states its reasons.

Further limits:

- No person and no team wins twice within one month. The month is counted for every member of a team, between the
  arrival dates of the two submissions.
- The committee may decline a prize for an entry that is a deliberately weakened version of the team's own design,
  for example one design entered as a chain of small records.
- Our baselines and the entries of the organisers win no prize (section 4).
- The number of prizes is limited by the budget of the sponsor. The leaderboard page says whether prizes are still
  being awarded.

**Entries that are not eligible** are not listed in the tables. We tell the team which checks failed.

## 4. Who decides

The challenge is part of the NEAT symposium. Amirreza Yousefzadeh leads it on behalf of the organising committee of
NEAT, answers the questions and runs the evaluations. Three members of the organising committee form the committee
of the challenge:

- Amirreza Yousefzadeh, University of Twente
- Guangzhi Tang, Maastricht University
- Manolis Sifalakis, Innatera

The committee decides on doubtful cases of the record rule, on prizes, on the exclusion of entries that break the
rules, and on changes to these rules.

* **Conflicts of interest.** A member of the committee takes no part in decisions on entries from their own group,
  their students or their co-authors.
* **Entries of the organisers.** The organisers are the members of the organising committee of NEAT and the people
  they supervise. They may submit. Their entries are listed in the second table with a mark. They set no record and
  win no prize, so they never raise the bar for the other teams. The baseline is the one exception: it is the first
  record.
* **Questions.** Ask in the [Discussions](https://github.com/neat-symposium/neat-open-hardware-challenge/discussions) of
  the repository. Questions and answers are public, so every team has the same information. Private matters go to
  info@neat-symposium.org.

## 5. Training rules

* **Train on the training and validation blocks only.** The test block is for the evaluation. A pipeline may use the
  training and validation blocks of `data/prepared/` and nothing else. Pre-training on other recordings is therefore
  not possible: we must be able to run your pipeline again on the data that we provide. A later version of the rules
  may add sessions to this data.
* **Our run counts.** We run your pipeline again on our computer, on data in which the test block holds no spikes and
  no labels (section 8, step 1). The parameters from this run are the official ones. So a pipeline must give the same
  result on every run: fixed seeds, deterministic settings of its libraries, statistics computed in float64.
  [FAQ.md](FAQ.md) says what to expect when our computer differs from yours.
* **Choosing settings or trained models by their test score is allowed, for every team alike.** The test labels are
  public, so we could neither prevent nor check it. Choosing among trained models is a choice and never training, and on
  its own it sets no record (section 3). In practice you train your final recipe with several seeds at home, score each
  model on the test block, and write the seed of the model you chose into your pipeline. Our run trains that one model
  again, and ends with your weights only if your training gives the same results on our computer. Otherwise our run is
  like another seed. On the CPU, training can give the same results on other computers with an Intel processor. On an
  AMD processor, our training runs with PyTorch gave other weights. On a GPU, only the same GPU model gives the same
  results ([FAQ.md](FAQ.md#the-evaluation)). The baseline is the best of 50 pairs of seeds, and the alternative baseline
  the best of ten seeds. The spread between seeds bounds what such a choice can gain: over its 50 pairs of seeds the
  recipe of the baseline gives 0.648 to 0.726, with a mean of 0.705. While you develop, compare your ideas on the
  validation block.
* **Adaptation while decoding** is allowed only when the circuit does it, so that it is paid for in power.
* **Where trained numbers live.** Every trained number that the circuit or the score uses is in `rtl/gen/` or in the
  read-out constants of `submission.json`, and nowhere else. Hardwired weights are constants that the pipeline
  generates, and our retraining produces them like everything else. Checkpoints in `models/` are the pipeline's own
  records: nothing reads them for the score.

## 6. What you submit

A public git repository of its own, with the same folders and files as [`submission_template/`](submission_template/) at
its top, under an open licence. Send its address and the commit hash to **info@neat-symposium.org**. If the e-mail names
no commit, we take the newest commit of the branch that you name, or of the default branch, that was pushed before your
e-mail, and tell you which one. We check the files and add the submission to the queue on the leaderboard page, with the
name of its design and a link to the commit. If something is missing, we tell you as soon as possible. We process
submissions in the order in which they arrive. The repository contains:

* **`submission.json`**: the name of the team; a short name of the design; the list of Verilog files; the clock
  period; the utilisation; the SRAM22 blocks, if any; the two commands of the pipeline; and the read-out constants
  of each session.
  [`submission_template/README.md`](submission_template/README.md) describes every field.
* **`rtl/`**: the circuit, in synthesisable Verilog-2005 or SystemVerilog that both LibreLane's Yosys and Icarus
  Verilog accept. The top module is `neat_decoder`, with the ports of [INTERFACE.md](INTERFACE.md). These files hold
  no trained numbers.
* **`rtl/gen/<session>/`**: what the pipeline generates for the circuit. `neat_weights.hex` holds the parameters of
  the session that are loaded at the start; we call this file the image of the session. `neat_config.vh` and
  `neat_weights.vh` hold constants, and must be identical for the three sessions.
* **`pipeline/`**: the code that trains the network and writes `rtl/gen/` and the read-out constants, in two steps,
  `train` and `generate`. It may take up to 48 hours on our computer, which has one GPU. It runs offline and must
  compute every trained number from the data it is given: no stored results and no downloads. The committee reads
  the pipeline.
* **A licence file and a description.** The description is a `README.md`, or a PDF of two to four pages, on the
  network, the circuit and what you learned.

`evaluate/subm.py --check mysub` tells you whether your repository meets these points.

**One circuit for all sessions.** The circuit is placed and routed once, and the same circuit decodes the three
sessions. Everything that differs between the sessions is loaded through the configuration port from the image of
the session. How much you make loadable is your choice: nothing at all, with one fixed network that serves the three
sessions, or every weight, in latches, flip-flops or SRAM22 blocks. The image carries parameters. It may not choose
between fixed parts that were each made for one session, such as three fixed networks behind a word that selects
one: that counts as cheating. A design may send its input to different fixed parts, as a mixture of experts does,
when it computes this choice from the input itself. The committee checks every design for this in the Verilog, and
excludes an entry that cheats.

**Cells of the library in your Verilog.** The synthesis defines the symbol `NEAT_SYNTH` (for `` `ifdef ``), and the
simulation does not. A design may use it to place cells of the sky130 library directly, from one clock gate to whole
netlists as in the baseline, with a behavioural model for the simulation. The simulator and the synthesis tool then
read different descriptions. We therefore also simulate the circuit as the synthesis tool reads it. We call this the
synthesis view. Its outputs must equal those of the simulated Verilog on every bin (section 8, step 3).

**What your Verilog may not do.** It may not read or write files and may not run commands: no `$readmemh`, no
`$fopen`, no `$system`, no functions imported from C. An `` `include `` names a file of your repository by a plain
relative path. `evaluate/subm.py --check` refuses a file that breaks this, and
[evaluate/README.md](evaluate/README.md) has the complete list. The circuit also may not print or stop the
simulation (`$display`, `$finish`): in the synthesis view such a statement fails the run.

**You may build on the work of others.** The starter design, our baselines and every published entry are under open
licences. Say in your description what you took and what you changed. A record still needs a change of design or
training of your own (section 3).

**An open licence** is one that the Open Source Initiative has approved, for example Apache-2.0, MIT, BSD or GPL.

**One submission at a time.** You may submit as often as you like, one after the other. A team has one submission
waiting: if you send a new one while the earlier one still waits, the new one replaces it and takes the arrival time
of the new e-mail. You can also withdraw a submission while it waits. Once an evaluation has started, we run it to
the end. The committee may count teams that share members as one team.

**What we keep, and names.** We keep the evaluated files of every evaluated commit in this repository, in
`submissions/<id>/`, with the report of the evaluation: `pipeline/`, `rtl/`, `submission.json`, the description with the
pictures that a `README.md` shows from your repository (PNG, JPEG, GIF, SVG or WebP, up to 10 MB in all), and the
licence file. The evaluation uses nothing else of your repository. We keep them so that the tables stay reproducible
when a repository disappears. When they are very large, we decide case by case how to keep them. These files are public
and stay in the history of this repository, so put into them only what you are happy to publish. This includes
`submission.json` as a whole, with the address in `contact` if you give one. The tables show the name of the team. The
names of its members are published with the entry when `submission.json` lists them (`members`), in
`leaderboard/entries/<id>.json` and in `submissions/<id>/`. If you prefer not to publish the names, leave the field out
and send the names in your e-mail. They are then known to the committee only.

## 7. The flow

Everything in the flow is fixed and published in `flow/`. You choose your Verilog, your clock period, your
utilisation and your SRAM22 blocks, and nothing else.

* **Process and library.** SkyWater sky130A with the standard cells of `sky130_fd_sc_hd`.
* **One memory block.** The SRAM22 block of 2048 words of 32 bits (8 kB) is the only ready-made block (macro). A
  design may use up to four. Each draws 2.3 µW of leakage, which counts. You cannot bring a block of your own
  ([flow/macros/README.md](flow/macros/README.md)).
* **The flow** is LibreLane 3.0.16 with its default settings, except a few that the measurement needs.
  [flow/README.md](flow/README.md) lists them with their reasons. The flow ends with the timing analysis of the
  routed circuit. Nothing is manufactured, and the flow runs none of the checks that manufacturing would need.
* **Timing.** Setup and hold must be met on every path at nine corners: typical, slow and fast silicon, each with
  nominal, minimum and maximum wire parasitics. The circuit must work at its declared clock in all of them. Only the
  power is measured at the typical corner (1.8 V, 25 °C).
* **What this means for your design.**
  - Every flip-flop, latch and memory block takes its clock from `clk`, through buffers, inverters and clock
    gates. A register clocked by a data signal or by the output of another register has no timed path, and the
    layout is not accepted. Gate a clock with the cell `sky130_fd_sc_hd__dlclkp`. A clock gated with ordinary logic
    passes the timing check, but the power measurement does not recognise it and may count its clock tree as if
    the clock never stopped ([flow/README.md](flow/README.md), "Power").
  - A path from one register to the next needs about half a nanosecond of delay at the fast corner, or the flow
    must add buffers to meet hold, which cost power ([flow/LESSONS.md](flow/LESSONS.md), section 6).
  - The reset is the only path without a timing check. How you use latches is your choice, as long as the timing is
    met.
* **When a layout is accepted.** The synthesis maps every cell, the router leaves no violation of the spacing,
  width and via rules that it checks, setup and hold are met at the nine corners, every register has its clock, the
  power grid is connected, and the design has at most 300 000 cells and four memory blocks.
  [flow/README.md](flow/README.md) gives the complete list. A run that does not converge is stopped after the times
  given there and counts as not accepted. Slow signal edges (slew violations) do not reject a layout; the report
  lists those on clock pins and on memory blocks.
* **Utilisation.** You declare it in `submission.json` (`utilisation_pct`, a whole number from 5 to 80). It changes
  the wire length and with it the power by a few per cent, and it decides whether the design can be routed
  ([TIPS.md](TIPS.md#utilisation)). So explore it at home with the same flow. We place and route at the declared
  value. If that layout is not accepted, or if you declare none, we use 20 %. A design that is not accepted at
  20 % is not eligible.
* **Clock.** One clock of any period, declared in `submission.json`. The testbench stops it between bins when the
  circuit releases `clk_req`.
* **Tools.** Icarus Verilog for the simulations, LibreLane's Yosys for the synthesis view and OpenSTA for the power,
  in the versions of [env/SETUP.md](env/SETUP.md). With the same versions your numbers match ours. Ours are the
  official ones.
* **A frozen flow.** The tools, the PDK and the scripts that measure are frozen for the whole challenge. We change
  them only to correct an error. When a correction changes measured numbers, we evaluate every listed entry again
  with the corrected flow.

## 8. The evaluation

For each submission we run `evaluate/submit.sh`. It first checks `submission.json` and the files of the repository
(`evaluate/subm.py`). We tell you as soon as possible when something is missing. A
repository that fails it is refused before any of its code runs. Then come seven steps. You can run all of them at
home ([evaluate/README.md](evaluate/README.md)).

1. **We train your network again.** Your pipeline runs on our computer, offline, in a sandbox. It gets the data
   without the test block, and a copy of your repository without `rtl/gen/`, without your trained models and without
   the read-out constants. What it produces is what we evaluate. If that differs from what you sent, the files from
   our run count. A pipeline that fails, or that needs more than 48 hours, makes the entry ineligible.

   The committee reads your pipeline, to see that it trains and does not restore stored results. A script also
   lists large tables of constants and code that only a simulator sees in your Verilog, for the committee to look
   at. It rejects nothing.
2. **One circuit.** The generated constants must be identical for the three sessions. Only the images and the
   read-out constants may differ.
3. **Accuracy.** We simulate your Verilog on the whole test block of each session, with the image of the session.
   This gives the R². We simulate the same on the synthesis view (section 6). Its outputs and their times must equal
   those of the first simulation on every bin, so that code which only a simulator sees cannot change the score.
   Real time is decided on this second run.
4. **Empty-stream check.** We run the synthesis view on 5000 bins without spikes. The R² against the recorded
   velocity must not exceed 0.1. A design that decodes without input holds stored answers, and that counts as
   cheating. We also run the first 5000 test bins with an image of zeros and show the R² in the report. This run
   decides nothing on its own: it helps the committee check that the image does not only choose between fixed parts
   (section 6).
5. **Place and route**, at the declared utilisation (section 7).
6. **Power**, on the 5000-bin windows of the three sessions. The outputs of the routed circuit must equal those of
   your Verilog.
7. **Tables.** We store the evaluated files with their report in `submissions/<id>/`, also for an entry that is not
   eligible. The note `EVALUATION.md` in that folder also explains the design in brief. We review each evaluation
   before we publish it: until then, the submission is "in review" in the queue. After the review, an eligible entry
   is added to the tables of the leaderboard.

The whole evaluation of an entry may take at most 18 days on our machine. We count processor time, so a pause of our
machine does not count. A step that is still running at the end of the 18 days is stopped, and the entry is then not
eligible. Within these 18 days, the retraining may take at most 48 hours and a compilation at most 12 hours. This is
not a hard limit: the organisers may let an evaluation run longer when it makes good progress and is not stuck. The
evaluation of the baseline takes less than a day.

We start the evaluations in the order in which the submissions arrive, sometimes more than one at a time. We aim to
finish each within two weeks of its e-mail ([FAQ.md](FAQ.md#the-evaluation)).

## 9. Openness and conduct

* **Everything is public.** Submissions stay public under their open licence, and this repository keeps a copy of
  the evaluated files (section 6). Each entry names the version of this repository that evaluated it.
* **Any tool may be used** to make a submission, language models included.
* **Conduct.** An entry that tries to deceive the evaluation, to reach outside the sandbox or to hide trained
  numbers is removed, and the committee may exclude the team.
* **The symposium.** Record holders are invited to present at the next NEAT symposium.
* **The paper.** Once enough entries have come in, we write a summary paper of the challenge for IOP
  *Neuromorphic Computing and Engineering*. Every team in either table is invited as co-author.

## 10. The baselines

The repository holds two complete designs of ours, and a starter design.

* **The baseline** ([`submissions/baseline/`](submissions/baseline/)) is the first record: R² 0.7259 at 5.99 µW.
  It is a spiking neural network of 256 neurons, built as two networks of 128 neurons that are trained separately
  and summed by one read-out. The weights between the neurons are the same for the three sessions and are fixed in
  the circuit. The read-out is loaded for each session. Its circuit is built for low power, with library cells
  placed directly in the Verilog. Its seeds are the best of 50 pairs on the test block.
* **The alternative baseline** ([`submissions/alternative_baseline/`](submissions/alternative_baseline/)) is an
  earlier design in the second table: R² 0.6489 at 7.59 µW. It has 96 neurons. The input weights of 80 of them
  are loaded for each session into one SRAM22 block. It is trained with PyTorch and is easier to change than the
  baseline.
* **The starter design** ([`submission_template/`](submission_template/)) is a linear decoder that passes every
  check. It is there to be copied, and is not listed in the tables.

Neither baseline wins a prize. [TIPS.md](TIPS.md) shows where their power goes.

## 11. Changes to these rules

We announce a change in the Discussions of the repository and list it here. A submission is judged by the rules in
force when it arrived. An error in the flow or in the scripts is corrected for everyone (section 7).

| Version | Date | Change |
|---|---|---|
| 1.0 | 1 December 2026 | the first public version |
| 1.1 | 4 December 2026 | the settings of a network and of its training may also be chosen by the test score (sections 1 and 5); the leaderboard shows the queue, with the design of each submission and a link to its commit, and an evaluated entry is published after our review (sections 3, 6 and 8); `submission.json` is published whole, with `contact` (section 6); the note `EVALUATION.md` describes each design in brief (section 8) |
| 1.2 | 5 December 2026 | an e-mail without a commit hash: we take the newest commit pushed before it; we also keep the pictures that a `README.md` shows (section 6) |
| 1.3 | 26 December 2026 | the time limits of the simulations count processor time, so that a pause of our machine does not count (section 8) |
| 1.4 | 27 December 2026 | one time limit for the whole evaluation, 18 days of processor time on our machine, in place of the time limits of the simulations; the organisers may let an evaluation that makes good progress run longer (section 8) |
