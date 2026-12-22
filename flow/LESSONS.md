# Lessons from measuring power with the open sky130 flow

**Reading this document is optional.** You can take part in the challenge without it. The flow is fixed and its
scripts already contain every check described here. The few lessons that matter for the design of a circuit are
collected in [`../TIPS.md`](../TIPS.md).

These are the problems we met while building and checking the challenge's flow: sky130A with `sky130_fd_sc_hd`,
LibreLane 3.0.16 (OpenLane 2.3.10 before it), SDF-annotated gate-level simulation with Icarus Verilog, per-pin power
with OpenSTA, and the SRAM22 macro. Most of them fail silently: the flow runs to the end and prints a plausible number
that is wrong. We wrote them down for anyone who measures power or timing with the same open tools. Each entry gives
the symptom, how to detect it, what we did about it and, where we measured it, how large the effect was. The scripts
named here are in `flow/tools/`.

The numbers come from the designs that we built on the way. Two of them are in this repository: "the baseline", and
"the SRAM design", which is the alternative baseline. The others are earlier versions: a network of 128 neurons with
all its weights fixed in the circuit ("the 128-neuron design"), and a first circuit of the baseline. Where the text
says "the alternative baselines", it means the SRAM design and the 128-neuron design.

## Checks worth running on every measurement

| check | expect | where it shows |
|---|---|---|
| SDF annotation errors in the gate-level simulation | 0 | `SDF ERROR` lines in the simulator log |
| SPEF entries that OpenSTA cannot match | 0 | `spef line N, net/instance ... not found` in the STA log |
| black boxes created by OpenSTA | physical cells only (tap, fill, decap, diode) | `Creating black box for ...` in the STA log |
| liberty of every macro read | present, at the analysed corner | a black-boxed macro has no power at all |
| gate-level outputs against the RTL outputs | bit-exact on every cycle of the window | compare the output files |
| testbench stimulus | at least one item read | a missing file reads as an empty stream and "passes" |
| reference design measured twice | the same number to the last digit | the flow is deterministic; a difference means a hidden input |

Scripts that read a file only "if it exists" (an optional liberty, an optional image) turn a typo or a broken
symlink into a silently wrong result. Make them fail instead.

## 1. Escaped hierarchical names (the costliest one)

**What happens.** A module kept through synthesis (`(* keep_hierarchy *)`) or a cell inside a generate block ends up
in the flat routed netlist with an escaped name that carries the hierarchy: `\u_rom.u_col_0/_307_`,
`\g_ws[9].u_icg`, `\u_demux/_000_`. A clock-gate wrapper module is enough to produce one (`\u_dmem_icg.u_icg`).

**What breaks.**
- *Icarus SDF annotation.* Icarus splits an SDF instance name at the dot and looks for a scope that does not exist.
  It logs `SDF ERROR: ... Cannot find u_dmem_icg in scope ...` and simulates those cells without their delays.
  The gate-level activity then misses the glitches of that logic.
- *OpenSTA SPEF reading (OpenSTA 2.6, the OpenLane 2 build).* The SPEF declares `*DIVIDER /`, so OpenSTA read every
  slash in a name as a hierarchy divider and found no such net. OpenROAD writes three spellings: `a\.b\/c`, `a\.b/c`,
  and the bare `a/c` for a net of a sub-module without a dot in its path. The unmatched nets lose their parasitics, so
  their switching power and their wire delay are missing.
- *OpenLane 2's own sign-off timing* (`OpenROAD.STAPostPNR`) read the same SPEF and lost the same parasitics. Its
  setup and hold slacks were optimistic for those nets.
- *OpenSTA 2.7* (LibreLane 3.0.16) reads these SPEF names correctly: the SPEF that lost 803 757 entries before loses
  none, and `report_parasitic_annotation` lists only drivers without a net. The SDF problem of Icarus remains.

**How large.** Our 128-neuron design, with one ROM column module per neuron, had 40 184 SDF errors and 803 757
unmatched SPEF entries. Its published average power rose from 7.00 µW to 8.16 µW (+17 %) once both were fixed; the SRAM
design rose from 7.55 to 8.01 µW. (After the timing changes of section 5 and hardening again, the official values with
OpenLane 2 were 8.18 and 8.05 µW.) The OpenLane 2 timing of the same run had about 800 000 unmatched entries.

**Fix.** `legal_names.py` gives every escaped identifier a plain name (special characters replaced by `_`, a suffix
if the name exists), consistently in the netlist, the SDF and the SPEF, in all three SPEF spellings. The gate-level
simulation, the power analysis and the sign-off timing (`signoff_sta.tcl`) all run on these renamed copies, so the
names in the waveform, the activity file and the parasitics agree. A flat design whose only escaped names are nets
without a slash (`\g_ffs.s_pad[0]`) reads correctly without renaming.

The same problem appeared with OpenROAD-flow-scripts (ASAP7) and an older OpenSTA: a design with kept hierarchy lost
millions of SPEF entries there. Keep counting the `not found` warnings: OpenSTA 2.7 still prints one for every SPEF
entry it cannot place.

## 2. SDF annotation with Icarus Verilog

- **Icarus aborts on SDF it cannot parse.** `sdf_sanitize_for_icarus.py`:
  - fixes the `a::b` triplets;
  - drops `INTERCONNECT` (wire delays) and `TIMINGCHECK`;
  - turns `(COND ...) (IOPATH ...)` into plain `IOPATH`s;
  - drops `IOPATH`s on bus bits (a macro's `dout[0]`);
  - drops cells left without paths.

  The cell delays still include the load of the wires.
- **A macro has no IOPATH after sanitising.** Its outputs need a simulation model with the output delay built in
  (`flow/macros/sram22_2048x32m8w8/sram22_2048x32m8w8_tdout.v` for annotated runs, the functional model otherwise).
- **Broken PDK timing models.** `sky130_fd_sc_hd__lpflow_bleeder_1` references `VPWR` without declaring it when power
  pins are off. `sky130_timing_icarus_fixes.v` defines its include guard and a no-op model; it has to be read before
  the library. Compile with `-gspecify -Ttyp`.
- **Physical-only cells** (taps, fill, decaps, antenna diodes) appear in the routed netlist without simulation models,
  and in a sparse layout they are most of the instances: about a million of the SRAM design's 1.07 million at
  20 % utilisation. They have no logic and no delays, but Icarus' SDF annotation slows down with the instance count.
  `strip_phys_cells.py` removes them from the simulated copy of the netlist; OpenSTA reads the full netlist, so that
  their leakage stays in the power. `gen_phys_stubs.py` writes empty modules for any that remain.
- **Other PDKs.** An SDF entry that does not match the model's `specify` paths is skipped, not reported as fatal. The
  GF180 Icarus models declare edge-sensitive paths for XOR/XNOR (`(posedge A1 => (Z:A1))`) and conditional paths for
  the MUXes, while the SDF has plain `IOPATH A1 Z`. Every such cell keeps the model's placeholder delay of 1.0.
  Count the `SDF ERROR` and `Unable to match ModPath` lines on every run.

## 3. Activity-based power in OpenSTA

- **The root clock network is charged at the full clock rate.** Between the clock port and the first clock gate,
  OpenSTA takes the activity from the clock definition, whatever the annotation says. A decoder that stops its clock
  between bins runs it 0.16 to 1.1 % of the time, so this part dominates the report. On one of our sessions OpenSTA
  reported 28.85 µW, and the true value is 8.08 µW.
  - `root_clock_correction.py` finds the root network and scales the power the clock causes there by the measured
    clock duty d. Buffers and inverters: (1 − d) × (internal + switching). Clock gates and other cells on the root:
    (1 − d) × the energy of their clock pin, taken from a second OpenSTA run with the clock alone. Scaling their
    whole internal power would also scale the measured power of their other pins (a flip-flop's output, a clock
    gate's enable and gated clock), and a flip-flop on the root clock would look almost free when its output toggles.
    On the alternative baselines the difference is 0.004 µW or less; on a design with its registers on the root
    clock it would not be.
  - Gate clocks with the library's integrated clock gate (`sky130_fd_sc_hd__dlclkp`), instantiated directly (no
    wrapper, see section 1). A clock gated with ordinary logic ends the root walk, and its subtree is not corrected.
- **Do not stop the clock propagation at the clock gates** (`set_clock_sense -stop_propagation` on their outputs) when
  the activities are per-cycle toggle counts. OpenSTA converts them to rates with the clock that reaches each pin;
  behind a stopped gate output no clock arrives, and the internal and switching power of everything downstream becomes
  zero while flip-flops and the clock tree still look normal. In one study the combinational group fell from 0.25 µW to
  8·10⁻¹¹ W this way. The sky130 `dlclkp` cell carries `clock_gating_integrated_cell`, so OpenSTA handles the gated
  subtrees itself; this flow uses no stop. Check that the combinational group is a plausible share of the dynamic power:
  in the alternative baselines 8–27 % of OpenSTA's dynamic power, 63–83 % after the root-clock correction (`power.json`
  records the group totals).
- **Unannotated inputs default to 0.1 transitions per cycle.** Set `set_power_activity -input -activity 0 -duty 0`
  before the measured activities, so that only measured toggles count.
- **Store toggle counts, not waveforms.** A VCD of a 100 000-cell netlist over 5000 bins is far too large to keep.
  The simulator writes it into a FIFO; `vcd_toggles.c` counts transitions and high time per signal with the rules
  of OpenSTA's `read_power_activities -vcd`. Those rules: the initial value does not count, and a change involving x
  or z counts half. `toggles_to_activity.py` then writes per-pin `set_power_activity` commands. Dump every level of
  the design, so that cell pins and not only nets are annotated.
- **Decap cells leak.** With the standard fill, decap cells made up 0.26 µW of a 1.87 µW measurement. The
  challenge's flow fills with plain fill cells (`DECAP_CELLS: []`), so the leakage counted is that of the logic and
  the macros.
- **Hold buffers cost power.** Generous hold margins (0.5 ns in our earlier flow) give robust timing, but the hold delay
  cells drew about 0.5 µW in the alternative baselines. The challenge's flow repairs hold a second time after global
  routing, with a 0.3 ns margin: that meets hold at every corner with a third fewer hold buffers than 0.5 ns after
  clock-tree synthesis (section 6).

## 4. The SRAM22 macro (`sram22_2048x32m8w8`)

- **Energy counted twice.** The as-generated liberty lists every internal energy once per supply pin and once per
  ground pin, and OpenSTA sums them. Use a supply-only copy for power:
  `sram22_2048x32m8w8_tt_025C_1v80_pwr.lib`.
- **Read energy weighted with the wrong probability.** The clock-pin energy depends on the state of the control pins
  (`when : "!we&ce"` for a read, `"we&ce"` for a write). OpenSTA weights it with the time-averaged duty of `ce`. When
  the macro's clock is gated or stopped, `ce` is high at nearly every clock edge, but low on average. Each access is
  then counted with a weight close to the clock's duty instead of 1, and the read energy comes out too low by roughly
  1/duty.
  - `macro_state_correction.py` conditions the duties on the clock running:
    duty_cond = (duty − v_idle (1 − d_clk)) / d_clk, where d_clk is the fraction of cycles with a macro clock edge
    and v_idle is the pin's value while the clock is stopped.
  - The activity file prints duties with six decimals: compare them with a tolerance.
  - In our SRAM design the correction adds 0.27 to 0.58 µW of 7.8 to 10.5 µW.
- **The layout views needed fixes before OpenLane, LibreLane and Magic accepted them** (all in the shipped views).
  - The GDS top cell lacked a `prBoundary` (235/4) shape.
  - The LEF blocked all of met2 (`OBS`), so the power grid could not reach the supply pins.
  - The power grid needs `add_pdn_connect -grid macro -layers "met2 met4"` (`flow/pdn_cfg_sram22.tcl`), or the
    macro's supply pins stay unconnected.
  - LibreLane checks every file named in the configuration when it loads it, so the GDS must exist even when the
    flow stops before streamout.
- **Give LibreLane the timing liberty** in the `MACROS` section, so that paths into and out of the macro are timed.
- **Unrealistic limits in older views.** Liberties generated before September 2026 set a maximum transition of 0.04 ns
  on the data outputs, which the macro's own output slew (0.6 to 0.9 ns) violates; upstream now sets 0.351 ns, as do
  the shipped views. The clock pin's limit (0.35 ns) is real: buffer the macro clock. Driven by its clock gate alone,
  the pin of the SRAM design saw 1.15 ns at the typical corner and 1.85 ns at the slow one; two clock
  inverters (`clkinv_4`, then `clkinv_16`) bring it to 0.27 and 0.43 ns. No cell of the library meets the limit at
  the slow corner: the macro's liberty measures slew from 10 to 90 % of the swing and the standard cells from 20 to
  80 %, so the limit means 0.26 ns in the cells' terms, and the fastest cell, `clkinv_16`, gives 0.32 ns there.
- **Corners.** The SRAM22 views come with liberties for tt 1.8 V 25 °C, ss 1.6 V 100 °C and ff 1.95 V −40 °C only.
  Give LibreLane one per corner (`"*_tt_025C_1v80"`, `"*_ss_100C_1v60"`, `"*_ff_n40C_1v95"`): with a single liberty
  under `"*"`, every corner times the macro with that one. An analysis at a corner without a liberty makes the macro a
  black box and drops its power without failing.
- **Leakage.** 2.3 µW per instance at the typical corner, however few words are used.

## 5. Synthesis and place-and-route

- **A large constant table as one flat `case`.** 230 kbit of weights synthesised into one web of shared logic that
  placement could not keep local (5.5 of 6.8 m of wire); the design did not route at 20 % or 30 % utilisation. One
  module per output column with `(* keep_hierarchy *)` keeps each column next to its consumer and routes. It also
  creates the hierarchical names of section 1.
- **A register behind a constant ROM.** Yosys folds the register behind a ROM into the ROM's read port only if
  nothing sits between them. With a range check or a multiplexer in between, it pushes the address register through
  the ROM instead, and duplicates a register of the full row width: 1024 extra flip-flops, 37 % more clocked cells.
  Compare the flip-flop count of the synthesis report with what the RTL declares.
- **Utilisation.** The SRAM design measured 7.28 µW at 30 % and 7.55 µW at 20 % on one session; with
  OpenLane 2 a feedforward core went the other way (2.38 µW at 30 %, 2.22 µW at 20 %: longer detours in the denser
  core, more clock buffers in the larger one). Utilisation moves the power by a few per cent and matters mostly for
  whether a design routes at all.
- **Weak fanout trees (LibreLane 3.0.16).** Its OpenROAD repairs long nets with fanout trees of the smallest allowed
  buffer and does not size them (OpenROAD issue #10622): by default the slow delay cell `clkdlybuf4s25_1`, which the
  flow excludes (`EXTRA_EXCLUDED_CELLS`), and then `buf_1`. The post-route slew violations at the typical corner rose
  from 66 with OpenLane 2 to 3 209 in the SRAM design; a second design repair after global routing
  (`RUN_POST_GRT_DESIGN_REPAIR`) brings them down to 1 039. The logic switches about as often as before but costs
  15 to 25 % more per transition. Compare the slew violations with the previous flow whenever a tool changes.
- **Heuristic antenna diodes** broke legalisation at high utilisation (`RUN_HEURISTIC_DIODE_INSERTION: false`).
- **Tap cells** grow with the core area, not with the design. Leave them out of cell counts
  (`design__instance__count__stdcell` includes them; it excludes fill).
- **Detailed routing** can run for a day without converging. A watchdog on the violation count per router
  iteration stops hopeless runs early (`harden.sh`).
- **Global routing can hang too.** At 40 % and 50 % utilisation, global routing of a version of the baseline was
  still congested after 7.5 hours; another version spent 20 hours in the design repair after global routing, which
  reroutes incrementally, before OpenROAD crashed. `harden.sh` stops global routing and the repair after it at
  8 hours and counts the attempt as not routable. It also repeats an attempt once after a tool crash: one crash hit
  the unchanged baseline, and an identical rerun passed.
- **Drive-1 cells.** The PDK's list of cells kept out of synthesis (`no_synth.cells`) holds every drive-1 logic cell,
  and the OpenROAD of LibreLane 3.0.16 does not size cells down, so our first designs were built of drive-2 cells
  only. A drive-1 cell has about half the input capacitance of its drive-2 version and draws 30 to 55 % less internal
  energy per transition; on the short nets inside a neuron it is strong enough. Netlists of drive-1 cells
  instantiated under `NEAT_SYNTH` cut the power of the baseline's neuron datapaths by 23 % and that of its ROM columns
  with their row codes by 30 %. Synthesis now uses drive-1 cells too (`flow/sky130_hd_no_synth_drive1.cells`). At a
  given utilisation the core then shrinks with the cell area, so routing gets tighter, and drive-1 logic needs more
  hold cells (section 6).
- **Each clock gate costs a clock tree.** Clock-tree synthesis makes every clock-gate output a clock root of its own,
  with a `clkbuf_16` root buffer and leaf buffers even for six flip-flops: about 0.5 pJ per clock pulse. A gate pays
  only when it stays closed for many cycles over many flip-flops. Gating the six high bits of every membrane of the
  baseline separately (they change in about one update in seven) raised its power by 9 %; one gate per 16 neurons on
  its spike register lowered it. On another design with many clock gates we measured 6.7 % less power with a
  `clkbuf_4` root buffer (`CTS_ROOT_BUFFER`); the challenge keeps LibreLane's default.
- **The clock routing rule.** By default LibreLane routes the upper clock nets with double spacing
  (`CTS_APPLY_NDR: half`). In designs with many gated clock nets, such as latch memories with one gate per row, this
  rule can decide whether a design routes, and `none` helps. The challenge keeps the default. At 40 % and 50 %
  utilisation the global router dropped the rule on the clock nets of the baseline's configuration words and stayed
  congested.
- **Clock gates without a clock (LibreLane 3.0.16).** Its OpenROAD's clock-tree synthesis moves every clock gate to
  the centre of the gate's sinks, and when that point is already taken it can leave one gate's clock pin unconnected
  (OpenROAD issue #9816, fixed upstream later): the latch row or register bank behind it is never clocked. It hit
  latch memories with 113 and 165 row clock gates on one gated clock in 3 of 4 layouts; designs with few gates per
  clock net have not shown it. LibreLane notices only after detailed routing, hours later. `harden.sh` checks the
  netlist as soon as clock-tree synthesis has ended (`tools/check_clock_gates.py`), stops the run, and repeats the
  attempt with the gates placed at the centre of their sinks and fixed before clock-tree synthesis
  (`tools/firm_clock_gates.tcl`). Fixing the gates where global placement left them is not enough: their clock wires
  get long and detoured, and hold fails.
- **Every register needs `clk`.** A register clocked by a data signal (the tick), by another register (a ripple
  counter) or by a clock made with ordinary logic has no clock in the constraints: none of its paths is timed, so a
  worst-slack check passes it unseen, and only a warning of the sign-off timing ("unclocked register/latch pins")
  shows it. `check_metrics.py` rejects such a layout.
- **Timing exceptions change the netlist.** Waiving the paths of latches hid them from timing, and removing the waiver
  made the resizer add hold buffers (53 more in our SRAM design, 930 more in the 128-neuron design). Any change to the
  SDC means hardening again.

## 6. Timing sign-off

- Time the routed design on the renamed netlist and SPEF (section 1); our `harden.sh` runs `signoff_sta.tcl` for that
  at the nominal typical corner. OpenLane 2's own slacks were wrong for designs with hierarchy; LibreLane's (OpenSTA
  2.7) agree with `signoff_sta.tcl` to eight digits on our designs, so the flow takes the other eight corners from
  LibreLane.
- **Sign off at every corner, not only the typical one.** With LibreLane's default hold margins, both alternative
  baselines met hold at the typical corner and failed it at the fast corner, by up to 0.16 ns on 374 endpoints in the
  SRAM design. A hold failure does not depend on the clock period: such a circuit fails on fast silicon at any clock.
  The repairs estimate the wires of every corner alike, before detailed routing, and missed the worst paths of the
  baselines, which cross gated clock subtrees, by up to 0.2 ns: LibreLane's second repair after global routing found
  nothing to fix at its default margin of 0.05 ns. With a 0.3 ns margin there, all nine corners passed (+0.14 ns at the
  fast corner); the 0.5 ns margins of our earlier flow passed too, with half again as many hold buffers. The error
  depends on the design, so `harden.sh` hardens a layout that fails only on hold again with 0.4 and then 0.5 ns. On a
  larger design with two levels of small clock gates the error was larger: 0.31 ns at the typical corner on the worst
  path, and 0.68 ns over the nine corners. Routing made the clocks behind the second-level gates late, the repair
  after global routing stalled on one endpoint (`RSZ-0064`), and neither retry closed hold
  ([submissions/hypergrey_3/EVALUATION.md](../submissions/hypergrey_3/EVALUATION.md)). A setup failure at the slow
  corner can be traded for a slower clock, but in a real-time design that may break the deadline, so the challenge
  checks setup at every corner too.
- **The hold requirement is larger than the margin.** LibreLane's constraints, and ours derived from them, apply the
  clock uncertainty (`CLOCK_UNCERTAINTY_CONSTRAINT`, 0.25 ns) to hold as well as setup, and derate early paths by
  5 %; the repair's margin (0.3 ns) comes on top. On the baseline's membrane loops, a path from register to register
  needed about 0.52 ns at the fast corner. State the hold uncertainty with any result.
- **Hold repair moves the power.** The repair puts its delay cells where it finds a short path. In the baseline's
  fast drive-1 neuron logic, which loops back to its own membrane register, it placed about 8 600 delay cells inside
  the logic, where every glitch toggles them: 0.83 µW of 6.37 µW on one session. One delay cell at each membrane bit,
  written in the RTL (`sky130_fd_sc_hd__dlygate4sd3_1` under `NEAT_SYNTH`), switches only when the bit changes; the
  delay cells on the membrane paths then drew 0.29 µW.
- **Check that the constraints mean what they say.** OpenLane 2's `base.sdc`, from which ours was derived, computed
  the derating as `TIME_DERATING_CONSTRAINT / 100`; the PDK sets the integer 5, Tcl's integer division gives 0, and
  every run was timed without the intended 5 % derating. LibreLane divides by 100.0, and so does our SDC now.
- A false path removes a path from every check. Keep exceptions to what is provably static (here only the reset),
  so that "timing met" means what it says.
- OpenSTA times latch inputs against the latch's opening edge. A flip-flop-to-latch path can show little setup slack
  although the latch stays transparent for half a period.

## 7. Simulation, testbenches and long runs

- **An empty stimulus is not a pass.** `$readmemh` of a missing file leaves the memory unset; a testbench that counts
  zero bins and reports no overrun "passes". Fail when the stimulus is empty.
- **Simulate what synthesis reads.** A simulator and a synthesis tool can read different designs from the same files:
  `` `ifdef __ICARUS__ `` (defined by Icarus), `SYNTHESIS` and `YOSYS` (defined by Yosys), the macros LibreLane adds,
  initial values, `===` on unknown values, hierarchical references into the testbench. Before the launch we had the
  evaluation attacked on purpose. One attack used this to give a session the score 0.968 in RTL simulation with a
  netlist that decoded at 0.664; a gate-level check of the first 5000 bins could not see it, because the trick
  started after bin 5000. The evaluation therefore lets
  LibreLane's Yosys read and elaborate the RTL with the synthesis defines (processes into logic, `===` as `==`,
  writable memories as registers, no initial values) and simulates that text over the whole test block
  (`tb/run_rtl.sh --synth-view`, about as fast as the RTL). A whole test block of the hardened netlist at zero delay
  would have taken 9 to 25 hours per session.
- **Run submitted code in a sandbox.** A pipeline and a Verilog simulation run as the user who starts them: `$fopen`
  in a testbench-driven design can write any file that user can. `evaluate/sandbox.py` uses Linux Landlock, which
  needs no privileges (bubblewrap needs user namespaces, which Ubuntu restricts with AppArmor): only the listed
  folders are visible and writes go to the run's own folder. Landlock blocks TCP, but neither UDP nor unix sockets,
  and a unix socket is a way out: in the same test a pipeline asked the user's systemd, over its D-Bus socket, to run
  a command outside the sandbox, and read the test labels with it. A seccomp filter therefore refuses every socket but
  netlink and unix sequenced-packet sockets (CUDA needs those; here only root's udev listens on one); pipes and socket
  pairs between the pipeline's own processes still work. The Python environment
  comes from `sys.prefix`: a path derived from a bare `python3` once opened the parent folder of the repository.
  CUDA needs write access to `/proc`.
- **One-sided checks.** A recurrent network that is active without input gives an output with variance but no
  relation to the labels, so its R² is negative, sometimes far below zero. A check meant to catch a design that
  decodes without input must only reject a positive R².
- **Memory.** Compiling an annotated simulation of a 100 000-cell netlist with Icarus takes up to 10 GB. Six of them
  at once ran the machine out of memory, and the kernel killed one compilation and other users' processes. Stagger
  them.
- **Runtime.** 5000 bins of a real-time stream with a mostly stopped clock take 2.5 to 7 hours per session at gate
  level for netlists of 61 000 and 103 000 cells, and took 5 to 10 hours before the physical-only cells were left out
  of the simulated netlist. The per-pin power analysis takes about a minute.
- **Reuse a simulation only for identical inputs.** Key it on a hash of the netlist, SDF, SPEF, stimulus and image,
  leaving out the `*DATE` and `(DATE ...)` header lines, which change on every run.
- **Stop LibreLane through its process group.** LibreLane runs under `nix develop` with many child processes. Start it
  with `setsid` and signal the group, or children keep running.
- **Do not edit a running shell script in place.** Bash reads scripts incrementally, and an edit corrupts the run
  that is reading the file. Write a new file and rename it over the old one.

## 8. Training and reproducibility

- **Fix Python's hash seed before LibreLane starts.** LibreLane 3.0.16 hands OpenROAD the list of excluded cells in
  the order of a Python set, which changes with every run, and OpenROAD breaks some ties by that order and by memory
  address: the same configuration can give two different layouts. `harden.sh` exports `PYTHONHASHSEED=0`. The
  addresses also depend on the lengths of the file paths, so only a run in the same directory is guaranteed to repeat
  a layout exactly; upstream fixed the tie in June 2026 (OpenROAD PR #10573, due in LibreLane 3.1).
- **float32 sums depend on memory layout.** numpy float32 reductions such as `mean` and `std` depend on the memory
  alignment of the array, so the same data loaded twice can give different statistics. Compute them in float64 and
  round them.
- **Pin library versions and set every determinism switch.** The regeneration check compares trained parameters bit
  for bit (torch 2.2.2, numpy 1.26.4 here).
- **Quantisation-exact training.** The circuit saturates after every add, a vectorised training model only once per
  bin. Train at state widths where nothing saturates, check that the integer model reproduces the trained model
  exactly, and evaluate the circuit at its own widths with the integer model.
- **Report the spread of a recipe over many seeds.** Three seeds suggested a standard deviation of 0.017 in R²; ten
  seeds gave 0.0095. A single shipped seed can be the best of ten.

## 9. Tool versions used

LibreLane 3.0.16 (commit `01ddb25`, Nix flake) with its OpenROAD, Yosys 0.62 and OpenSTA 2.7.0; open_pdks
`8afc8346a57fe1ab7934ba5a6056ea8b43078e71`; OSS CAD Suite 2026-10-24 (Icarus Verilog 14.0 devel, Yosys 0.70). The
numbers quoted above from before 25 October 2026 were measured with OpenLane 2.3.10, open_pdks `c6d73a35` and the
OSS CAD Suite of 2024-08-07. Details and installation: `env/SETUP.md`. How the flow is put together: `flow/README.md`.
