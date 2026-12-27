#!/usr/bin/env bash
# Step 1 of the evaluation, the regeneration check: rerun the pipeline of a submission on the sandbox data, in which
# the test block is blanked, on a copy of the submission without rtl/gen/ and the read-out constants, in the sandbox of
# evaluate/sandbox.py and within 48 hours; then check what it generated like submitted files and compare it with the
# submitted rtl/gen/<session>/ and read-out constants.
# Usage: evaluate/regenerate.sh <submission dir> <work dir> [--sessions "s1 s2 s3"]   (--help explains it)
# Writes <work dir>/regenerate.json ("identical", "different" or "failed" per session; the exit status is 1 when one
# failed), the regenerated copy <work dir>/submission/ and the logs.
# The rules: RULES.md, section 8; what the copy holds and what the sandbox allows: evaluate/README.md.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: evaluate/regenerate.sh <submission dir> <work dir> [--sessions "s1 s2 s3"]
Reruns the pipeline of a submission on the sandbox data, in the sandbox, and compares what it generates with the
submitted files: <work dir>/regenerate.json.
  --sessions "s1 s2 s3"  generate and compare only these sessions (default: all three)
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
[[ $# -ge 2 ]] || usage 2
E="$(cd "$(dirname "$0")" && pwd)"
source "$E/../env/env.sh" > /dev/null
SUB="$(cd "$1" && pwd)"
WORK="$2"
shift 2
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sessions) SESSIONS="$2"; shift 2 ;;
    *) echo "unknown option $1"; usage 2 ;;
  esac
done
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd)"
COPY="$WORK/submission"
SANDBOX="$NEAT_ROOT/data/sandbox"
DEADLINE=$(( $(date +%s) + 48 * 3600 ))                  # one limit for the whole regeneration
if [[ -s "${NEAT_DEADLINE_FILE:-}" ]] && (( $(< "$NEAT_DEADLINE_FILE") < DEADLINE )); then   # within the 18 days
  DEADLINE=$(< "$NEAT_DEADLINE_FILE")
fi
[[ -d "$SANDBOX" ]] || { echo "no sandbox data in $SANDBOX (run data/make_all.sh)"; exit 2; }
"$NEAT_PYTHON" "$E/subm.py" --check "$SUB" --sessions "$SESSIONS" > /dev/null
CMDS="$("$NEAT_PYTHON" "$E/subm.py" --pipeline "$SUB/submission.json")"
eval "$CMDS"                                                # TRAIN_CMD GEN_CMD

# the copy: what the evaluation keeps of the submission (evaluate/subm.py), without rtl/gen/ and the read-out constants
rm -rf "${COPY:?}" "${WORK:?}/home" "${WORK:?}/tmp" "${WORK:?}"/regenerate.json "${WORK:?}"/diff_*.txt "${WORK:?}"/*.log
mkdir -p "$WORK/home" "$WORK/tmp"
"$NEAT_PYTHON" "$E/subm.py" --copy "$SUB" "$COPY" --without-generated   # rtl/ checked by subm.py: no symbolic links
"$NEAT_PYTHON" - "$SUB/submission.json" "$COPY/submission.json" <<'PY'
import json, sys
submission = json.load(open(sys.argv[1]))
for session in submission.get("sessions", {}).values():   # the read-out constants: the pipeline writes them
    if isinstance(session, dict):
        session.pop("affine", None)
json.dump(submission, open(sys.argv[2], "w"), indent=1, ensure_ascii=False)
PY
VENV="$(cd "$("$NEAT_PYTHON" -c 'import sys; print(sys.prefix)')" && pwd -P)"   # the Python environment, or /usr
# the Python that the environment was made from: its interpreter and standard library, for example under ~/.pyenv
BASE="$(cd "$("$NEAT_PYTHON" -c 'import sys; print(sys.base_prefix)')" && pwd -P)"
for D in "$VENV" "$BASE"; do
  [[ "$D" != / && "$(cd "$NEAT_ROOT" && pwd -P)/" != "$D"/* ]] ||
    { echo "the Python environment $D contains the repository: use a separate environment (env/SETUP.md)"; exit 2; }
done
run() {   # <command>: in the copy and the sandbox, within what is left of the 48 hours
  local left=$(( DEADLINE - $(date +%s) ))
  (( left > 0 )) || { echo "the 48 hours of the regeneration are over"; return 124; }
  ( cd "$COPY" && "$NEAT_PYTHON" "$E/sandbox.py" --gpu --ro "$SANDBOX" --ro "$VENV" --ro "$BASE" --rw "$COPY" \
      --home "$WORK/home" --tmp "$WORK/tmp" -- timeout -k 60 "$left" "${NEAT_LOWPRI[@]}" bash -c "$1" )
}

declare -A RESULT
echo "==== train ($(date +%H:%M))"
T0=$(date +%s)
if run "${TRAIN_CMD//\{data_dir\}/$SANDBOX}" > "$WORK/train.log" 2>&1; then
  echo "   trained in $(( ($(date +%s) - T0) / 60 )) min"
  for S in $SESSIONS; do
    echo "==== generate $S ($(date +%H:%M))"
    CMD="${GEN_CMD//\{session\}/$S}"
    run "${CMD//\{data_dir\}/$SANDBOX}" > "$WORK/generate_$S.log" 2>&1 ||
      { echo "   generation failed (see generate_$S.log)"; RESULT[$S]=failed; }
  done
else
  echo "   training failed (see train.log)"
  for S in $SESSIONS; do RESULT[$S]=failed; done
fi

# the comparison, once every command has ended: nothing changes the copy any more
same_constants() {  # <session>: the read-out constants of the submission and of the copy are equal
  "$NEAT_PYTHON" - "$SUB/submission.json" "$COPY/submission.json" "$1" <<'PY'
import json, sys
submitted, regenerated = (json.load(open(p))["sessions"][sys.argv[3]]["affine"] for p in sys.argv[1:3])
if submitted != regenerated:
    sys.exit(f"read-out constants differ: submitted {submitted}, regenerated {regenerated}")
PY
}
echo "==== comparison with the submitted files"
for S in $SESSIONS; do
  [[ -z "${RESULT[$S]:-}" ]] || continue
  if ! "$NEAT_PYTHON" "$E/subm.py" --check-generated "$COPY" --sessions "$S" > "$WORK/diff_$S.txt" 2>&1; then
    echo "   $S: the regenerated files are refused (see diff_$S.txt)"; RESULT[$S]=failed
  elif diff -r "$SUB/rtl/gen/$S" "$COPY/rtl/gen/$S" >> "$WORK/diff_$S.txt" 2>&1 &&
       same_constants "$S" >> "$WORK/diff_$S.txt" 2>&1; then
    echo "   $S: identical"; RESULT[$S]=identical
  else
    echo "   $S: DIFFERENT (see diff_$S.txt): the regenerated files are the official ones"; RESULT[$S]=different
  fi
done
"$NEAT_PYTHON" - "$WORK/regenerate.json" $(for S in $SESSIONS; do echo "$S=${RESULT[$S]}"; done) <<'PY'
import json, sys
json.dump(dict(item.split("=", 1) for item in sys.argv[2:]), open(sys.argv[1], "w"), indent=1)
PY
cat "$WORK/regenerate.json"; echo
for S in $SESSIONS; do [[ "${RESULT[$S]}" != failed ]] || exit 1; done
