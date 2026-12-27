#!/usr/bin/env bash
# Keeps the end of the 18 days of an evaluation (RULES.md, section 8) in <deadline file>, in seconds since 1970. The
# 18 days count processor time, so a pause of the machine does not count: this loop ticks every 10 s, stands still
# with the evaluation when it is paused, and then moves the end later by the length of the pause. <deadline file>.tick
# holds the last tick, so the time between an interrupted evaluation and its resumption does not count either. Only one
# copy runs per file (evaluate/submit.sh starts it, and evaluate/evaluate.sh when it runs alone).
# The organisers may let an evaluation run longer: they write a later end into <deadline file>, and they raise the
# processor-time limit of a simulation that is running (prlimit --pid <pid of vvp> --cpu=<s>:unlimited).
# Usage: evaluate/deadline.sh <deadline file>   (runs until it is stopped)
set -euo pipefail
F="$1"
exec 9> "$F.lock"
flock -n 9 || exit 0                                       # another copy keeps this file
while true; do
  NOW=$(date +%s)
  if [[ -s "$F.tick" ]]; then
    PAUSE=$(( NOW - $(< "$F.tick") - 10 ))
    if (( PAUSE > 20 )); then                              # a pause: the end moves later
      echo "$(( $(< "$F") + PAUSE ))" > "$F.new" && mv -f "$F.new" "$F"
    fi
  fi
  echo "$NOW" > "$F.tick"
  sleep 10 9>&-
done
