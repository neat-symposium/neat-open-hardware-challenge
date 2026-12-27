# The evaluation

This folder holds what we run on a submission. You run the same scripts on your own design before you send it.
This document belongs to the rules ([RULES.md](../RULES.md), section 8).

## Before you submit

Four commands, from the cheapest to the most expensive. `mysub` is your submission, at any path.

| Command | What it tells you | How long |
|---|---|---|
| `evaluate/subm.py --check mysub` | whether `submission.json`, the folders and files, and the Verilog are accepted, whether the licence file and the description are there, and which pictures of `README.md` we would not keep | seconds |
| `evaluate/evaluate.sh mysub work/eval --skip-flow` | the score, real time and every check that needs no layout (it needs LibreLane and the PDK, for the synthesis view) | as long as the simulations of the three test blocks |
| `evaluate/regenerate.sh mysub work/regen` | our retraining: whether your pipeline reproduces your files, in the sandbox, on data without the test block | as long as your training |
| `evaluate/evaluate.sh mysub work/eval` | everything: also place and route, and the power | half an hour for the starter design, 17 hours for the baseline |

The last command writes `work/eval/report.md`. Its first line says whether the entry is eligible, with the score and
the average power. An interrupted run continues where it stopped, and results are reused as long as neither the
submission nor the scripts changed.

## What we do with a submission

The rest of this page describes our side. You do not need it for a first submission.

1. Your e-mail arrives. We give the submission an id and check the files of your repository, with the first command
   of the table above. Nothing of your code runs in this check. We tell you as soon as possible when something is
   missing. Then we add the submission to the queue, with its arrival time, the name of its design and a link to the
   commit, and publish the queue on the [leaderboard page](../LEADERBOARD.md). A submission of the same team that
   still waits becomes "replaced".
2. When it is its turn, we run `submit.sh`. The script
   - clones your repository at the commit and takes the files that git tracks;
   - checks them again. A repository that fails is refused here, before any of its code runs;
   - trains your network again (`regenerate.sh`);
   - copies what the evaluation uses and keeps: `pipeline/`, `rtl/`, `submission.json`, the description with the
     pictures that a `README.md` shows, and the licence file. If our training gave other files than yours, the copy
     holds ours;
   - evaluates this copy (`evaluate.sh`);
   - writes the entry and stores the copy with its report in `submissions/<id>/`. The submission is then "in
     review" in the queue.
3. We review the result: we read your pipeline and the report, and we add to the note `EVALUATION.md` a short
   description of your design, which a reader can follow in five minutes. Then we publish the entry, with its place
   in the tables, and write to you. When the committee finds that an entry differs from an earlier one only in its
   seeds or in its choice among trained models, the entry records this and is listed among the other eligible
   entries.

An entry that is not eligible is stored in `submissions/` too, but not listed in the tables.

## When an entry is eligible

`report.py` decides it from the results. All of this must hold:

- the generated constants are identical for the three sessions (one circuit);
- our retraining ran to its end;
- the simulation of the Verilog gave an output for every bin of the three test blocks;
- the synthesis view gave the same outputs, at the same times, on every bin of the three test blocks;
- every result of that run came in time, and the evaluation ended within its time limit of 18 days
  ([RULES.md](../RULES.md), section 8);
- the R² of the empty-stream check is at most 0.1. A negative R² is accepted: it only means a noisy output. The R²
  with an image of zeros is shown for the committee and decides nothing; a design without an image has no such run;
- `flow/harden.sh` accepted a layout ([flow/README.md](../flow/README.md));
- in the simulation of the routed circuit, every result came in time and the outputs equal those of the Verilog,
  for each session;
- the mean power of the three sessions is at most 10 µW.

One more condition guards against an error of the flow itself, and your design cannot cause it: every cell delay of
the routed circuit was annotated in the simulation.

The score is the mean R² of the three sessions. For the committee, the report also lists the clock cycles and the
active time per bin, in the power window and over the whole test block, so that a design that behaves differently
after the window shows.

## The sandbox

Your pipeline and every simulation of your Verilog run in a sandbox (`sandbox.py`). It protects the test data and
our computer, and it works the same on yours. Three things matter for your pipeline:

- **It is offline.** No network, no downloads, no package installation.
- **It sees only what it needs:** the data without the test block, its Python environment, and the copy of your
  submission, which is the only place where it can write, next to a private home and temporary folder.
- **It has no shared memory.** Python's multiprocessing locks and queues fail, so use `num_workers=0` with PyTorch.
  Pipes between your own processes work.

Smaller points:

- The pipeline has 48 hours in all.
- Changing the mode of a file has no effect. Run a script that you generate with its interpreter (`bash x.sh`).
- Every process that a command leaves behind is stopped when the command ends.
- A command is stopped when a disk that it writes to runs full: below 2 GB of free space at home, below 20 GB in our
  runs. The message names the disk.

The top of `sandbox.py` lists the environment variables that your pipeline gets, and the limits on the size and the
number of its files.

The sandbox uses Landlock and seccomp of Linux, without special rights (Linux 5.13 or later, x86-64). `NEAT_SANDBOX`
chooses how strict the scripts are: `auto` (the default) uses the sandbox where the kernel offers it and warns
otherwise, `required` fails without it and is what our runs use, `off` never uses it. The place and route runs
outside the sandbox, on its fixed configuration; this is why the Verilog check below is strict. The top of
`sandbox.py` describes the mechanism and what it does not limit.

## What the check of the Verilog refuses

A tool that reads your Verilog must not be able to read or write other files or to run a command. `subm.py --check`
therefore refuses, in every Verilog file, also the generated ones:

- system tasks that read or write files or run commands: `$readmemh`, `$readmemb`, `$fopen` and the other file
  tasks, `$dumpfile`, `$sdf_annotate`, `$system`;
- an `` `include `` of anything but a plain string with the relative path of a `.v`, `.sv`, `.vh` or `.svh` file,
  without `..`;
- functions imported from C (DPI);
- what could build or hide one of these: token pasting, stringification, a macro glued to a word, a backtick inside
  an escaped identifier, and control characters other than tabs and line ends.

Functions without side effects, such as `$signed`, `$unsigned` and `$clog2`, are allowed. The check also refuses a
symbolic link under `rtl/`, anything in `rtl/gen/` but the three session folders with regular files, and an
`` `include `` inside a generated file.

## What the lint lists for the committee

Trained numbers belong in `rtl/gen/` only, and code that only a simulator sees must not change a result.
`lint_constants.py` lists the places in your Verilog files outside `rtl/gen/` where the committee should look: large
tables of constants, code for the simulator only, and an `` `include `` of a file other than `neat_config.vh` and
`neat_weights.vh`. It rejects nothing. The top of the script gives the thresholds.

The report also lists every file over 1 MB and every binary file in `pipeline/` and in `rtl/` outside `rtl/gen/`.

## The scripts

| Script | What it does |
|---|---|
| `subm.py` | checks a submission (`--check`), copies what the evaluation keeps (`--copy`), and gives the other scripts the fields of `submission.json` |
| `regenerate.sh <submission> <work dir>` | runs the pipeline again on `data/sandbox/` and compares the result with the submitted files → `regenerate.json` |
| `evaluate.sh <submission> <out dir>` | the whole evaluation of one submission; `--skip-flow` leaves out place and route and the power, `--sessions "..."` limits the sessions |
| `report.py <out dir>` | writes `results.json` and `report.md` from the results |
| `deadline.sh <deadline file>` | keeps the end of the 18 days of an evaluation; a pause of the machine moves it later ([RULES.md](../RULES.md), section 8) |
| `sandbox.py -- command` | runs one command in the sandbox |
| `lint_constants.py <submission.json>` | the list for the committee (above) |
| `zero_image.py <image> <out>` | the image of zeros for the zero-image run, which the committee looks at |
| `compare_outputs.py <out.txt> <out.txt> -o <result.json>` | compares two output files line by line |
| `received.py add`, `set`, `status`, `start`, `get` | keeps the queue, the list of received submissions (`leaderboard/received.json`): a new submission with its design, repository and commit (`--organisers` for one of our own), a correction of these fields, a new status (waiting, in evaluation, in review, evaluated, replaced, withdrawn or refused), the start of an evaluation, one field |
| `submit.sh <git url> <commit> <id>` | everything we do with one submission (above); with `--check-only` the check of the files alone, which we run when a submission arrives |
| `entry.py`, `evaluation_note.py` | write the leaderboard entry and the note `EVALUATION.md` of an evaluated submission |
| `leaderboard.py` | makes `LEADERBOARD.md` from the entries, the list of received submissions and the note `leaderboard/notice.md`; an entry in review is not listed yet |

Every script explains its arguments with `--help`.
