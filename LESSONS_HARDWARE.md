# Lessons from the entries: low-power circuits

This file collects what the entries of the NEAT Open Hardware Challenge taught us about building a circuit that
draws little power on the open sky130 process. The networks and their training are in
[LESSONS_ALGORITHM.md](LESSONS_ALGORITHM.md).

**Covers:** the 29 team entries and our 3 own designs published up to 1 January 2027. The last entry covered is
the second of IrajPatel. Entries that are still in evaluation are not in this file.

**Where the numbers come from.** Each statement carries one of three marks.

- **[M]** We measured it in our evaluation, on the accepted layout.
- **[T]** The team reports it from its own test. We quote it from our published note and did not repeat it.
- **[O]** It comes from our own designs: the baseline, the alternative baseline and the starter design.

Every entry named here has a note with the details: see [the entries](#the-entries) at the end of this file. The
pitfalls of the flow itself are in [`flow/LESSONS.md`](flow/LESSONS.md), and ten tips from our own designs are in
[`TIPS.md`](TIPS.md).

## How the power was measured

Some lessons hold only under these conditions.

- **Process and tools.** sky130A with the cell library `sky130_fd_sc_hd` at 1.8 V. LibreLane 3.0.16 with its
  OpenROAD, Yosys 0.62 and OpenSTA 2.7.0. Synthesis may use the weakest cells of the library, drive 1.
- **Power.** OpenSTA computes it from the activity of every pin in a simulation of the routed circuit with cell
  delays, with the extracted wires, at the typical corner of 1.8 V and 25 °C. Leakage is included. The window is the
  first 5000 test bins of a session, 20 s in real time.
- **A clock that sleeps.** The spikes arrive in real time in bins of 4 ms. The testbench stops the clock once the
  circuit has given its result and releases `clk_req`. With a clock of 5 MHz most circuits work for 17 to 150 clock
  cycles after each bin and are idle for more than 99 % of the time.
- **So the power is leakage plus energy per bin.** 1 nJ per bin is 0.25 µW.
- **Limits.** 10 µW as the mean of the three sessions, 300 000 standard cells, and timing met at nine corners. The
  hold repair of the flow works with a margin of 0.3 ns, then 0.4 and 0.5 ns if only hold fails.

A circuit whose clock runs all the time has another balance.

## Where the power goes

In µW [M]. The totals and the leakage are means of the three sessions. The other columns are as our notes give
them, and a blank means that the note does not give the number.

| entry | total | logic | clock trees behind gates | flip-flops | delay cells for hold | leakage |
|---|---|---|---|---|---|---|
| salman\_rks | 7.37 | 5.72 with its buffers | 1.05 | 0.61 | | 0.49 |
| Nahata, UC San Diego | 9.64 | 2.8 | 1.9 | 1.1 | | 1.15 |
| Mingyu Jeong, 1st | 8.13 | 3.0 | 1.8 | 1.2 | 0.54 | 1.28 |
| BANDPASS\_LEAN | 4.62 | 1.85 | 0.88 | | 0.29 | 0.80 |
| D1 crashouts | 4.19 | 1.56 | 0.95 | | 0.17 | 0.66 |
| doublemlabs | 4.06 | 1.24 | 1.06 | | 0.19 | 1.00 |
| Mingyu Jeong, 2nd | 3.38 | | 0.63 | | 0.27 | 1.01 |

In the hybrids of 150 000 to 285 000 cells, logic takes about 30 to 40 %, the clock trees behind the clock gates
20 to 25 %, leakage 12 to 30 % and the delay cells for hold 4 to 8 %. Buffers and inverters take most of the rest:
2.7 µW in Nahata's circuit. [`TIPS.md`](TIPS.md#the-same-table-for-your-design) shows how to get this split for your
own design.

Three numbers help to size a design [M]:

- **Leakage:** 2.7 to 4.8 nW per 1000 cells, without a memory block. A circuit of 250 000 cells leaks about 1 µW,
  a tenth of the limit.
- **Switching energy per working clock cycle:** 0.08 to 0.09 nJ in the two circuits that draw least, 0.14 to
  0.33 nJ in the lean designs, 0.4 to 0.6 nJ in the large hybrids and in the baseline.
- **The busiest session** is the first for every entry but one. In all but two entries it draws 11 to 28 % more
  than the mean. The limit applies to the mean, and five eligible entries draw 9.7 to 10.8 µW in their first session.

## Lessons

### 1. Do the work only when something changed

This is the largest lever. The two largest steps in power, 31 % and 46 % below the record before, came from it.

- **Compute only changes.** J.d'Arc keeps the sums of each layer from bin to bin. When a signal changes, the circuit
  adds the change times the weight to the next layer. A signal that stays costs nothing.
- **A dead-band.** MASIHA passes a filter signal on only when it has moved two steps. The first layer then takes 4 to
  6 signals per bin, not 13 to 16 [T]. With a leaner filter circuit and better adders, this cut the power from 8.63
  to 5.20 µW at the same score [M].
- **Steps on demand.** doublemlabs' filter banks do a full step only when enough input events have arrived, in 22
  to 26 % of the bins. The entry kept the score of the record before it with 46 % less power, 4.06 against
  7.48 µW [M]. The circuit works as many clock cycles per bin as MASIHA's, but each cycle costs less: 29 % less
  switching power [M].
- **Fewer spikes.** Each hidden spike costs one clock cycle. KS^2 trained the baseline's network to fire about 45 %
  fewer spikes and cut the switching power by 23 to 27 % [M].
- **Slow parts take turns.** doublemlabs moves its three slowest filters in every second step only.
- **Skip the units that will not send.** In Nahata's recurrent networks the last pass of a step visits every unit.
  IrajPatel's second entry flags the units whose output will move while the pass before updates them, and the last
  pass jumps from flag to flag. The circuit works 127 clock cycles per bin in place of 150 and gives the same
  outputs on every bin [M].
- **Fixed logic that settles once per bin.** In Jiachen Li's circuit the hidden layer and the read-out are plain
  logic behind the filter registers, without a clock. Their inputs change only at the end of a bin, so they switch
  once per bin. The circuit draws 0.47 µW at a score of 0.6810, the least of all eligible entries [M].

### 2. A clock gate does not quiet the logic in front of the register

Bandpass-16 is the counter-example. It scans its units one value per cycle, and each unit has its own multiplier and
adder. The clock gates stop the accumulators when a term is zero. But the multipliers and adders in front of them get
new operands in every cycle of the scan. They took 55 % of the power. The circuit drew 27.5 µW, almost three times
the limit, on the smallest die of that time, and the power hardly changed with the input [M].

So hold the operands still, too. Feed a block new inputs only when it must compute.

### 3. Clock gating: where it pays

- **Stored parameters first.** The parameters of a session never change after the load. In the starter design their
  clock takes 86 % of the power [O]. CityU-Optima-Ruoyu put its 6 176 parameter flip-flops behind one gate that is
  open only during the load. It stores 4 times as many parameters as the starter and draws 0.57 µW against
  0.59 µW [M]. AnasBedr left its 3 072 weight flip-flops on the running clock and drew 1.23 µW [M].
- **A gate per neuron pays with sparse weights.** In MASIHA's first entry a neuron's gate stays closed when its
  weight in the row is zero. With three quarters of the weights at zero, an event clocks about a quarter of the
  neurons. Power fell by 40 % against the baseline [M]. With dense weights such a gate would only load the clock.
- **Gates in levels.** SendaiSpikes put one gate per network on the root clock, in front of the gates per neuron.
  Mingyu Jeong gave each part one gate per phase of its work, where doublemlabs had one gate per part that ran
  whenever the part was busy. The clock trees behind the gates then drew 0.63 µW, not 1.06 µW, and the whole circuit
  17 % less with the same outputs on every bin [M].
- **A gate per phase in a serial network too.** In IrajPatel's second entry the register files that a pass writes
  take their clock from a gate that opens only in that pass. With the skipped units of lesson 1, the memory
  networks draw 0.48 µW less than in Nahata's circuit, which gives the same outputs. The main clock tree draws
  0.06 µW more, with 27 gates on it in place of 12 [M].
- **Write the parameters in groups.** One gate per configuration word makes a thousand small clock trees. Mingyu
  Jeong collects the image in a shift register and writes several words at a time: 187 gates in place of 1 481 [M].
- **Gates on upper bits give little.** Hyper Grey clocked the upper bits of its sums only when they change. That
  removed a third of their clock pulses [T], but the circuit drew only 2.9 % less [M]. In the baseline, separate
  gates on six bits of every membrane raised the power by 9 % [O].
- **Every gate costs a clock tree,** about 0.5 pJ per pulse [O]. A gate pays when it stays closed for many cycles
  over many flip-flops.
- **Use the gate cell.** Gate with `sky130_fd_sc_hd__dlclkp`, and take every clock from `clk`. It is the only clock
  gate that the power measurement knows, and a register clocked by ordinary logic has no timed path [O].

### 4. Paths between gated clocks fail hold

Many small gates in two levels make many small clock trees, and their clocks arrive at different times.

- **The failure.** Hyper Grey's third entry had 1 388 clock gates. Registers behind a second gate got their clock up
  to 1.9 ns later than the registers that feed them. All three layouts failed hold, with margins of 0.3, 0.4 and
  0.5 ns [M]. A larger margin did not help: the worst slack was −0.50, −0.08 and −0.52 ns.
- **Fix 1, delay cells in the design.** Hyper Grey's fourth entry put 6 delay cells per bit on the two kinds of
  failing paths, 768 cells. The first layout was accepted, with 0.12 ns of hold slack. The cells leak 3 nW [M].
- **Fix 2, finer gates on the source.** KS^2 gave each row of 80 flip-flops 5 gates in place of 1. Its layout was
  accepted, and the 768 new gates draw almost nothing, because their clocks never run after the load [M]. That
  layout also had its clock gates placed before the clock trees were built, as the next point tells, and our runs
  cannot separate the two.
- **Fix 3, fewer gates.** Mingyu Jeong's first entry writes the parameters in groups, with 641 gates, and adds 5 470
  delay cells on the paths that cross between gated clock trees. They draw 0.11 µW together with 3 220 more at the
  membranes. The layout was accepted at the second attempt, with a margin of 0.4 ns [M].
- **Where the gate sits matters.** When the flow placed every clock gate at the centre of its flip-flops before the
  clock trees were built, the clock wire into three critical gates delayed the clock by 0.18 ns, not 1.86 ns [M].
- **The failure was close to the edge.** IrajPatel's first entry kept the failing Verilog byte for byte, with
  sparser weights and 8 283 fewer cells after synthesis. Its layout was accepted with a margin of 0.4 ns [M].
- **Keep a register pair under one gate.** In the first layout of salman\_rks, every failing path ran between two
  registers of one chain that sit behind two different clock gates. It failed by 0.077 ns, and the margin of 0.4 ns
  closed it [M].
- A hold failure does not depend on the clock period. A slower clock does not repair it [O].

### 5. Put your own delay cells where the hold repair would put many

The hold repair of the flow adds delay cells where it finds a short path. It added 1.3 to 19 % of all cells in the
eligible entries, and they draw 0.02 to 0.43 µW [M].

- **Loops through an adder.** A sum that feeds its own register through a fast adder is such a path. In the
  baseline the repair put about 8 600 delay cells inside the neuron logic, where every glitch toggles them:
  0.83 µW. One delay cell at each membrane bit, written in the Verilog, switches only when the bit changes: 0.29 µW
  [O]. D1 crashouts did this for its membranes but not for the sums of its filter bank, and the flow added 3 408
  cells there [M].
- **Stored bits that keep themselves.** A flip-flop that holds its value through a multiplexer is a short loop too.
  In CityU-Optima-Ruoyu's circuit the flow added 6 669 hold cells, 17 % of all cells, and 6 159 of them sit on the
  loops of its 6 176 parameter flip-flops [M]. Jiachen Li stores its image in latches behind row gates. There the
  flow added 870 hold cells, and the circuit leaks 0.13 µW against 0.17 µW [M].
- **Your own delay cells are cheap.** 8 690 of them draw 0.11 µW in Mingyu Jeong's first entry [M].
- **The flow keeps them.** It turned 0 to 8 % of the teams' delay cells into buffers, where it repaired slow edges,
  and resized about 1 % or fewer of the other cells that a design places itself [M].

### 6. Store less, and store it cheaply

- **Fix what the sessions share.** Weights that serve all sessions are logic, not storage. A weight of zero needs
  no cell. MASIHA's sparse tables have 31 233 cells where the baseline's have 137 213 [M].
- **Coarse weights make small tables.** With multiples of 8, the three lowest bits need no gates. smallwave's first
  entry has 30 % fewer cells than the baseline, leaks 0.53 µW against 0.71 µW, and each clock cycle costs a third
  less energy [M].
- **Fewer loaded bits.** 4-bit input weights need 7 680 flip-flops where 6-bit weights need 11 520 (MASIHA). Nahata
  keeps only the upper 5 and 6 bits of read-out codes that are loaded with 8 and 12 bits.
- **Flip-flops leak all the time.** The smallest circuits leak least: 0.08 µW for 18 420 cells [M].
- **No memory block for this budget.** One SRAM22 block leaks 2.3 µW. With its switching it takes 38 % of the
  alternative baseline's power [O].
- **Constants for bits that the sessions share.** Where the three images hold the same bit, a constant can take the
  place of a loaded bit. The rules allow it: how much a design makes loadable is its own choice. salman\_rks wires 710
  of the 1 600 bits of its read-outs and 1 563 of the 2 112 bits of its filter means, and loads 2.6 kB per session
  [M]. Hyper Grey's fifth entry wires 7 005 of 19 664 bits. IrajPatel's second entry wires 5 968 bits. Its circuit
  has 4 911 fewer flip-flops than Nahata's, which gives the same outputs, and leaks 1.09 µW against 1.15 µW, with
  its other changes [M]. No entry measured the gain alone.

### 7. Cheap arithmetic

- **No multipliers.** Weights of 0, ±1, ±2 and ±4 make every product a shift. All records since J.d'Arc use them
  in their filter-bank networks.
- **Search for a better netlist of the small block that repeats.** Akshobhya searched many synthesis recipes for the
  adder of a neuron, scored each candidate by its power on signals recorded in the routed circuit, and proved the
  result equal to the original: 108 to 111 cells in place of 124 to 135. Its first entry gives the outputs of the
  baseline on every bin and draws 17 % less [M]. By the team's numbers the netlists gave about 12 % of this, and other
  row codes and a utilisation of 22 % the rest [T]. Its second entry gives the outputs of smallwave's record and
  draws 13 % less, a power record. There the two blocks with new netlists save almost 9 % [M]. The other 4 % come
  from fewer buffers and smaller clock trees, which the netlists and the utilisation of 22 % cause together.
- **Weak cells for short wires.** A drive-1 cell draws 30 to 55 % less energy per transition than the next size.
  Netlists of drive-1 cells cut the power of the baseline's neuron adders by 23 % and of its weight tables by
  30 % [O].
- **Drop the bits that cannot change.** Several teams prove from the weights that a membrane stays far below its
  upper limit, and remove the limit. With hidden weights of ±4 only, Mingyu Jeong dropped the two lowest bits of 288
  sums and coded a weight in 2 bits.
- **Shared row decoders give little.** KS^2 let 8 neurons share one decoder and saved 49 642 gates. But each shared
  line drives about 32 inputs, and the flow added 47 198 buffers. The team measured 2.6 % less power [T]. Hyper
  Grey's decoders for 24 neurons drew 4 617 buffers [M].
- **Select a row with two one-hot codes,** so that only the lines of that row switch [O].
- **One step for the whole filter chain.** smallwave updates the chain in 1 clock cycle per bin, J.d'Arc in 5 [M].

### 8. Serial or parallel

Power is clock cycles per bin times energy per cycle, plus leakage. A cheap cycle and few cycles are different
things [M]:

| entry | clock cycles per bin in the power window | switching energy per cycle | total power |
|---|---|---|---|
| Jiachen Li, fixed logic once per bin | 18 | 0.08 nJ | 0.47 µW |
| Mingyu Jeong, 2nd, gates per phase | 52 | 0.18 nJ | 3.38 µW |
| doublemlabs, steps on demand | 52 | 0.23 nJ | 4.06 µW |
| Nahata, one value per cycle | 150 | 0.23 nJ | 9.64 µW |
| IrajPatel, 2nd, Nahata's networks with skipped units | 127 | 0.24 nJ | 8.74 µW |
| salman\_rks, one engine for all layers | 203 | 0.14 nJ | 7.37 µW |
| baseline | 35 | 0.60 nJ | 5.99 µW |
| Bandpass-16, own multiplier per unit, not eligible | 146 | 0.75 nJ | 27.54 µW |

- **A serial engine saves cells first.** Nahata's recurrent networks handle one value per clock cycle, so rounding,
  clamp and comparison exist once. A step takes 419 or 467 cycles. Each cycle is cheap, but there are three times as
  many, and the circuit draws 2.4 times the power of the record before it [M].
- **One engine for every layer saves power too.** In the circuit of salman\_rks one engine computes all layers, one
  unit per cycle through one tree of adders, and it runs only after enough input events. Against Nahata's record it
  has 102 388 cells in place of 256 872 and leaks 0.49 µW in place of 1.15 µW. It works 203 clock cycles per bin in
  place of 150, but spends 29.5 nJ per bin in place of 38.6 nJ [M].
- **Serial work without shared hardware is the worst case.** Bandpass-16 scans one value per cycle but gives every
  unit its own multiplier, so every cycle toggles all of them [M].
- **Share a little.** Hyper Grey updates 20 filter channels with 5 sets of adders in 4 cycles.

### 9. Count the cells that the flow adds

- **The layout has 36 to 43 % more cells than the synthesis** in the large designs: buffers for long wires and slow
  edges, the clock trees and the delay cells for hold [M]. Under a limit of 300 000 cells, plan for at most about
  210 000 after synthesis.
- **Two layouts show it.** Hyper Grey's fifth entry had 238 423 cells after synthesis and 341 257 in the layout. Its
  second entry had 335 513 after synthesis, 462 269 before routing, and could not be routed in 8 hours [M]. A
  synthesis-only run takes minutes and gives the first number.
- **The synthesis count can also be too high.** salman\_rks has 125 327 cells after synthesis and 102 388 in the
  layout. The flow removed the constant cells on unused inputs of its weight tables [M].
- **An estimate before layout misses more than half of the power.** We measured 7.27 µW for IrajPatel's first entry
  after layout, 2.6 times the team's estimate. The estimate left out the clock trees, 1.9 µW, and the buffers and
  delay cells, 1.6 µW [M].
- **Utilisation.** The large designs declare 20 or 22 %, the smallest 50 %. With 22 % in place of 20 %, Akshobhya's
  die was 14 % smaller, and by the team's numbers this saved about 4 % of the power [T]. A denser layout may not
  route [O]. IrajPatel's second entry declared 28 %. Its routing and the repair after it did not finish in 8 hours,
  and the layout was accepted at 20 % [M]. In both runs the flow had placed the clock gates before it built the
  clock trees.
- **Run time.** An accepted layout took from 6 minutes for 18 000 cells to 6 hours for 270 000 [M].

### 10. The clock period

Most entries use 200 ns. Three small designs use 2000 or 4000 ns. No entry shows a gain from the slower clock
alone. The energy is paid per clock cycle and per transition, not per second of running clock: Bandpass-16 ran at
250 kHz and drew 27.5 µW [M].

## The cleanest evidence: same outputs, other circuit

Four pairs of entries give the same outputs on every bin. Only the circuit differs.

| entry | against | what changed | power |
|---|---|---|---|
| Akshobhya, 1st | baseline | searched adder netlists, row codes, 22 % utilisation | 4.94 against 5.99 µW, −17 % |
| Akshobhya, 2nd | smallwave, 2nd | searched adder netlists, 22 % utilisation | 7.56 against 8.69 µW, −13 % |
| Mingyu Jeong, 2nd | doublemlabs | gates per phase, parameters written in groups, narrower sums | 3.38 against 4.06 µW, −17 % |
| IrajPatel, 2nd | Nahata, UC San Diego | skipped units, gates per phase, Mingyu Jeong's spiking and filter circuits, constants for shared bits | 8.74 against 9.64 µW, −9.3 % |

Pairs with the same kind of network and nearly the same score:

| entry | against | what changed | power | score |
|---|---|---|---|---|
| doublemlabs | KS^2, 2nd | steps on demand, sparse weights, 2 spiking networks in place of 3 | −46 % | +0.0010 |
| D1 crashouts | KS^2, 2nd | one filter bank and one spiking network removed | −44 % | −0.0062 |
| MASIHA, 3rd | MASIHA, 2nd | leaner filter circuit, searched adder, dead-band | −40 % | −0.0003 |
| SendaiSpikes | MASIHA, 1st | 240 neurons in place of 288, a gate per network, a price on spikes | −25 % | −0.0023 |
| KS^2, 1st | baseline | fewer spikes by training, shared row decoders | −21 % | +0.0113 |
| BANDPASS\_LEAN | MASIHA, 3rd | smaller networks, a drift filter | −11 % | +0.0003 |
| Hyper Grey, 1st | MASIHA, 3rd | shared decoders, no upper limit, gates on upper bits | −2.9 % | +0.0004 |

## Four entries that were not eligible, and why

| entry | what happened | the lesson |
|---|---|---|
| Bandpass-16 | 27.54 µW, limit 10 µW | lesson 2: the logic in front of gated registers kept switching |
| Hyper Grey, 2nd | 335 513 cells after synthesis, not routable in 8 hours | lesson 9: run the synthesis count first |
| Hyper Grey, 3rd | hold failed in three layouts | lesson 4: paths between gated clocks |
| Hyper Grey, 5th | 341 257 cells in the layout, limit 300 000 | lesson 9: the layout adds about 40 % |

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
- 1 January 2027: the first entry of salman\_rks, a new record. Changed: the power table, the three numbers, and
  lessons 4, 6, 8 and 9.
- 1 January 2027: the second entry of IrajPatel. Changed: the three numbers, lessons 1, 3, 6, 8 and 9, and the
  pairs with the same outputs.
