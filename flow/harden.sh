#!/usr/bin/env bash
# Harden a submission with LibreLane under the challenge's fixed flow, from synthesis to sign-off timing, at the
# utilisation declared in submission.json, with 20 % as the fallback. A run that fails only on hold, that loses a clock
# gate in clock-tree synthesis or that crashes is hardened again, and a watchdog stops a run that cannot route.
# Usage: flow/harden.sh <submission dir> <session> <work dir> [utilisations]   (flow/harden.sh --help explains it)
# Writes the runs of the attempts to <work dir>/runs/, the link <work dir>/runs/accepted to the accepted run, and
# <work dir>/harden.json: the attempts, the slacks at every corner and the tool versions.
# The rules: RULES.md, section 7. The attempts, what a run must meet to be accepted and the limits of the watchdog:
# flow/README.md, section Place and route.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: flow/harden.sh <submission dir> <session> <work dir> [utilisations]
Hardens a submission with the fixed flow at its declared utilisation, 20 % as the fallback; the accepted run is
<work dir>/runs/accepted, the summary <work dir>/harden.json.
  <session>     synthesis reads the include files in rtl/gen/<session>/; they are the same in every session (one
                netlist), so every session gives the same netlist (evaluate/evaluate.sh names the first)
  utilisations  e.g. "30 25": these instead of the declared one and the fallback (experiments only)
  SYNTH_ONLY=1 flow/harden.sh ...         synthesis only, for an estimate of the size within minutes
  EXTRA_CONFIG=<yaml> flow/harden.sh ...  a configuration fragment merged in (experiments only, never official)
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
[[ $# -ge 3 ]] || usage 2
F="$(cd "$(dirname "$0")" && pwd)"
source "$F/../env/env.sh" > /dev/null
neat_needs pdk librelane
SUB="$(cd "$1" && pwd)"
SESSION="$2"
WORK="$3"
UTILS="${4:-}"
GRT_H="${WATCHDOG_GRT_H:-8}" IDLE_H="${WATCHDOG_IDLE_H:-12}" MAX_H="${WATCHDOG_MAX_H:-36}"
for H in "$GRT_H" "$IDLE_H" "$MAX_H"; do
  [[ "$H" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "the watchdog limits are numbers of hours: $H"; exit 2; }
done
seconds() { awk -v h="$1" 'BEGIN { printf "%d", h * 3600 }'; }      # <hours>: whole seconds
GRT_LIMIT_S=$(seconds "$GRT_H") IDLE_LIMIT_S=$(seconds "$IDLE_H") MAX_LIMIT_S=$(seconds "$MAX_H")
deadline() {       # the end of the 18 days of the evaluation, as evaluate/deadline.sh keeps it; 0 when there is none
  if [[ -s "${NEAT_DEADLINE_FILE:-}" ]]; then cat "$NEAT_DEADLINE_FILE"; else echo 0; fi
}
mkdir -p "$WORK/logs"
WORK="$(cd "$WORK" && pwd)"
SUBM="$("$NEAT_PYTHON" "$F/../evaluate/subm.py" "$SUB/submission.json" "$SESSION")"
eval "$SUBM"                                                         # RTL_FILES INCDIR CLK_NS UTIL MACRO_* (validated)
if [[ -z "$UTILS" ]]; then
  UTILS="$UTIL"; [[ "$UTIL" != "20" ]] && UTILS="$UTIL 20"     # the declared utilisation, then the 20 % fallback
fi
for U in $UTILS; do [[ "$U" =~ ^[0-9]+$ ]] || { echo "utilisations must be whole numbers: $UTILS"; exit 2; }; done

# ---- the configuration of an attempt: flow/config.template.yaml filled in by flow/tools/make_config.py
DEV=(nix --extra-experimental-features "nix-command flakes" develop --accept-flake-config "$LIBRELANE_ROOT" -c)
DRT_THREADS=$(( NEAT_THREADS - 2 )); [[ $DRT_THREADS -lt 1 ]] && DRT_THREADS=1
HOLD_MARGINS="0.3 0.4 0.5"        # ns, GRT_RESIZER_HOLD_SLACK_MARGIN: the template's value first
make_config() {    # <out.json> <utilisation> <density> <hold margin> [make_config.py options]
  local out="$1" util="$2" dens="$3" margin="$4"; shift 4
  "${DEV[@]}" python3 "$F/tools/make_config.py" "$out" --submission "$SUB/submission.json" --session "$SESSION" \
    --util "$util" --density "$dens" --hold-margin "$margin" --drt-threads "$DRT_THREADS" \
    ${EXTRA_CONFIG:+--extra "$EXTRA_CONFIG"} "$@" 2> "$out.log" > /dev/null || { cat "$out.log"; exit 2; }
}
if [[ -n "$MACRO_INSTANCES" && ! -f "$F/macros/$MACRO_CELL/$MACRO_CELL.gds" ]]; then
  "$F/macros/fetch.sh"                              # LibreLane checks every file of the configuration at load time
fi

# ---- one LibreLane run, and how to stop it
ACTIVE=""                                                 # process group of the running LibreLane, if any
run_librelane() {   # <config> <run tag> <last step> <log> [pre-CTS script]: in the background, as the leader of its
  # own process group. A fixed hash seed: LibreLane hands OpenROAD sets (the excluded cells) in Python's hash order, and
  # OpenROAD breaks some ties by that order; with the seed fixed, a run repeated in the same directory gives the same
  # layout. With a pre-CTS script the run stops after detailed placement, the script rewrites the placed database, and
  # the run continues from clock-tree synthesis.
  if [[ -z "${5:-}" ]]; then
    ( cd "$WORK" && export PYTHONHASHSEED=0 && exec setsid "${NEAT_LOWPRI[@]}" \
        nix --extra-experimental-features "nix-command flakes" develop --accept-flake-config "$LIBRELANE_ROOT" -c \
        python3 -m librelane -j "$NEAT_THREADS" --pdk-root "$PDK_ROOT" --pdk "$PDK" --manual-pdk \
          --run-tag "$2" --overwrite --to "$3" "$1" \
      ) > "$4" 2>&1 &
  else
    ( cd "$WORK" && export PYTHONHASHSEED=0 && exec setsid "${NEAT_LOWPRI[@]}" bash -c '
        set -euo pipefail
        dev=(nix --extra-experimental-features "nix-command flakes" develop --accept-flake-config "$LIBRELANE_ROOT" -c)
        ll=(python3 -m librelane -j "$NEAT_THREADS" --pdk-root "$PDK_ROOT" --pdk "$PDK" --manual-pdk --run-tag "$2")
        "${dev[@]}" "${ll[@]}" --overwrite --to OpenROAD.DetailedPlacement "$1"
        odb=$(ls -t "runs/$2"/*-openroad-detailedplacement/*.odb | head -n 1)
        echo "pre-CTS script $4 on $odb"
        ODB="$odb" "${dev[@]}" openroad -exit -no_splash "$4"
        exec "${dev[@]}" "${ll[@]}" --from OpenROAD.CTS --to "$3" "$1"' bash "$1" "$2" "$3" "$5" \
      ) > "$4" 2>&1 &
  fi
  ACTIVE=$!                                               # setsid did not fork: this pid leads the group of every tool
}
stop_group() {     # <pgid>: TERM to the whole group, KILL after a minute
  kill -TERM -- "-$1" 2> /dev/null || return 0
  for _ in {1..12}; do kill -0 -- "-$1" 2> /dev/null || return 0; sleep 5; done
  kill -KILL -- "-$1" 2> /dev/null || true
}
trap '[[ -n "$ACTIVE" ]] && stop_group "$ACTIVE"' INT TERM EXIT
wait_librelane() {  # wait for the active run without a watchdog; returns its exit status
  local status=0; wait "$ACTIVE" || status=$?; ACTIVE=""; return $status
}

synthesise() {     # <config>: synthesis only; the metrics of state_out.json
  make_config "$1" 50 60 "${HOLD_MARGINS%% *}" --synthesis-only
  run_librelane "$1" synth Yosys.Synthesis "$WORK/logs/librelane_synth.log"
  wait_librelane || { tail -n 5 "$WORK/logs/librelane_synth.log"; exit 1; }
}

if [[ "${SYNTH_ONLY:-0}" == "1" ]]; then
  echo "==== $SESSION: synthesis only, clock $CLK_NS ns  ($(date +%H:%M))"
  synthesise "$WORK/config_synth.json"
  "$NEAT_PYTHON" - "$WORK/runs/synth" "$WORK/synth.json" "$SESSION" "$CLK_NS" <<'PY'
import glob, json, sys
run, out, session, clk = sys.argv[1:]
state = json.load(open(glob.glob(f"{run}/*-yosys-synthesis/state_out.json")[0]))["metrics"]
summary = {"session": session, "clock_period_ns": float(clk),
           "cells_after_synthesis": state.get("design__instance__count"),
           "cell_area_after_synthesis_um2": state.get("design__instance__area"),
           "note": "before placement and routing: the routed netlist has more cells (buffers, hold fixes)"}
json.dump(summary, open(out, "w"), indent=1)
print(f"   cells after synthesis {summary['cells_after_synthesis']}, "
      f"cell area {summary['cell_area_after_synthesis_um2']:.0f} µm²")
PY
  exit 0
fi

STD_AREA=""
if [[ -n "$MACRO_INSTANCES" ]]; then
  echo "==== $SESSION: macros $MACRO_INSTANCES; synthesis first, for the standard-cell area  ($(date +%H:%M))"
  synthesise "$WORK/config_synth.json"
  STD_AREA=$("$NEAT_PYTHON" - "$WORK/runs/synth" <<'PY'
import glob, json, sys
state = json.load(open(glob.glob(sys.argv[1] + "/*-yosys-synthesis/state_out.json")[0]))
print(state["metrics"]["design__instance__area"])
PY
)
  echo "   standard-cell area after synthesis: $STD_AREA µm²"
fi

watchdog() {       # <run dir>: stop the active run when clock-tree synthesis left a clock gate without its clock
  # (LibreLane would notice only after detailed routing), when its global routing with the repair after it takes too
  # long or when its detailed routing cannot converge; prints the reason (runs in a command substitution: it may signal
  # the run's process group, but the caller waits for the run)
  local run="$1" seen=0 last_change start prev gap gates_checked=0 grt_start=""
  last_change=$(date +%s); start=$last_change; prev=$last_change
  while kill -0 "$ACTIVE" 2> /dev/null; do
    sleep 60
    local now log cts reason=""
    now=$(date +%s)
    cts=$(ls -d "$run"/*-openroad-cts 2> /dev/null | head -n 1 || true)
    if [[ $gates_checked -eq 0 && -n "$cts" && -f "$cts/state_out.json" ]]; then     # clock-tree synthesis has ended
      gates_checked=1
      "$NEAT_PYTHON" "$F/tools/check_clock_gates.py" "$cts/$TOP.nl.v" > /dev/null ||
        reason="a clock gate lost its clock in clock-tree synthesis (OpenROAD issue #9816)"
    fi
    # time during which the hardening was suspended, the watchdog with it (a job stopped by a scheduler), is neither
    # idle nor run time
    gap=$(( now - prev - 60 )); prev=$now
    if (( gap > 180 )); then
      last_change=$(( last_change + gap )); start=$(( start + gap ))
      [[ -z "$grt_start" ]] || grt_start=$(( grt_start + gap ))
    fi
    # global routing and the repair after it: from the start of global routing to that of detailed routing
    if [[ -z "$grt_start" ]] && ls -d "$run"/*-openroad-globalrouting > /dev/null 2>&1; then grt_start=$now; fi
    if [[ -n "$grt_start" ]] && ! ls -d "$run"/*-openroad-detailedrouting > /dev/null 2>&1 &&
       (( now - grt_start > GRT_LIMIT_S )); then
      reason="global routing and the repair after it took longer than $GRT_H h"
    fi
    log=$(ls -t "$run"/*openroad-detailedrouting*/*.log 2> /dev/null | head -n 1 || true)
    if [[ -n "$log" ]]; then
      local v=() n
      mapfile -t v < <(grep "Number of violations" "$log" | awk '{print $NF}' | tr -d '.,')
      n=${#v[@]}
      [[ $n -ne $seen ]] && { seen=$n; last_change=$now; }
      (( n >= 3 && v[n-1] > 500000 )) && reason="${v[n-1]} routing violations after $n iterations"
      (( n >= 6 && v[n-1] > 20000 )) && reason="${v[n-1]} routing violations after $n iterations"
      (( n >= 10 && v[n-1] > 3000 )) && reason="${v[n-1]} routing violations after $n iterations"
      (( now - last_change > IDLE_LIMIT_S )) && reason="no completed routing iteration for $IDLE_H h"
    else
      last_change=$now
    fi
    (( now - start > MAX_LIMIT_S )) && reason="longer than $MAX_H h"
    local end; end=$(deadline)
    (( end == 0 || now < end )) || reason="the time limit of the evaluation was reached"
    if [[ -n "$reason" ]]; then stop_group "$ACTIVE"; echo "$reason"; return; fi
  done
}

signoff() {        # <run dir>: timing at the typical corner with the parasitics of every net -> <run dir>/signoff/
  local run="$1" out="$1/signoff" macro_libs=""
  mkdir -p "$out"
  "$NEAT_PYTHON" "$F/tools/legal_names.py" "$run/final/nl/$TOP.nl.v" \
    "$(ls "$run"/final/sdf/nom_tt_025C_1v80/*.sdf | head -n 1)" "$run/final/spef/nom/$TOP.nom.spef" "$out" \
    > "$out/legal_names.log" || return 1
  [[ -z "$MACRO_INSTANCES" ]] || macro_libs="$F/macros/$MACRO_CELL/${MACRO_CELL}_tt_025C_1v80.lib"
  (
    eval "$("$NEAT_PYTHON" - "$run/resolved.json" <<'PY'
import json, shlex, sys
config = json.load(open(sys.argv[1]))      # the variables flow/neat_decoder.sdc reads, as the run resolved them
for key in ("CLOCK_PERIOD", "CLOCK_PORT", "IO_DELAY_CONSTRAINT", "MAX_FANOUT_CONSTRAINT", "MAX_TRANSITION_CONSTRAINT",
            "MAX_CAPACITANCE_CONSTRAINT", "SYNTH_DRIVING_CELL", "SYNTH_CLK_DRIVING_CELL", "OUTPUT_CAP_LOAD",
            "CLOCK_UNCERTAINTY_CONSTRAINT", "CLOCK_TRANSITION_CONSTRAINT", "TIME_DERATING_CONSTRAINT"):
    value = config.get(key)
    if value is not None:
        value = " ".join(map(str, value)) if isinstance(value, list) else str(value)
        print(f"export {key}={shlex.quote(value)}")
PY
)"
    export LIB_SC="$PDK_ROOT/$PDK/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib" \
           LIB_MACROS="$macro_libs" NETLIST="$out/design.nl.v" SPEF="$out/design.spef" TOP="$TOP" \
           SDC="$F/neat_decoder.sdc" OUT="$out"
    "${NEAT_LOWPRI[@]}" \
      nix --extra-experimental-features "nix-command flakes" develop --accept-flake-config "$LIBRELANE_ROOT" -c \
      sta -no_splash -exit "$F/tools/signoff_sta.tcl"
  ) > "$out/sta.log" 2>&1 || return 1
  "$NEAT_PYTHON" - "$out/sta.log" "$out/signoff.json" <<'PY'
import json, re, sys
log, out = open(sys.argv[1], errors="replace").read(), sys.argv[2]
values = {key: float(value) * 1e9 for key, value in re.findall(r"^SIGNOFF (\w+) (\S+)$", log, flags=re.M)}
summary = {f"{key}_ns": values.get(key) for key in ("setup_ws", "hold_ws", "setup_tns", "hold_tns")}
summary["spef_unmatched"] = len(re.findall(r"spef.* not found", log))
summary["corner"] = "nom_tt_025C_1v80"
json.dump(summary, open(out, "w"), indent=1)
sys.exit(0 if None not in summary.values() else 1)
PY
}

# ---- the attempts: the declared utilisation, then the fallback; at each, the hold margins in turn when only hold fails
rm -f "$WORK/runs/accepted" "$WORK/harden.json"
ATTEMPTS="$WORK/attempts.jsonl"; : > "$ATTEMPTS"
grep -q "^GRT_RESIZER_HOLD_SLACK_MARGIN: ${HOLD_MARGINS%% *} " "$F/config.template.yaml" ||
  { echo "the configuration template does not set GRT_RESIZER_HOLD_SLACK_MARGIN: ${HOLD_MARGINS%% *}"; exit 2; }
record() {   # <run> <utilisation> <hold margin> <clock gates fixed before CTS: 0|1> <status> <minutes> <reason>
  "$NEAT_PYTHON" - "$@" >> "$ATTEMPTS" <<'PY'
import json, sys
run, util, margin, firm, status, minutes, reason = sys.argv[1:]
print(json.dumps({"run": run, "utilisation_pct": int(util), "hold_margin_ns": float(margin),
                  "clock_gates_fixed_before_cts": firm == "1", "status": status, "minutes": int(minutes),
                  "reason": reason}))
PY
}
crash_reason() {   # <run dir> <LibreLane log> <exit status>: one line on how a run without metrics ended
  "$NEAT_PYTHON" - "$@" <<'PY'
import glob, os, re, sys
run, log, status = sys.argv[1], sys.argv[2], int(sys.argv[3])
text = " ".join(open(log, errors="replace").read().split()) if os.path.isfile(log) else ""   # LibreLane wraps lines
errors = r"the following errors: (.*?)(?= \[\d\d:\d\d:\d\d\]|$)"
failed = re.findall(rf"(\w+\.\w+) failed with (?:an unexpected error|{errors})", text)
reason = f"{failed[-1][0]} failed" if failed else f"LibreLane ended with exit status {status}"
if failed and failed[-1][1]:
    reason += ": " + failed[-1][1]
for path in sorted(glob.glob(f"{glob.escape(run)}/*/*.log")):     # a tool killed by a signal writes its stack there
    step_log = open(path, errors="replace").read()
    crash = re.search(r"Signal (\d+) received", step_log)
    if crash:
        frame = re.search(r"^\s*\d+# ([A-Za-z_][\w:~<>]*::[\w~]+)\(", step_log[crash.end():], re.M)
        reason += f": signal {crash.group(1)}" + (f" in {frame.group(1)}" if frame else "")
        break
else:
    if status > 128:
        reason += f" (signal {status - 128})"
print(reason[:300])
PY
}
lost_clock_gates() {   # <run dir>: true when a clock gate of the newest netlist after clock-tree synthesis has no clock
  local netlist
  netlist=$(ls -t "$1/final/nl/$TOP.nl.v" "$1"/*-openroad-cts/"$TOP".nl.v 2> /dev/null | head -n 1 || true)
  [[ -n "$netlist" ]] && ! "$NEAT_PYTHON" "$F/tools/check_clock_gates.py" "$netlist" > /dev/null
}
# one hardening attempt: <utilisation> <hold margin> <clock gates fixed before CTS: 0|1> <repeat of a crash: 0|1>.
# Returns 0 when the layout is accepted, 1 when only hold failed, 3 when a clock gate lost its clock (the attempt is
# then repeated with the gates fixed), 4 when the run crashed (the attempt is then repeated once) and 2 otherwise.
attempt() {
  local U="$1" HM="$2" FIRM="$3" RETRY="$4" DENS TAG CFG T0 MIN STOPPED EXIT METRICS REASON REASONS
  DENS=$(( U + 10 )); [[ $DENS -gt 95 ]] && DENS=95
  TAG="u$U"; [[ "$HM" == "${HOLD_MARGINS%% *}" ]] || TAG="u${U}_hold$HM"
  [[ "$FIRM" == 0 ]] || TAG="${TAG}_firm"
  [[ "$RETRY" == 0 ]] || TAG="${TAG}_retry"
  CFG="$WORK/config_$TAG.json"
  make_config "$CFG" "$U" "$DENS" "$HM" ${STD_AREA:+--std-area "$STD_AREA"}
  echo "==== $SESSION: clock $CLK_NS ns, utilisation $U % (density $DENS %), hold margin $HM ns, run $TAG" \
       " ($(date +%H:%M))"
  T0=$(date +%s)
  if [[ "$FIRM" == 0 ]]; then
    run_librelane "$CFG" "$TAG" OpenROAD.STAPostPNR "$WORK/logs/librelane_$TAG.log"
  else
    run_librelane "$CFG" "$TAG" OpenROAD.STAPostPNR "$WORK/logs/librelane_$TAG.log" "$F/tools/firm_clock_gates.tcl"
  fi
  STOPPED=$(watchdog "$WORK/runs/$TAG")
  EXIT=0; wait "$ACTIVE" 2> /dev/null || EXIT=$?; ACTIVE=""
  MIN=$(( ($(date +%s) - T0) / 60 ))
  if [[ "$FIRM" == 0 ]] && lost_clock_gates "$WORK/runs/$TAG"; then
    echo "   clock-tree synthesis left a clock gate without its clock (OpenROAD issue #9816) after $MIN min: the" \
         "attempt again with the clock gates fixed before it"
    record "$TAG" "$U" "$HM" "$FIRM" failed "$MIN" \
      "a clock gate lost its clock in clock-tree synthesis (OpenROAD #9816)"
    return 3
  fi
  if [[ -n "$STOPPED" ]]; then
    echo "   stopped by the watchdog after $MIN min: $STOPPED"
    record "$TAG" "$U" "$HM" "$FIRM" stopped "$MIN" "$STOPPED"
    return 2
  fi
  METRICS="$WORK/runs/$TAG/final/metrics.json"
  if [[ ! -f "$METRICS" ]]; then
    REASON=$(crash_reason "$WORK/runs/$TAG" "$WORK/logs/librelane_$TAG.log" "$EXIT")
    echo "   run $TAG crashed after $MIN min, without metrics: $REASON (see logs/librelane_$TAG.log)"
    record "$TAG" "$U" "$HM" "$FIRM" crashed "$MIN" "$REASON"
    return 4
  fi
  if ! signoff "$WORK/runs/$TAG"; then
    echo "   the sign-off timing of run $TAG crashed (see runs/$TAG/signoff/sta.log)"
    record "$TAG" "$U" "$HM" "$FIRM" crashed "$MIN" "the sign-off timing failed (see runs/$TAG/signoff/sta.log)"
    return 4
  fi
  if "$NEAT_PYTHON" "$F/tools/check_metrics.py" "$METRICS" --cell-cap "${CELL_CAP:-300000}" \
       --signoff "$WORK/runs/$TAG/signoff/signoff.json" --config "$CFG" \
       --synth-stat "$(ls "$WORK/runs/$TAG"/*-yosys-synthesis/reports/stat.json | head -n 1)" \
       -o "$WORK/runs/$TAG/check.json" | sed 's/^/   /'; then
    ln -sfn "$TAG" "$WORK/runs/accepted"
    record "$TAG" "$U" "$HM" "$FIRM" accepted "$MIN" ""
    echo "   accepted after $MIN min: $WORK/runs/accepted -> $TAG"
    return 0
  fi
  REASONS=$("$NEAT_PYTHON" -c "import json, sys; print('; '.join(json.load(open(sys.argv[1]))['reasons']))" \
    "$WORK/runs/$TAG/check.json")
  record "$TAG" "$U" "$HM" "$FIRM" rejected "$MIN" "$REASONS"
  echo "   rejected after $MIN min"
  if "$NEAT_PYTHON" -c "import json, sys; sys.exit(not json.load(open(sys.argv[1])).get('hold_only_failure'))" \
       "$WORK/runs/$TAG/check.json"; then
    echo "   only hold failed: the same utilisation again with a larger hold margin"; return 1
  fi
  return 2
}
FIRM=0             # 1 once a clock gate lost its clock: this and every later attempt fixes the gates before CTS
for U in $UTILS; do
  for HM in $HOLD_MARGINS; do
    RETRY=0
    while true; do
      END=$(deadline)
      if (( END > 0 && $(date +%s) >= END )); then
        echo "   the time limit of the evaluation was reached: no further attempt"; STATUS=2; break 3
      fi
      STATUS=0; attempt "$U" "$HM" "$FIRM" "$RETRY" || STATUS=$?
      if [[ $STATUS -eq 3 ]]; then FIRM=1; RETRY=0; continue; fi    # again, with the clock gates fixed before CTS
      if [[ $STATUS -eq 4 && $RETRY -eq 0 ]]; then                   # a crash: the same attempt once more
        echo "   the same attempt once more"; RETRY=1; continue
      fi
      break
    done
    [[ $STATUS -eq 0 ]] && break 2
    [[ $STATUS -eq 1 ]] && continue
    break
  done
done

# ---- the summary
"$NEAT_PYTHON" - "$WORK" "$SESSION" "$CLK_NS" "$LIBRELANE_ROOT" "$PDK_ROOT" "$PDK" <<'PY'
import json, os, subprocess, sys
work, session, clk, librelane_root, pdk_root, pdk = sys.argv[1:]
attempts = [json.loads(line) for line in open(f"{work}/attempts.jsonl")]
accepted = [a for a in attempts if a["status"] == "accepted"]
summary = {"session": session, "clock_period_ns": float(clk), "status": "accepted" if accepted else "failed",
           "attempts": attempts}
if accepted:
    summary.update(json.load(open(f"{work}/runs/accepted/check.json")))
    summary["utilisation_pct"] = accepted[0]["utilisation_pct"]
    summary["hold_margin_ns"] = accepted[0]["hold_margin_ns"]
    summary["clock_gates_fixed_before_cts"] = accepted[0]["clock_gates_fixed_before_cts"]
else:
    summary["reasons"] = ["neither the declared utilisation nor the 20 % fallback closed"]
def describe(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip() or None
    except Exception:
        return None
summary["tools"] = {"librelane": describe(["git", "-C", librelane_root, "describe", "--tags", "--always"]),
                    "pdk": f"{pdk_root}/{pdk}", "pdk_version": describe(["cat", f"{pdk_root}/{pdk}/SOURCES"])}
json.dump(summary, open(f"{work}/harden.json", "w"), indent=1)
PY
trap - INT TERM EXIT
[[ -e "$WORK/runs/accepted" ]] || { echo "$SESSION: no utilisation closed ($UTILS)"; exit 1; }
