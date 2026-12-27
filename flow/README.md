# The flow and the power measurement

The flow is fixed. It is the same for every team, and it is exactly what we run.

You choose four things:

- your Verilog;
- your clock period;
- your utilisation;
- your SRAM22 blocks, if you use any.

Everything else is set in this folder and cannot be changed. With the tool versions of
[`env/SETUP.md`](../env/SETUP.md), you get the same numbers at home as we do.

This page is part of the rules ([RULES.md](../RULES.md), section 7).

[flow_notes](https://github.com/AmirrezaYousefzadeh/flow_notes) is a collection of general recommendations and
guidelines for these tools. It was not written for this challenge, and reading it is optional. It is also written for
AI agents, in case you plan to let agents harden your design.

The two commands you need:

    flow/harden.sh  mysub <session> work/h                         # place and route
    flow/measure.sh mysub <session> work/h/runs/accepted work/m    # simulate the routed circuit, compute the power

`harden.sh` takes a session because the Verilog includes the generated constants from the folder of a session. They
are the same for all three, and so is the layout. `measure.sh` loads the image of its session and writes the power
to `work/m/measure.json` (`p_total_uW`). [`LESSONS.md`](LESSONS.md) tells what went wrong while we built this flow.
Reading it is optional too.

If you have never used such a flow: `harden.sh` does five things, one after the other.

1. **Synthesis** turns your Verilog into a netlist of standard cells, the gates and flip-flops of the sky130 library.
2. **Placement** gives every cell its place on the die. The utilisation decides how much room stays between them.
3. **Clock-tree synthesis** builds the tree of buffers that brings the clock to every flip-flop.
4. **Routing** draws the wires. Where a wire is long or a signal is too early or too late, the tools add buffers
   and delay cells. We call this the timing repair.
5. **Timing analysis** checks on the routed circuit that every signal arrives in time (setup) and not too early
   (hold), at nine corners.

## Place and route

`harden.sh` runs LibreLane once, from synthesis to the timing analysis of the routed circuit, at the utilisation of
`submission.json`. The placement density is the utilisation plus 10 %. A design with SRAM22 blocks is synthesised
first, so that the floorplan can be made for the area of its cells ([`macros/README.md`](macros/README.md)).
`harden.json` lists every attempt with its slacks at every corner and the tool versions.
`SYNTH_ONLY=1 flow/harden.sh ...` stops after synthesis and gives the size of the design in minutes.

**When a layout is accepted.** All of this must hold (`tools/check_metrics.py`):

- the synthesis leaves no cell unmapped;
- the detailed router leaves no violation;
- setup and hold are met at all nine corners: typical (tt, 1.8 V, 25 °C), slow (ss, 1.6 V, 100 °C) and fast (ff,
  1.95 V, −40 °C) silicon, each with nominal, minimum and maximum wire parasitics;
- the timing analysis reports no register or latch without a clock. Every sequential cell takes its clock from
  `clk`, through buffers, inverters and clock gates. A register clocked by a data signal or by the output of another
  register has no timed path at all;
- the power grid has no violation;
- the design has at most 300 000 standard cells, tap and fill cells not counted, and at most four SRAM22 blocks;
- the timing analysis finds a net for every entry of the extracted parasitics;
- the run used the nine corners and exactly the configuration that was written for it. A submission sets only its
  files, its clock period, its utilisation and its memory blocks.

The last two guard against an error of the flow itself. Your design cannot cause them.

Slow signal edges (slew violations) do not reject a layout. The report of the evaluation lists those on clock pins
and on the pins of memory blocks (`tools/slew_violations.py`).

**When a layout is not accepted.**

- If only hold fails, the run is repeated at the same utilisation with a larger hold margin, 0.4 and then 0.5 ns
  instead of 0.3 ns (runs `u<U>_hold0.4` and `u<U>_hold0.5`). `harden.json` records the margin that was accepted.
- Otherwise the design is placed and routed once more at 20 % utilisation. A design that is not accepted there is
  not eligible.

**When a run does not end.** A watchdog stops a run and counts it as not accepted when

- global routing and the repair after it take more than 8 hours;
- the detailed router still has more than 500 000 violations after 3 iterations, 20 000 after 6 or 3 000 after 10;
- no router iteration ends for 12 hours;
- the run takes more than 36 hours in all;
- the 18 days of the evaluation are over (`NEAT_DEADLINE_FILE`, kept by `evaluate/deadline.sh`); then no further
  attempt starts.

A run that ends by a crash of a tool is repeated once (run `<tag>_retry`), and the report records the crash. At home
you can change the limits for experiments (`WATCHDOG_GRT_H`, `WATCHDOG_IDLE_H`, `WATCHDOG_MAX_H`, `CELL_CAP`); the
evaluation ignores them.

**Clock gates without a clock.** The OpenROAD of LibreLane 3.0.16 can leave a clock gate without its clock when many
gates hang on one clock net (OpenROAD issue #9816). `tools/check_clock_gates.py` sees this right after clock-tree
synthesis. The run is then repeated with the gates placed at the centre of their flip-flops and fixed before
clock-tree synthesis (`tools/firm_clock_gates.tcl`, runs `<tag>_firm`).

## Utilisation

The utilisation that you declare is the share of the core area that your cells take after synthesis. The clock
trees and the timing repair add cells, so the layout ends higher. The starter design goes from 50 % to 71 %, mostly
through the delay cells of the hold repair. Leave room for them. `harden.json` gives both numbers, as
`utilisation_pct` and `final_utilisation_pct`. In a design with memory blocks, the final number is the share of the
core area beside the blocks.

The utilisation changes the wire length and the buffering, and with them the power by a few per cent
([`TIPS.md`](../TIPS.md#utilisation)). It also decides whether a design can be routed at all. Declare
the one that suits your design, and explore it at home.

## The settings

The configuration (`config.template.yaml`) is LibreLane's defaults, except what the measurement needs:

- **Fill cells without decoupling capacitors,** so that the leakage we count is that of the logic and the memory
  blocks.
- **No antenna diodes and no antenna repair.**
- **No buffers on the ports.** The circuit is an IP inside a larger circuit. For timing, its outputs drive the
  default load of the constraints, 33.4 fF.
- **Drive-1 cells in synthesis** (`sky130_hd_no_synth_drive1.cells`). The PDK's own list keeps synthesis away from
  every drive-1 logic and flip-flop cell and relies on a later step to size cells down. The OpenROAD of LibreLane
  3.0.16 no longer does that, so the circuit would stay at drive 2. With the drive-1 cells allowed, the baseline
  after synthesis is drive 1 throughout, with 24 % less cell area.
- **No delay cells as ordinary buffers** (`clkdlybuf4s*`). LibreLane 3.0.16 would use them to buffer long wires,
  with slow edges and more power (OpenROAD issue #10622).
- **No setup margin in the timing repair.** Paths that end at latches borrow time and report exactly 0 slack, which
  a positive margin would try to repair for hours.
- **A second repair after global routing:** first slews and loads, then setup and hold at all nine corners with a
  hold margin of 0.3 ns. The estimates before routing were up to 0.2 ns optimistic at the fast corner on the
  baselines, and 0.68 ns over the nine corners on a larger design with two levels of clock gates (LESSONS.md,
  section 6).
- **Congestion is allowed into detailed routing,** where the watchdog judges whether the router converges.
- **LibreLane's own linter and synthesis checks are off.** `check_metrics.py` counts the unmapped cells itself, and
  Yosys reports combinational loops and undriven wires in its log without stopping the run.

## Timing

The constraints (`neat_decoder.sdc`) declare one clock. The reset is the only path without a check, because it is
held for many cycles. Every other path is timed, also those from and to latches.

The constraints apply a clock uncertainty of 0.25 ns to setup and to hold, and the PDK's 5 % derating. With the
0.3 ns margin of the repair, a path from one register to the next needs about 0.5 ns of delay at the fast corner.
Where a design is faster, the repair adds delay cells.

The nine corners come from LibreLane's own timing analysis of the routed circuit, each with its own cell library,
also for the SRAM22 block. `tools/signoff_sta.tcl` checks the nominal typical corner a second time, on the same
copies of the netlist and of the parasitics that the simulation and the power analysis read.

The flow ends there. Nothing is manufactured: the flow writes no layout file for a foundry and runs no full
design-rule check, no comparison of layout and schematic and no antenna check.

## Power

The average power of a session is OpenSTA's total over the 20 s window of the first 5000 test bins. It uses the
measured activity of every pin, the extracted parasitics of the routed circuit and the cell library of the typical
corner, and it includes the leakage:

    P = P_STA - (1 - d) × P_root

**The root-clock correction.** OpenSTA charges the clock network between the clock port and the first clock gates at
the full clock rate. But the testbench stops the clock between bins. `P_root`, the power that the clock causes in
that root network, is therefore scaled by the measured share `d` of the time in which the clock runs
(`tools/root_clock_correction.py`). `P_root` comes from a second OpenSTA run with the clock alone. The buffers of
the root count fully, and the clock gates and the cells clocked directly by the root count with the energy of their
clock pin. The measured power of their other pins is not scaled. Gate your clocks with the cell
`sky130_fd_sc_hd__dlclkp`: the correction recognises it. A clock gated with ordinary logic ends the root network at
that gate. The buffers behind it are not corrected, and OpenSTA may count them as if the clock never stopped.

**The correction for memory blocks.** OpenSTA weights the read energy of an SRAM22 block with the average state of
its control pins over the whole window, in which the clock mostly stands still. `tools/macro_state_correction.py`
takes these states only while the clock runs, and `P_STA` comes from that run.

`measure.json` gives the result as `p_total_uW` and the energy per bin as `e_bin_nJ`. The outputs of the routed
circuit must equal those of the Verilog on every bin.

**What is not modelled:** wire delays in the simulation (the cell delays include the load of the wires), the drive
of the inputs and the load of the outputs beyond the defaults of the constraints, and anything outside the typical
corner.

**Names.** The simulation and the power analysis run on copies of the netlist, the delays and the parasitics in
which every name is plain (`tools/legal_names.py`). Icarus Verilog cannot annotate a cell whose name contains a dot,
and that is how OpenROAD names the cells of sub-modules. The simulation stops on any delay that it cannot annotate.
`power.sh` stops when an entry of the parasitics finds no net, when a cell has no library model, or when a measured
activity misses its pin (`tools/check_annotation.py`).

## The same numbers on every run

The flow and the measurement give the same result on every run with the same tool versions. We know one small
exception. The OpenROAD of LibreLane 3.0.16 breaks a few ties by memory address, and that can depend on the length
of the file paths. The flow fixes everything else that varies between runs, such as Python's hash seed. So a layout
made in another folder can differ in a few cells. We placed and routed three designs in two folders each. One came
out identical. One, with 102 777 cells, differed in one buffer and in 0.0002 µW of average power. Two runs of the
baseline, with 260 250 cells, differed in 26 hold delay cells and in 0.003 µW of average power.

## Threads

Every script uses `NEAT_THREADS` of `env/env.sh` (10 by default, or fewer on a smaller computer). The detailed
router gets `NEAT_THREADS - 2` threads and the timing analysis two. Every tool runs at low priority.

## The files

| File | What it does |
|---|---|
| `harden.sh` | place and route |
| `measure.sh` | the measurement of one session: `gls.sh`, then `power.sh` → `measure.json`; `--start S` measures the window from test bin S |
| `gls.sh` | simulation of the routed circuit on a stream, with the cell delays of the typical corner; counts the transitions of every signal |
| `power.sh` | the power from these counts with OpenSTA, with the two corrections → `power.json` |
| `config.template.yaml` | the LibreLane configuration; `tools/make_config.py` fills in what depends on the submission |
| `sky130_hd_no_synth_drive1.cells` | the cells that synthesis may not use: the PDK's list without its 91 drive-1 logic, adder and flip-flop cells |
| `neat_decoder.sdc` | the timing constraints |
| `pdn_cfg_sram22.tcl` | the power grid of designs with SRAM22 blocks |
| `macros/` | the SRAM22 block and a small test design ([`macros/README.md`](macros/README.md)) |
| `tools/make_config.py`, `tools/macro_config.py` | write the configuration of one attempt; add the memory blocks and their floorplan |
| `tools/check_metrics.py` | accepts or rejects a layout |
| `tools/check_clock_gates.py`, `tools/firm_clock_gates.tcl` | find a clock gate without its clock; place and fix the gates before clock-tree synthesis |
| `tools/signoff_sta.tcl` | the second timing analysis at the nominal typical corner |
| `tools/slew_violations.py` | lists the slew violations on clock pins and on memory blocks |
| `tools/legal_names.py` | gives every name in the netlist, the delays and the parasitics a plain spelling |
| `tools/sdf_sanitize_for_icarus.py`, `tools/sky130_timing_icarus_fixes.v`, `tools/gen_phys_stubs.py` | make the delay file and the sky130 cell models readable for Icarus Verilog |
| `tools/strip_phys_cells.py` | leaves fill, tap and diode cells out of the simulated netlist: they hold no logic |
| `tools/vcd_toggles.c` | counts the transitions of every signal of the simulation without storing the waveform |
| `tools/toggles_to_activity.py`, `tools/check_annotation.py` | hand the counts to OpenSTA; stop when a count missed its pin |
| `tools/power_sta.tcl` | the OpenSTA script of the power analysis |
| `tools/root_clock_correction.py`, `tools/macro_state_correction.py` | the two corrections |
| `tools/rt_stats.py` | decides real time from the output file of a simulation |
| `tools/power_by_class.py` | splits the measured power by kind of cell (the tables of [`TIPS.md`](../TIPS.md)) |
