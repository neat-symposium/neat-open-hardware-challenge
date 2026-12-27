#!/usr/bin/env bash
# Gate-level simulation of a hardened run on a token stream (Icarus Verilog): cell delays of the typical corner
# annotated from the SDF, the waveform streamed through a FIFO into the toggle counter (per-signal transition counts and
# high times; the waveform itself is never stored).
#
# Usage: flow/gls.sh <run dir> <submission dir> <session> <stream.hex> <out dir> [n_bins (default 5000)] [--zero-delay]
# Output in <out dir>: out.txt (bin x y latency_ns t_out_ns), sim.log, toggles.tsv, rt.json (the real-time summary of
# flow/tools/rt_stats.py, decided from out.txt, with the count of SDF annotation errors), and the renamed copies
# design.nl.v / design.sdf / design.spef that the simulation and
# the power analysis (flow/power.sh) both use: hierarchical names are made plain first (flow/tools/legal_names.py),
# because Icarus cannot annotate cells whose names contain a dot. The simulation reads design.sim.v, the same netlist
# without its physical-only cells (fill, taps, decaps, diodes; flow/tools/strip_phys_cells.py): they have no logic, but
# they are most of the instances of a sparse layout and slow the SDF annotation down. OpenSTA reads the full netlist.
# Not modelled: wire delays (the SDF interconnect delays are dropped; cell delays include the load of the wires).
# The compile, the simulation and the toggle counter run in the sandbox of evaluate/sandbox.py: they write only
# <out dir>. The simulation may use the processor time that is left of the 18 days of the evaluation
# (NEAT_DEADLINE_FILE, kept by evaluate/deadline.sh; without it, 18 days; GLS_TIMEOUT_S replaces it, for tests). A
# stopped run fails.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: flow/gls.sh <run dir> <submission dir> <session> <stream.hex> <out dir> [n_bins [--zero-delay]]
Gate-level simulation of a hardened run on a token stream, with the cell delays of the typical corner (flow/measure.sh
calls it); <out dir> gets out.txt, sim.log, toggles.tsv and rt.json.
  n_bins        the bins of the stream to simulate (default 5000)
  --zero-delay  without the delays of the SDF
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
[[ $# -ge 5 ]] || usage 2
F="$(cd "$(dirname "$0")" && pwd)"
source "$F/../env/env.sh" > /dev/null
neat_needs iverilog pdk
RUN="$(cd "$1" && pwd -P)"
SUB="$(cd "$2" && pwd)"
SESSION="$3"
STREAM="$(cd "$(dirname "$4")" && pwd)/$(basename "$4")"
OUT="$5"
NB="${6:-5000}"
MODE="${7:-sdf}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
SUBM="$("$NEAT_PYTHON" "$F/../evaluate/subm.py" "$SUB/submission.json" "$SESSION")"
eval "$SUBM"                                                                 # INCDIR CLK_NS TOP MACRO_*
TICKS=$(grep -c -i -x ff "$STREAM" || true)
BINS=$(( NB > 0 && NB < TICKS ? NB : TICKS ))
DEADLINE=$(( $(date +%s) + 18 * 86400 ))       # the end of the 18 days of the evaluation (RULES.md, section 8) ...
[[ ! -s "${NEAT_DEADLINE_FILE:-}" ]] || DEADLINE=$(< "$NEAT_DEADLINE_FILE")   # ... kept by evaluate/deadline.sh
LIB=sky130_fd_sc_hd
MODELS="$PDK_ROOT/$PDK/libs.ref/$LIB/verilog"
cd "$OUT"

# the toggle counter, built once (atomically: parallel measurements may start together), rebuilt when its source changes
TOG="$F/tools/vcd_toggles"
if [[ ! "$TOG" -nt "$TOG.c" ]]; then cc -O2 -o "$TOG.$$" "$TOG.c" && mv -f "$TOG.$$" "$TOG"; fi

# plain names in the netlist, the SDF and the SPEF of the run
SDF="$(ls "$RUN"/final/sdf/nom_tt_025C_1v80/*.sdf | head -n 1)"
"$NEAT_PYTHON" "$F/tools/legal_names.py" "$RUN/final/nl/$TOP.nl.v" "$SDF" "$RUN/final/spef/nom/$TOP.nom.spef" "$OUT"
# the simulated netlist: without the physical-only cells; any physical-only cell left has no simulation model: an
# empty module
"$NEAT_PYTHON" "$F/tools/strip_phys_cells.py" design.nl.v design.sim.v
MACRO_MODEL=()
[[ -z "$MACRO_INSTANCES" ]] || MACRO_MODEL=("$F/macros/$MACRO_CELL/$MACRO_CELL.v")
"$NEAT_PYTHON" "$F/tools/gen_phys_stubs.py" design.sim.v phys_stubs.v "$MODELS/primitives.v" "$MODELS/$LIB.v" \
  ${MACRO_MODEL[@]+"${MACRO_MODEL[@]}"}

DEFS=(-DUNIT_DELAY='#1' -DCLK_PERIOD_NS="$CLK_NS" -DN_BINS="$NB" -DPROGRESS -I "$INCDIR"
      -DSTREAM_HEX="\"$STREAM\"" -DOUT_FILE="\"$OUT/out.txt\""
      -DDUMP_PATH="\"$OUT/wave.vcd\"" -DDUMP_LEVEL=0 -DDUMP_MODULE=tb_neat.u_dut)
IMAGE="${LOAD_HEX_OVERRIDE:-$INCDIR/neat_weights.hex}"
[[ -f "$IMAGE" ]] ||
  { echo "no configuration image $IMAGE (a design with nothing to configure ships an empty one)"; exit 1; }
[[ -s "$IMAGE" ]] && DEFS+=(-DLOAD_HEX="\"$IMAGE\"")
FLAGS=(-g2012)
# source order matters: the Icarus fixes define the include guards of the broken timing cells before the library is read
SRCS=("$MODELS/primitives.v")
if [[ "$MODE" == "--zero-delay" ]]; then
  DEFS+=(-DFUNCTIONAL)
else
  "$NEAT_PYTHON" "$F/tools/sdf_sanitize_for_icarus.py" design.sdf -o design.icarus.sdf > sdf_sanitize.log
  DEFS+=(-DSDF_ANNOTATE="\"$OUT/design.icarus.sdf\"")
  FLAGS+=(-gspecify -Ttyp)
  SRCS+=("$F/tools/sky130_timing_icarus_fixes.v")
fi
# the SRAM22 model of a declared macro: functional for zero-delay runs, with the output delay for annotated runs
if [[ -n "$MACRO_INSTANCES" ]]; then
  if [[ "$MODE" == "--zero-delay" ]]; then SRCS+=("$F/macros/$MACRO_CELL/$MACRO_CELL.v")
  else SRCS+=("$F/macros/$MACRO_CELL/${MACRO_CELL}_tdout.v"); fi
fi
SRCS+=("$MODELS/$LIB.v" phys_stubs.v design.sim.v "$F/../tb/tb_neat.v")

SANDBOX=("$NEAT_PYTHON" "$F/../evaluate/sandbox.py" --ro "$OSS_CAD_SUITE" --ro "$SUB" --ro "$F" --ro "$F/../tb"
         --ro "$MODELS" --ro "$(dirname "$STREAM")" --ro "$(dirname "$IMAGE")" --rw "$OUT" --)
echo "==> compiling the gate-level simulation ($MODE, $NB bins, clock $CLK_NS ns)"
"${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" timeout -k 60 12h iverilog "${FLAGS[@]}" -o gls.vvp "${DEFS[@]}" "${SRCS[@]}" \
  2> iverilog.log || { tail -n 20 iverilog.log; exit 1; }
rm -f wave.vcd; mkfifo wave.vcd
"${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" "$TOG" -o toggles.tsv wave.vcd 2> toggles.log &
TPID=$!
echo "==> running ($(date +%H:%M:%S))"
STATUS=0
[[ ! -s "${NEAT_DEADLINE_FILE:-}" ]] || DEADLINE=$(< "$NEAT_DEADLINE_FILE")   # it may have moved (a pause)
GLS_LIMIT=${GLS_TIMEOUT_S:-$(( DEADLINE - $(date +%s) ))}       # what is left of the 18 days, in s of processor time
(( GLS_LIMIT > 0 )) || GLS_LIMIT=1                              # over: the simulation stops at once
# The limit counts processor time, as in tb/run_rtl.sh, so that a pause of the machine does not count.
( time "${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" prlimit --cpu="$GLS_LIMIT:unlimited" --core=0 vvp -n gls.vvp ) \
  > sim.log 2>&1 || STATUS=$?
[[ $STATUS -ne 152 ]] || echo "FAIL: the simulation reached the time limit of the evaluation and was stopped" >> sim.log
# a simulation that ended before opening the waveform leaves the counter waiting on the FIFO: release it
if kill -0 $TPID 2> /dev/null && ! grep -q "window start" sim.log; then
  timeout 10 bash -c ': > wave.vcd' || kill $TPID 2> /dev/null
fi
wait $TPID || true
rm -f wave.vcd
grep -E "^TB: clock|^RT:|^PASS|^FAIL|^real" sim.log || true
cat toggles.log
# every delay of the SDF must reach its cell: an annotation error leaves cells without delays and invalidates the run
SDF_ERRORS=$(grep -c -E "SDF ERROR|Unable to match ModPath" sim.log || true)
[[ "$SDF_ERRORS" -eq 0 ]] || echo "ERROR: $SDF_ERRORS SDF annotation errors (see sim.log): the measurement is not valid"
"$NEAT_PYTHON" "$F/tools/rt_stats.py" out.txt sim.log --bins "$BINS" -o rt.json --summary \
  --extra sdf_errors="$SDF_ERRORS" && [[ "$SDF_ERRORS" -eq 0 ]]
