# Tips for your design, and where the power goes

The first part of this page holds ten tips from our own designs. The second part shows where the power of the three
designs of this repository goes, and how to get the same table for yours. What the entries of the teams taught us
since then is in [LESSONS_HARDWARE.md](LESSONS_HARDWARE.md) and [LESSONS_ALGORITHM.md](LESSONS_ALGORITHM.md).

## Ten tips

These are the lessons from our own designs that changed their power or their timing most. Each one is told at length
in the README of the [baseline](submissions/baseline/README.md) or in [`flow/LESSONS.md`](flow/LESSONS.md).

**Work in Python first.** Write a model in Python that gives the outputs of your circuit bit for bit, as every
design here has. Two versions of a network are then compared on the validation block in seconds, and the simulator
only has to confirm the result.

**Let the clock sleep.** The testbench stops the clock between bins, once your circuit has given its result and
releases `clk_req`. Finish a bin in as few cycles as you can and release `clk_req` at once. A stopped clock costs
nothing; leakage is then what remains.

**Every cell leaks.** Leakage is paid all the time, for cells that never switch too. An SRAM22 block alone leaks
2.3 µW. Storage that is hardly used is expensive storage.

**Every register on `clk`.** Flip-flops, latches and memory blocks must take their clock from `clk`. A register
clocked by a data signal or by the output of another register has no timed path, and the flow rejects the layout.
Gate a clock with the cell `sky130_fd_sc_hd__dlclkp`: it is the only clock gate that the power measurement knows.

**A clock gate is not free.** The flow gives every clock gate its own small clock tree, about 0.5 pJ per pulse. A
gate pays when it stays closed for many cycles over many flip-flops. In the baseline, one gate per 16 neurons on the
spike register lowered the power; separate gates on six bits of every membrane raised it by 9 %.

**Leave half a nanosecond between registers.** Hold is checked at the fast corner with a margin, and a path from
one register to the next needs about 0.5 ns of delay there. Where your logic is faster, the flow adds delay cells of
its own, and it may put them where every glitch toggles them. In the baseline they drew 0.83 µW until we placed one
delay cell at each membrane bit ourselves; then they drew 0.29 µW.

**Small cells are enough for short wires.** The synthesis uses the weakest version of each gate (drive 1) where it
can. Such a cell draws 30 to 55 % less energy per transition than the next size. Keep related logic together so that
the wires stay short.

**Split large tables of constants.** One table of 230 kbit written as a single `case` became one web of logic that
could not be routed. One small module per output column, marked `(* keep_hierarchy *)`, stays next to the logic that
reads it.

**Put the register directly behind a table of constants.** Yosys then folds it into the table. With a multiplexer
or a range check in between, it duplicated a register of the full row width in one of our designs: 1024 flip-flops
more. Compare the number of flip-flops in the synthesis report with what your Verilog declares.

**Try more than one utilisation.** It moves the power by a few per cent and decides whether the design can be
routed ([below](#utilisation)). `SYNTH_ONLY=1 flow/harden.sh ...` gives the size after synthesis in minutes.

## Where the power goes

All numbers come from the scripts of this repository on our computer, with the tool versions of
[`env/SETUP.md`](env/SETUP.md). The power is the average over the first 5000 test bins. The full reports of the two
baselines are in their folders (`evaluation/report.md`). For the starter design, run
`evaluate/evaluate.sh submission_template work/eval`.

| | Starter design | Alternative baseline | Baseline |
|---|---|---|---|
| network | linear, 96 inputs | 96 spiking neurons, part of the weights in a memory block | 2 × 128 spiking neurons, fixed weights |
| score R² | 0.408 | 0.649 | 0.726 |
| average power, mean of the three sessions | 0.59 µW | 7.59 µW | 5.99 µW |
| of which leakage | 0.04 µW | 2.54 µW | 0.71 µW |
| standard cells | 7 963 | 61 831 | 260 250 |
| area of the die | 0.14 mm² | 2.98 mm² | 7.13 mm² |
| utilisation, declared and final | 50 % and 71 % | 20 % and 22 % | 20 % and 27 % |
| clock cycles per bin | 14 to 23 | 112 to 212 | 32 to 42 |

The tables below split the power of one session, indy_20160630_01, by kind of cell
(`flow/tools/power_by_class.py`). Activity is the power of switching, inside the cells and on the wires. Leakage
flows all the time.

- **Flip-flops, latches, clock gates, logic:** the cells of your design.
- **Root clock tree:** the buffers between the clock port and the first clock gates. They switch in every cycle in
  which the clock runs.
- **Gated clock trees:** the buffers behind the clock gates. They switch only while their gate is open.
- **Buffers and inverters:** those of your design, and those that the flow adds on long wires.
- **Hold delay cells:** the delay cells that the hold repair adds.
- **Memory block:** the SRAM22 block.

### The starter design

| kind of cell | cells | activity µW | leakage µW | total µW | share |
|---|---|---|---|---|---|
| flip-flops | 1 607 | 0.265 | 0.013 | 0.278 | 50 % |
| root clock tree | 257 | 0.197 | 0.002 | 0.199 | 36 % |
| logic | 3 336 | 0.030 | 0.012 | 0.042 | 8 % |
| buffers and inverters | 1 120 | 0.023 | 0.003 | 0.026 | 5 % |
| hold delay cells | 1 643 | 0.002 | 0.007 | 0.009 | 2 % |
| **total** | | | | **0.553** | |

The clock of the weights takes 86 %. The 1 536 weight flip-flops and the tree that clocks them switch in each of the
16 clock cycles of a bin, although the weights never change after the load. A clock gate on the weights removes most
of this. The logic that does the work, two adders and two integrators, takes 8 %.

### The alternative baseline

| kind of cell | cells | activity µW | leakage µW | total µW | share |
|---|---|---|---|---|---|
| memory block | 1 | 0.396 | 2.336 | 2.732 | 38 % |
| logic | 38 348 | 1.546 | 0.089 | 1.635 | 23 % |
| gated clock trees | 1 499 | 0.871 | 0.010 | 0.881 | 12 % |
| buffers and inverters | 10 935 | 0.822 | 0.033 | 0.856 | 12 % |
| flip-flops | 3 279 | 0.512 | 0.027 | 0.539 | 7 % |
| hold delay cells | 5 406 | 0.252 | 0.024 | 0.276 | 4 % |
| root clock tree | 28 | 0.214 | 0.000 | 0.214 | 3 % |
| clock gates | 32 | 0.053 | 0.000 | 0.053 | 1 % |
| latches | 2 304 | 0.000 | 0.018 | 0.018 | 0 % |
| **total** | | | | **7.209** | |

The memory block takes more than a third, almost all of it leakage that flows whether the block is read or not.
Each event reads 20 words from the block and takes 22 clock cycles. So the logic, the buffers and the clock trees
switch for 141 cycles per bin, and together they draw 3.6 µW.

### The baseline

| kind of cell | cells | activity µW | leakage µW | total µW | share |
|---|---|---|---|---|---|
| logic | 182 189 | 2.182 | 0.351 | 2.532 | 47 % |
| buffers and inverters | 48 278 | 0.915 | 0.134 | 1.049 | 20 % |
| gated clock trees | 3 700 | 0.716 | 0.033 | 0.750 | 14 % |
| flip-flops | 18 424 | 0.576 | 0.151 | 0.726 | 14 % |
| hold delay cells | 7 167 | 0.225 | 0.030 | 0.256 | 5 % |
| root clock tree | 20 | 0.036 | 0.000 | 0.037 | 1 % |
| clock gates | 472 | 0.006 | 0.005 | 0.011 | 0 % |
| **total** | | | | **5.345** | |

The logic takes almost half, mostly the adders of the 256 neurons and the ROM columns that hold their weights. The
clock costs little. It runs for about 32 cycles per bin and stops in between, and clock gates keep it away from the
registers that do not change. So the root clock tree takes 1 % and the trees behind the clock gates 14 %. In the
starter design the clock of the weights takes 86 %.

## Utilisation

The utilisation that you declare decides how densely the cells are packed. We placed and routed the starter design
at five values and measured the power of one session, indy_20160630_01:

| declared | after the timing repair | area of the die | layout | power |
|---|---|---|---|---|
| 20 % | 30 % | 0.35 mm² | accepted | 0.591 µW |
| 35 % | 51 % | 0.20 mm² | accepted | 0.564 µW |
| 50 % | 71 % | 0.14 mm² | accepted | 0.553 µW |
| 65 % | | 0.11 mm² | not accepted: the router leaves 2 violations, after two and a half hours | |
| 80 % | | | not accepted: the cells no longer fit after the hold repair | |

A denser layout has shorter wires and draws less: 6 % less at 50 % than at 20 %. But the clock trees and the hold
repair add cells after the size of the die is fixed. The starter design grows by 40 to 50 %, and at 65 % the die
is full. An earlier version of the alternative baseline drew 7.55 µW at 20 % and 7.28 µW at 30 %, which is 4 % less.

The baseline shows the risk of a dense layout. At 30 % its wires did not fit: the global router was still trying
after four and a half hours, and we stopped it. At 20 % its layout was accepted. This is why the baseline declares
20 %.

So find the highest value at which your design is accepted with room to spare. A layout that is not accepted costs
you the time of a second run at 20 %.

## The same table for your design

    flow/harden.sh  mysub indy_20160630_01 work/h630
    flow/measure.sh mysub indy_20160630_01 work/h630/runs/accepted work/m630
    "$NEAT_PYTHON" flow/tools/power_by_class.py work/m630

The script also shows the fill, tap and decap cells, which leak a few nW. All classes together come within 0.5 % of the
measured power.
