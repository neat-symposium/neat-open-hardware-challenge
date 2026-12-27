#!/usr/bin/env bash
# The organisers' procedure for one submitted repository at one commit: the check of the commit's tracked files (a
# refused submission stops before any of its code runs), the regeneration, the evaluation, the entry, the copy of the
# evaluated files in submissions/<id>/ and the leaderboard. The sandbox is required (NEAT_SANDBOX=required).
# Usage: evaluate/submit.sh [--check-only] <git url> <commit> <id>   (--help explains it)
# <id> must be in leaderboard/received.json (evaluate/received.py add), waiting, or in evaluation when a stopped run is
# repeated; the list gives the arrival time, and the status follows the run. Working files and logs stay in
# work/submit/<id>/. Nothing is committed: the run ends with the submission in review. After the review, set it
# evaluated (evaluate/received.py status <id> evaluated), make the page again (evaluate/leaderboard.py), and commit the
# entry, the list, the page and the folder.
# With --check-only the script stops after the check of the files: the step for a newly arrived e-mail, before the
# submission is added to the list (evaluate/received.py add), so that the team hears when something is missing.
# It prints the command for received.py add, with the team name and the design of submission.json.
# The rules: RULES.md, section 8; each step: evaluate/README.md.
set -euo pipefail
usage() {          # <exit status>
  cat << 'EOF'
usage: evaluate/submit.sh [--check-only] <git url> <commit> <id>
The organisers' procedure for one submitted repository at one commit, from the check to the leaderboard. <id> is the
submission's id in leaderboard/received.json (evaluate/received.py add), waiting or in evaluation.
  --check-only  stop after the check of the files of a newly arrived submission, before it is added to the list:
                nothing of the submission runs
EOF
  exit "$1"
}
case "${1:-}" in -h|--help) usage 0 ;; esac
CHECK_ONLY=false
if [[ "${1:-}" == --check-only ]]; then CHECK_ONLY=true; shift; fi
[[ $# -eq 3 ]] || usage 2
E="$(cd "$(dirname "$0")" && pwd)"
source "$E/../env/env.sh" > /dev/null
$CHECK_ONLY || neat_needs iverilog pdk librelane
URL="$1"
ID="$3"
[[ "$ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && "$ID" != baseline* && "$ID" != alternative_baseline* ]] ||
  { echo "invalid id: $ID"; exit 2; }
if ! $CHECK_ONLY; then
  RECEIVED=$("$NEAT_PYTHON" "$E/received.py" start "$ID")        # waiting (or in evaluation) -> in evaluation
fi
export NEAT_SANDBOX=required
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"
WORK="$NEAT_ROOT/work/submit/$ID"
FILES="$WORK/files"                    # the submitted files
EVALUATED="$WORK/evaluated"            # the evaluated files
COPY="$WORK/regen/submission"          # the regenerated copy (evaluate/regenerate.sh)
DIR="$NEAT_ROOT/submissions/$ID"
inside() {         # <path> <folder>: the path resolves to a place inside the folder
  local path folder
  path=$(realpath -m -- "$1"); folder=$(realpath -- "$2")
  [[ "$path" == "$folder"/* ]] || { echo "$1 resolves to $path, outside $folder: stopped"; exit 1; }
}
mkdir -p "$WORK"
[[ -d "$WORK/repo/.git" ]] || git clone -q "$URL" "$WORK/repo"
git -C "$WORK/repo" fetch -q origin
COMMIT=$(git -C "$WORK/repo" rev-parse --verify "$2^{commit}")
git -C "$WORK/repo" checkout -q "$COMMIT"
echo "==== $ID: $URL @ $COMMIT  ($(date -u +%F' '%R) UTC)"

echo "== the submitted files: the tracked files of the commit, checked"
rm -rf "${FILES:?}" "${EVALUATED:?}"
"$NEAT_PYTHON" - "$WORK/repo" "$FILES" <<'PY'
import os, shutil, subprocess, sys
repo, out = sys.argv[1].encode(), sys.argv[2].encode()
listing = subprocess.run(["git", "-C", repo, "ls-files", "-s", "-z"], capture_output=True, check=True).stdout
for entry in filter(None, listing.split(b"\0")):
    info, path = entry.split(b"\t", 1)
    if info.split()[0] == b"160000":                      # a submodule: not a file of the submission
        continue
    source, target = os.path.join(repo, path), os.path.join(out, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.islink(source):
        os.symlink(os.readlink(source), target)
    else:
        shutil.copy2(source, target)
PY
LISTED=false                           # at the arrival check the submission is not in the list yet
if TEAM_LISTED="$("$NEAT_PYTHON" "$E/received.py" get "$ID" team 2> /dev/null)"; then LISTED=true; fi
if ! "$NEAT_PYTHON" "$E/subm.py" --check "$FILES" --submitted > "$WORK/check.log" 2>&1; then
  sed 's/^/   /' "$WORK/check.log"
  if $LISTED; then
    "$NEAT_PYTHON" "$E/received.py" status "$ID" refused > /dev/null
    "$NEAT_PYTHON" "$E/leaderboard.py" > /dev/null
  fi
  echo "==== $ID: the submission is refused (above); nothing was run, nothing is stored"
  exit 2
fi
# one team name: the list of received submissions carries the name that submission.json gives
NAMED="$("$NEAT_PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["team"])' "$FILES/submission.json")"
if $LISTED; then
  SAME="$("$NEAT_PYTHON" -c 'import sys; name = lambda t: " ".join(t.split()).casefold()
print(name(sys.argv[1]) == name(sys.argv[2]))' "$TEAM_LISTED" "$NAMED")"
  if [[ "$SAME" != True ]]; then
    echo "   the list of received submissions names the team \"$TEAM_LISTED\", submission.json \"$NAMED\":" \
         "correct the name in leaderboard/received.json, then run this again"
    exit 2
  fi
fi
if $CHECK_ONLY; then
  echo "==== $ID: the files pass the check. The team is \"$NAMED\"."
  if ! $LISTED; then
    DESIGN="$("$NEAT_PYTHON" -c 'import json, shlex, sys
print(shlex.quote(json.load(open(sys.argv[1])).get("design", "")))' "$FILES/submission.json")"
    echo "     Add the submission to the list: evaluate/received.py add $ID --team \"$NAMED\" --received <time>" \
         "--design $DESIGN --repository $URL --commit $COMMIT"
  fi
  exit 0
fi
ORGANISERS="$("$NEAT_PYTHON" "$E/received.py" get "$ID" organisers)"        # true: an entry of the organisers

mkdir -p "$WORK/eval"                    # the 18 days of the evaluation start now (RULES.md, section 8)
[[ -s "$WORK/eval/deadline" ]] || echo "$(( $(date +%s) + 18 * 86400 ))" > "$WORK/eval/deadline"
export NEAT_DEADLINE_FILE="$WORK/eval/deadline"
"$E/deadline.sh" "$NEAT_DEADLINE_FILE" &       # a pause does not count
DEADLINE_PID=$!
stop_deadline() {  # only that process: its number may belong to another one when it ended early
  [[ "$(tr '\0' ' ' < "/proc/$DEADLINE_PID/cmdline" 2> /dev/null)" == *deadline.sh* ]] &&
    { kill "$DEADLINE_PID" 2> /dev/null || true; }
  true
}
trap stop_deadline EXIT
echo "== our retraining on the sandbox data (log: $WORK/regenerate.log)"
"$E/regenerate.sh" "$FILES" "$WORK/regen" > "$WORK/regenerate.log" 2>&1 || echo "   regeneration failed"
tail -n 5 "$WORK/regenerate.log" | sed 's/^/   /'
REGEN="$WORK/regen/regenerate.json"
if [[ ! -s "$REGEN" ]]; then                              # stopped before any comparison
  "$NEAT_PYTHON" -c "import json, sys; json.dump(dict.fromkeys(sys.argv[2:], 'failed'), open(sys.argv[1], 'w'))" \
    "$REGEN" $SESSIONS
fi
"$NEAT_PYTHON" "$E/subm.py" --copy "$FILES" "$EVALUATED"         # what the evaluation uses and keeps
REGENERATED=false
if grep -q '"different"' "$REGEN" && ! grep -q '"failed"' "$REGEN"; then
  echo "   the regenerated files differ from the submitted ones: the submitted files are evaluated with the" \
       "regenerated rtl/gen/ and read-out constants"
  REGENERATED=true
  for S in $SESSIONS; do
    inside "$EVALUATED/rtl/gen/$S" "$EVALUATED"; inside "$COPY/rtl/gen/$S" "$COPY"
    rm -rf "${EVALUATED:?}/rtl/gen/$S"; cp -a "$COPY/rtl/gen/$S" "$EVALUATED/rtl/gen/$S"
  done
  "$NEAT_PYTHON" - "$EVALUATED/submission.json" "$COPY/submission.json" $SESSIONS <<'PY'
import json, sys
evaluated, regenerated = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
for session in sys.argv[3:]:                              # checked by evaluate/regenerate.sh (subm.py)
    evaluated["sessions"][session]["affine"] = regenerated["sessions"][session]["affine"]
json.dump(evaluated, open(sys.argv[1], "w"), indent=1, ensure_ascii=False)
PY
fi

echo "== evaluation (log: $WORK/evaluate.log)"
mkdir -p "$WORK/eval"
cp "$REGEN" "$WORK/eval/"
"$E/evaluate.sh" "$EVALUATED" "$WORK/eval" > "$WORK/evaluate.log" 2>&1 || echo "   evaluation stopped with an error"
tail -n 12 "$WORK/evaluate.log" | sed 's/^/   /'
[[ -s "$WORK/eval/results.json" ]] ||
  { echo "==== no results.json: see $WORK/evaluate.log; nothing is stored"; exit 1; }

echo "== entry leaderboard/entries/$ID.json"
"$NEAT_PYTHON" "$E/entry.py" "$WORK/eval/results.json" "$EVALUATED/submission.json" \
    "$NEAT_ROOT/leaderboard/entries/$ID.json" --id "$ID" --repository "$URL" --commit "$COMMIT" \
    --received "$RECEIVED" $($REGENERATED && echo --regenerated) $($ORGANISERS && echo --organisers) |
  sed 's/^/   /'

echo "== submissions/$ID: the evaluated files and the evaluation"
inside "$DIR" "$NEAT_ROOT/submissions"
rm -rf "${DIR:?}"
cp -a "$EVALUATED" "$DIR"                       # holds no evaluation/ or EVALUATION.md: neither is a kept name
mkdir -p "$DIR/evaluation"
cp "$WORK/eval/results.json" "$WORK/eval/report.md" "$REGEN" "$DIR/evaluation/"
"$NEAT_PYTHON" "$E/evaluation_note.py" "$NEAT_ROOT/leaderboard/entries/$ID.json" "$DIR/EVALUATION.md"
"$NEAT_PYTHON" "$E/received.py" status "$ID" "in review" > /dev/null
"$NEAT_PYTHON" "$E/leaderboard.py"
echo "==== done: $ID is in review. Review leaderboard/entries/$ID.json and submissions/$ID/, add the description of" \
     "the design to submissions/$ID/EVALUATION.md, set the status (evaluate/received.py status $ID evaluated), make" \
     "the page again (evaluate/leaderboard.py), then commit"
