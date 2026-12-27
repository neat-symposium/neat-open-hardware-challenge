#!/usr/bin/env bash
# The organisers' evaluation of one submission (RULES.md, section 8). Every step writes its result into <out dir>; the
# report assembles results.json and report.md. Step 1, the regeneration check on the sandbox data
# (evaluate/regenerate.sh), runs before this script, in evaluate/submit.sh; its regenerate.json is included in the
# report when it is in <out dir>.
#
# Usage: evaluate/evaluate.sh <submission dir> <out dir> [--sessions "s1 s2"] [--skip-flow]
#      the layout of the submission (evaluate/subm.py --check; a refused submission stops here)
#      lint of the Verilog files outside rtl/gen/ (for the committee; never rejects)     evaluate/lint_constants.py
#   2. one netlist: the generated files, except the image and affine.json, identical across the session directories
#   per session:
#   3. accuracy: RTL simulation of the whole test block with the session's image          tb/run_rtl.sh, tb/score.py
#      and the same block on the synthesis view, the circuit as LibreLane's Yosys reads the Verilog (tb/run_rtl.sh
#      --synth-view, the sessions in parallel in the background): outputs, latencies and output times equal to the
#      RTL's on every bin
#      (evaluate/compare_outputs.py); real time is decided on its out.txt (synth_view/rt.json, flow/tools/rt_stats.py)
#   4. empty-stream check (ticks only), and the zero-image run (every configured word 0; information for the
#      committee, skipped for a design without an image), 5000 bins each, on the synthesis view
#   once:
#   5. place and route at the declared utilisation, 20 % fallback                         flow/harden.sh
#   per session, the three in parallel (one CPU each):
#   6. power on the first 5000 test bins with the session's image, on the routed circuit   flow/measure.sh
#      with its cell delays, and the comparison of its outputs with the RTL outputs
#      report, with the files over 1 MB and the binary files of pipeline/ and rtl/        evaluate/report.py
# Results already in <out dir> are reused, so an interrupted evaluation resumes where it stopped: the accuracy, the
# accepted layout, and a power measurement whose inputs (netlist, SDF, SPEF, stream, image) are unchanged. A
# fingerprint of submission.json, rtl/ and the scripts of tb/, flow/ and evaluate/ prevents reusing the results of
# another version of the submission or of the challenge. The whole evaluation may take 18 days of processor time
# (<out dir>/deadline, kept by evaluate/deadline.sh); a step still running then is stopped, and the entry is then not
# eligible.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: evaluate/evaluate.sh <submission dir> <out dir> [--sessions "s1 s2"] [--skip-flow]
The whole evaluation of a submission, as the organisers run it; the results go into <out dir> (report.md, results.json).
  --sessions "s1 s2"  only these sessions (default: all three)
  --skip-flow         no hardening and no power: the accuracy and the checks only
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
[[ $# -ge 2 ]] || usage 2
E="$(cd "$(dirname "$0")" && pwd)"
source "$E/../env/env.sh" > /dev/null
neat_needs iverilog pdk librelane
# official runs never inherit the caller's experiments or limits
unset LOAD_HEX_OVERRIDE EXTRA_DEFS EXTRA_CONFIG CELL_CAP WATCHDOG_GRT_H WATCHDOG_IDLE_H WATCHDOG_MAX_H SIM_TIMEOUT_S \
      GLS_TIMEOUT_S SYNTH_ONLY
SUB="$(cd "$1" && pwd)"
OUT="$2"
shift 2
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"
SKIP_FLOW=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sessions) SESSIONS="$2"; shift 2 ;;
    --skip-flow) SKIP_FLOW=1; shift ;;
    *) echo "unknown option $1"; usage 2 ;;
  esac
done
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
# RULES.md, section 8: 18 days of processor time for the whole evaluation; a resumed evaluation keeps its start, and a
# pause does not count (evaluate/deadline.sh; evaluate/submit.sh runs it already when it started this script)
if ! [[ -n "${NEAT_DEADLINE_FILE:-}" && "$NEAT_DEADLINE_FILE" -ef "$OUT/deadline" ]]; then
  [[ -s "$OUT/deadline" ]] || echo "$(( $(date +%s) + 18 * 86400 ))" > "$OUT/deadline"
  export NEAT_DEADLINE_FILE="$OUT/deadline"
  "$E/deadline.sh" "$NEAT_DEADLINE_FILE" &
  DEADLINE_PID=$!
  stop_deadline() {  # only that process: its number may belong to another one when it ended early
    [[ "$(tr '\0' ' ' < "/proc/$DEADLINE_PID/cmdline" 2> /dev/null)" == *deadline.sh* ]] &&
      { kill "$DEADLINE_PID" 2> /dev/null || true; }
    true
  }
  trap stop_deadline EXIT
fi
DATA="$NEAT_ROOT/data"
FIRST="${SESSIONS%% *}"
"$NEAT_PYTHON" "$E/subm.py" --check "$SUB" --sessions "$SESSIONS"
CODE=(-name '*.sh' -o -name '*.py' -o -name '*.v' -o -name '*.c' -o -name '*.tcl' -o -name '*.sdc' -o -name '*.yaml'
      -o -name '*.lib' -o -name '*.lef' -o -name '*.cells')  # the scripts and views of the challenge, not its documents
FINGERPRINT=$( { (cd "$SUB" && find submission.json rtl -type f -print0 | sort -z | xargs -0 sha256sum)
                 (cd "$E/.." && find tb flow evaluate -type f \( "${CODE[@]}" \) -print0 | sort -z | xargs -0 sha256sum)
               } | sha256sum | cut -c1-16)
if [[ -f "$OUT/fingerprint" && "$(cat "$OUT/fingerprint")" != "$FINGERPRINT" ]]; then
  echo "$OUT holds the results of another version of the submission: use a new out dir"; exit 2
fi
echo "$FINGERPRINT" > "$OUT/fingerprint"
cp "$SUB/submission.json" "$OUT/submission.json"

echo "== lint of the Verilog files outside rtl/gen/"
"$NEAT_PYTHON" "$E/lint_constants.py" "$SUB/submission.json" | tee "$OUT/lint.txt" | sed 's/^/   /'

echo "== 2. one netlist: the generated files identical across the sessions (images and affine.json excepted)"
generated() { (cd "$1" && find . -type f ! -name neat_weights.hex ! -name affine.json | sort); }
REF="$SUB/rtl/gen/$FIRST"
IDENTICAL=true
for S in $SESSIONS; do
  INCDIR="$SUB/rtl/gen/$S"
  if [[ ! -d "$INCDIR" ]] || [[ "$(generated "$INCDIR")" != "$(generated "$REF")" ]]; then
    echo "   $S: the generated files differ in number or name from $FIRST"; IDENTICAL=false; continue
  fi
  while read -r f; do
    cmp -s "$REF/$f" "$INCDIR/$f" || { echo "   $S: ${f#./} differs from $FIRST"; IDENTICAL=false; }
  done < <(generated "$INCDIR")
done
echo "{\"identical\": $IDENTICAL}" > "$OUT/identity.json"
$IDENTICAL && echo "   identical"

# the whole test blocks on the synthesis view, in the background while the RTL runs below
SV_PIDS=""
for S in $SESSIONS; do
  [[ -s "$OUT/$S/synth_view.json" ]] && continue
  mkdir -p "$OUT/$S"
  "$E/../tb/run_rtl.sh" "$SUB" "$S" "$DATA/streams/$S/test_full.hex" "$OUT/$S/synth_view" 0 --synth-view \
    > "$OUT/$S/synth_view.log" 2>&1 &
  SV_PIDS="$SV_PIDS $!"
done
trap '[[ -n "$SV_PIDS" ]] && kill $SV_PIDS 2> /dev/null; exit 130' INT TERM

for S in $SESSIONS; do
  echo "######## $S"
  INCDIR="$SUB/rtl/gen/$S"
  NPZ="$DATA/prepared/$S.npz"
  echo "== 3. accuracy: RTL simulation of the whole test block"
  if [[ -s "$OUT/$S/accuracy.json" ]]; then
    echo "   reusing $OUT/$S/accuracy.json (hours of simulation; delete it to repeat)"
  else
    { "$E/../tb/run_rtl.sh" "$SUB" "$S" "$DATA/streams/$S/test_full.hex" "$OUT/$S/rtl" || true; } | sed 's/^/   /'
    "$NEAT_PYTHON" "$E/../tb/score.py" "$SUB/submission.json" "$S" "$NPZ" "$OUT/$S/rtl/out.txt" \
      --json "$OUT/$S/accuracy.json" 2>&1 | sed 's/^/   /' || true
  fi

  echo "== 4. empty-stream check (ticks only) and zero-image run (every configured word 0), 5000 bins each," \
       "on the synthesis view"
  "$E/../tb/run_rtl.sh" "$SUB" "$S" "$DATA/streams/$S/test_empty_w5000.hex" "$OUT/$S/empty" 0 --synth-view \
    > /dev/null || true
  "$NEAT_PYTHON" "$E/../tb/score.py" "$SUB/submission.json" "$S" "$NPZ" "$OUT/$S/empty/out.txt" \
    --json "$OUT/$S/empty.json" 2>&1 | sed 's/^/   empty: /' || true
  if [[ -s "$INCDIR/neat_weights.hex" ]]; then
    mkdir -p "$OUT/$S/zero"
    "$NEAT_PYTHON" "$E/zero_image.py" "$INCDIR/neat_weights.hex" "$OUT/$S/zero/zero.hex" > /dev/null
    LOAD_HEX_OVERRIDE="$OUT/$S/zero/zero.hex" "$E/../tb/run_rtl.sh" "$SUB" "$S" "$DATA/streams/$S/test_w5000.hex" \
      "$OUT/$S/zero" 0 --synth-view > /dev/null || true
    "$NEAT_PYTHON" "$E/../tb/score.py" "$SUB/submission.json" "$S" "$NPZ" "$OUT/$S/zero/out.txt" \
      --json "$OUT/$S/zero.json" 2>&1 | sed 's/^/   zero image: /' || true
  else
    echo '{"skipped": "no configuration image"}' > "$OUT/$S/zero.json"
  fi
done

echo "== 3. (continued) the synthesis view, whole test blocks: real time, and against the RTL outputs"
[[ -z "$SV_PIDS" ]] || wait $SV_PIDS || true
trap - INT TERM
for S in $SESSIONS; do
  [[ -s "$OUT/$S/synth_view.json" ]] && { echo "   $S: reusing $OUT/$S/synth_view.json"; continue; }
  tail -n 1 "$OUT/$S/synth_view.log" | sed "s/^/   $S: /"                    # real time, from synth_view/rt.json
  echo "   $S: $("$NEAT_PYTHON" "$E/compare_outputs.py" "$OUT/$S/rtl/out.txt" "$OUT/$S/synth_view/out.txt" \
                  -o "$OUT/$S/synth_view.json" || true)"
done

if [[ $SKIP_FLOW -eq 0 ]]; then
  echo "######## 5. place and route (once; the netlist is the same for every session)"
  if [[ -e "$OUT/harden/runs/accepted" ]]; then
    echo "   reusing the accepted run in $OUT/harden"
  else
    { "$E/../flow/harden.sh" "$SUB" "$FIRST" "$OUT/harden" || echo "place and route failed"; } | sed 's/^/   /'
  fi
  if [[ -e "$OUT/harden/runs/accepted" ]]; then
    echo "######## 6. power on the first 5000 test bins of the routed circuit: the sessions in parallel, one CPU each"
    T="$E/../flow/tools"
    [[ -x "$T/vcd_toggles" ]] || cc -O2 -o "$T/vcd_toggles" "$T/vcd_toggles.c"   # built once, before the parallel runs
    PIDS=""
    trap '[[ -n "$PIDS" ]] && kill $PIDS 2> /dev/null; exit 130' INT TERM
    for S in $SESSIONS; do     # measure.sh reuses a measurement of the same netlist, SDF, SPEF, stream and image
      "$E/../flow/measure.sh" "$SUB" "$S" "$OUT/harden/runs/accepted" "$OUT/$S/measure" > "$OUT/$S/measure.log" 2>&1 &
      PIDS="$PIDS $!"
    done
    [[ -z "$PIDS" ]] || wait $PIDS || true
    trap - INT TERM
    for S in $SESSIONS; do
      echo "######## $S"
      [[ -s "$OUT/$S/measure/measure.json" ]] || { tail -n 5 "$OUT/$S/measure.log"; echo "   measurement failed"; }
      grep -E "P_avg|^RT:|^PASS|^FAIL" "$OUT/$S/measure.log" | sed 's/^/   /' || true
      if cmp -s <(head -n 5000 "$OUT/$S/rtl/out.txt" | cut -d' ' -f1-3) \
                <(cut -d' ' -f1-3 "$OUT/$S/measure/gls/out.txt" 2> /dev/null); then
        echo "   the output of the routed circuit equals the RTL output"
        echo '{"gls_equals_rtl": true}' > "$OUT/$S/consistency.json"
      else
        echo "   the output of the routed circuit differs from the RTL output"
        echo '{"gls_equals_rtl": false}' > "$OUT/$S/consistency.json"
      fi
    done
  fi
fi

echo "== report"
"$NEAT_PYTHON" "$E/report.py" "$OUT" --sessions "$SESSIONS" --submission "$SUB" \
  $([[ $SKIP_FLOW -eq 1 ]] && echo --skip-flow)
