#!/usr/bin/env bash
# RTL simulation of a submission on one token stream: Icarus Verilog with the testbench tb/tb_neat.v, which loads the
# session's configuration image through the port first. With --synth-view it simulates the synthesis view instead:
# LibreLane's Yosys elaborates the RTL with the defines of the synthesis, without mapping it to cells, and Icarus
# simulates that text with the sky130 cell models.
# Usage: tb/run_rtl.sh <submission dir> <session> <stream.hex> <out dir> [n_bins] [--synth-view]   (--help explains it)
# Writes <out dir>/out.txt (one line per bin), sim.log, iverilog.log and rt.json; the exit status is 0 when real time is
# met, decided from out.txt (flow/tools/rt_stats.py). Every tool runs in the sandbox of evaluate/sandbox.py; the
# simulation may use the processor time that is left of the 18 days of the evaluation (NEAT_DEADLINE_FILE, kept by
# evaluate/deadline.sh; without it, 18 days), the compile and Yosys 12 hours. For tests and experiments:
# LOAD_HEX_OVERRIDE (another image), EXTRA_DEFS (more iverilog options), SIM_TIMEOUT_S (the limit of the simulation,
# in seconds of processor time).
# The rules: RULES.md, sections 2 and 8; the testbench and its output: INTERFACE.md.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: tb/run_rtl.sh <submission dir> <session> <stream.hex> <out dir> [n_bins] [--synth-view]
RTL simulation of a submission on a token stream; <out dir> gets out.txt (one line per bin), sim.log and rt.json.
  n_bins        only the first n_bins bins of the stream (default 0: all of them)
  --synth-view  the synthesis view instead of the RTL: the circuit as LibreLane's Yosys reads the Verilog (needs the
                PDK and LibreLane)
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
POS=(); VIEW=rtl
for a in "$@"; do if [[ "$a" == --synth-view ]]; then VIEW=synth; else POS+=("$a"); fi; done
[[ ${#POS[@]} -eq 4 || ${#POS[@]} -eq 5 ]] || usage 2
[[ -d "${POS[0]}" ]] || { echo "tb/run_rtl.sh: the folder ${POS[0]} does not exist"; exit 2; }
[[ -f "${POS[2]}" ]] || { echo "tb/run_rtl.sh: the stream ${POS[2]} does not exist." \
                               "data/make_all.sh makes the streams (README.md, quick start)."; exit 2; }
T="$(cd "$(dirname "$0")" && pwd)"
source "$T/../env/env.sh" > /dev/null
neat_needs iverilog
[[ "$VIEW" == rtl ]] || neat_needs pdk librelane
SUB="$(cd "${POS[0]}" && pwd)"; S="${POS[1]}"; OUT="${POS[3]}"; NB="${POS[4]:-0}"
[[ "$NB" =~ ^[0-9]+$ ]] || usage 2
STREAM="$(cd "$(dirname "${POS[2]}")" && pwd)/$(basename "${POS[2]}")"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
SUBM="$("$NEAT_PYTHON" "$T/../evaluate/subm.py" "$SUB/submission.json" "$S")"
eval "$SUBM"                                               # RTL_FILES INCDIR CLK_NS TOP MACRO_*
TICKS=$(grep -c -i -x ff "$STREAM" || true)
BINS=$(( NB > 0 && NB < TICKS ? NB : TICKS ))
DEADLINE=$(( $(date +%s) + 18 * 86400 ))       # the end of the 18 days of the evaluation (RULES.md, section 8) ...
[[ ! -s "${NEAT_DEADLINE_FILE:-}" ]] || DEADLINE=$(< "$NEAT_DEADLINE_FILE")   # ... kept by evaluate/deadline.sh

ARGS=(-g2012 -I "$INCDIR" -o sim.vvp -DCLK_PERIOD_NS="$CLK_NS" -DN_BINS="$NB" -DPROGRESS
      -DSTREAM_HEX="\"$STREAM\"" -DOUT_FILE="\"$OUT/out.txt\"")
IMAGE="${LOAD_HEX_OVERRIDE:-$INCDIR/neat_weights.hex}"
[[ -s "$IMAGE" ]] && ARGS+=(-DLOAD_HEX="\"$IMAGE\"")
read -r -a EXTRA <<< "${EXTRA_DEFS:-}"
MACROS="$T/../flow/macros"
MACRO_SRC=()
[[ -n "$MACRO_INSTANCES" ]] && MACRO_SRC=("$MACROS/$MACRO_CELL/$MACRO_CELL.v")    # its simulation model
LIB=sky130_fd_sc_hd
MODELS="$PDK_ROOT/$PDK/libs.ref/$LIB/verilog"
# the sandbox of every tool that reads the submission: the submission, the testbench, the tools; write <out dir> only
SANDBOX=("$NEAT_PYTHON" "$T/../evaluate/sandbox.py" --ro "$SUB" --ro "$T" --ro "$MACROS" --ro "$OSS_CAD_SUITE"
         --ro "$MODELS" --ro "$(dirname "$STREAM")" --ro "$(dirname "$IMAGE")" --rw "$OUT")

cd "$OUT"
rm -f out.txt rt.json synth_view.v
if [[ "$VIEW" == synth ]]; then
  # Yosys from LibreLane's Nix environment: the environment is resolved here, the binary runs in the sandbox (nix
  # develop needs the Nix daemon's socket, which the sandbox refuses)
  YOSYS=$(nix --extra-experimental-features "nix-command flakes" develop --accept-flake-config "$LIBRELANE_ROOT" -c \
          bash -c 'command -v yosys' 2> /dev/null || true)
  [[ -x "$YOSYS" ]] || { echo "LibreLane's Yosys not found (nix develop $LIBRELANE_ROOT)"; exit 1; }
  # the defines of the synthesis: flow/config.template.yaml (VERILOG_DEFINES) and LibreLane 3.0.16
  # (scripts/pyosys/synthesize.py); Yosys itself defines SYNTHESIS and YOSYS. File names are quoted in the script and
  # may not hold a double quote or a line break; the include directory, which Yosys takes unquoted, must be a plain
  # path.
  LIBERTY="$PDK_ROOT/$PDK/libs.ref/$LIB/lib/${LIB}__tt_025C_1v80.lib"
  [[ "$INCDIR" =~ ^[A-Za-z0-9_./+-]+$ ]] ||
    { echo "the path $INCDIR has characters that a Yosys script cannot take"; exit 1; }
  for f in "$LIBERTY" ${MACRO_SRC[@]+"${MACRO_SRC[@]}"} "${RTL_FILES[@]}"; do
    [[ "$f" != *[\"$'\n']* ]] || { echo "the path $f has characters that a Yosys script cannot take"; exit 1; }
  done
  DEFINES="-DNEAT_SYNTH -DPDK_${PDK//-/_} -DSCL_$LIB -D__librelane__ -D__pnr__"
  quote() { local f; for f in "$@"; do printf ' "%s"' "$f"; done; }
  {
    echo "read_liberty -lib$(quote "$LIBERTY")"
    [[ -z "$MACRO_INSTANCES" ]] || echo "read_verilog -lib -sv$(quote "${MACRO_SRC[0]}")"
    echo "read_verilog -sv $DEFINES -I $INCDIR$(quote "${RTL_FILES[@]}")"
    echo "hierarchy -check -top $TOP"
    echo "proc -noopt"                                     # no constant folding: a wide mask stays one vector op
    echo "chtype -map \$eqx \$eq -map \$nex \$ne"          # silicon has no x: === and !== compare like == and !=
    echo "memory_collect"
    echo "memory_map r:WR_PORTS>0"                          # writable memories: registers without initial contents
    echo "opt_clean"
    echo "setattr -unset init"                              # registers have no initial value in silicon
    echo "write_verilog -noattr synth_view.v"
  } > synth_view.ys
  "${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" --ro "$PDK_ROOT/$PDK/libs.ref/$LIB/lib" --ro /nix/store -- \
    timeout -k 60 12h "$YOSYS" -q -l yosys.log synth_view.ys > yosys.out 2>&1 ||        # the sandbox's messages too
    { echo "Yosys could not elaborate the design (see $OUT/yosys.log and yosys.out)"; tail -n 5 yosys.log yosys.out
      exit 1; }
  TASKS='\$(display|write|strobe|monitor|fwrite|fdisplay|finish|stop)\b'      # Yosys keeps $display as $write
  if grep -n -E "$TASKS" synth_view.v > synth_view_tasks.txt; then
    echo "FAIL: the synthesis view prints or stops the simulation (see $OUT/synth_view_tasks.txt)"
    exit 1
  fi
  rm -f synth_view_tasks.txt
  SOURCES=("$MODELS/primitives.v" "$MODELS/$LIB.v" "$OUT/synth_view.v")
  ARGS+=(-DFUNCTIONAL -DUNIT_DELAY=)
else
  SOURCES=("${RTL_FILES[@]}")
fi
"${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" -- timeout -k 60 12h iverilog "${ARGS[@]}" ${EXTRA[@]+"${EXTRA[@]}"} \
  "$T/tb_neat.v" "${SOURCES[@]}" ${MACRO_SRC[@]+"${MACRO_SRC[@]}"} 2> iverilog.log || { cat iverilog.log; exit 1; }
STATUS=0
[[ ! -s "${NEAT_DEADLINE_FILE:-}" ]] || DEADLINE=$(< "$NEAT_DEADLINE_FILE")   # it may have moved (a pause)
SIM_LIMIT=${SIM_TIMEOUT_S:-$(( DEADLINE - $(date +%s) ))}       # what is left of the 18 days, in s of processor time
if (( SIM_LIMIT > 0 )); then
  # The limit counts processor time (RLIMIT_CPU: SIGXCPU at the soft limit), so that a pause of the machine does not
  # count. The hard limit stays open, so that the organisers can raise the limit of a running simulation
  # (evaluate/deadline.sh).
  ( time "${NEAT_LOWPRI[@]}" "${SANDBOX[@]}" -- prlimit --cpu="$SIM_LIMIT:unlimited" --core=0 vvp -n sim.vvp ) \
    > sim.log 2>&1 || STATUS=$?
  [[ $STATUS -ne 152 ]] ||
    echo "FAIL: the simulation reached the time limit of the evaluation and was stopped" >> sim.log
else
  : > out.txt; echo "FAIL: the time limit of the evaluation was over before the simulation started" > sim.log
fi
grep -E "^TB: clock|^RT:|^PASS|^FAIL|OVERRUN|^real" sim.log || true
"$NEAT_PYTHON" "$T/../flow/tools/rt_stats.py" out.txt sim.log --bins "$BINS" -o rt.json --summary
