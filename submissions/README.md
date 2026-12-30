# Entries

This folder holds every evaluated entry: its files as we evaluated them, the report of the evaluation
(`evaluation/report.md`) and a short note (`EVALUATION.md`). The [leaderboard page](../LEADERBOARD.md) lists them.

Two designs here are ours:

- [`baseline/`](baseline/) is the first record: a spiking network of 256 neurons with fixed weights, built for low
  power with library cells placed directly in the Verilog. Read it to see how far a design can be pushed. Start from
  it when you want to keep its network and build a better circuit.
- [`alternative_baseline/`](alternative_baseline/) is a spiking network of 96 neurons with part of its weights in an
  SRAM block, trained with PyTorch. Start from it when you want to change a network and its training.

The smallest complete design is not here but in [`../submission_template/`](../submission_template/): a linear
decoder to copy and grow.

[`../TIPS.md`](../TIPS.md) has ten tips for your design, and shows where the power of these designs goes. What the
entries taught us is in [`../LESSONS_ALGORITHM.md`](../LESSONS_ALGORITHM.md), on networks and training, and in
[`../LESSONS_HARDWARE.md`](../LESSONS_HARDWARE.md), on low-power circuits.
