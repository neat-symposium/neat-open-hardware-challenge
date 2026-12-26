#!/usr/bin/env python3
"""Generate LEADERBOARD.md, the page of the records, of every other eligible entry and of the queue of submissions,
from the entries in leaderboard/entries/ and the list leaderboard/received.json (RULES.md, section 3).

Each entry is a JSON file written by evaluate/entry.py (evaluate/submit.sh calls it) with: id, team, members,
repository, commit, folder (the copy in submissions/), received (the arrival time, UTC, ISO 8601: YYYY-MM-DDTHH:MM:SSZ,
or a date for the baselines) and evaluated (YYYY-MM-DD), organisers, baseline, design, clock_period_ns,
score_r2_mean, p_avg_uW_mean, cells, cell_area_um2, die_area_um2, utilisation_pct (of the one hardening), eligible,
problems, sessions (per session: r2, p_avg_uW) and no_record (the committee's finding that the entry differs from an
earlier one only in its seeds or in which trained model it ships, or null). The list of received submissions is kept
by evaluate/received.py.

The page holds, from top to bottom: the title; the content of leaderboard/notice.md, when it exists (a line or two
that the organisers write by hand); the current record and what the next record needs; the records; the other
eligible entries; the queue (the submissions that wait, are in evaluation or in review, oldest first, each with its
design linked to the submitted commit); all submissions, newest first; a note on the columns. An entry whose
submission is still in review is not listed in the tables. The baseline (the entry marked "baseline") is the first
record. The other entries are taken in the order received (first in, first out; the evaluation date when there is
none):
  * ineligible entries are not listed;
  * an entry of the organisers other than the baseline, and an entry with a no_record finding (RULES.md, section 3),
    goes to the other eligible entries and never moves the record; the team of an entry of the organisers carries a
    dagger;
  * an eligible entry becomes the new record when its score is at least MARGIN above the current record's score
    (accuracy record), or when its score is not below the record's and its average power is at most POWER_RATIO times
    the record's (power record);
  * every other eligible entry goes to the other eligible entries, ordered by score.
The comparisons use the unrounded numbers of the entries as the decimals they print as, so that 0.726 + 0.01 is 0.736.
The thresholds of the next record are rounded so that meeting the printed number suffices: the score up to four
decimals, the power down to two. A record is provisional while a submission received before it is waiting, in
evaluation or in review: an earlier submission evaluated later can take its place. The baselines carry a date only
and are never provisional. Prizes are decided by the organising committee and are not part of the page.
"""
import argparse
import json
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path

from received import PENDING, load

MARGIN = 0.01          # accuracy record: score >= record score + MARGIN
POWER_RATIO = 0.9      # power record: score >= record score and power <= POWER_RATIO x record power
POWER_CAP_UW = 10.0
HEADER = ["received (UTC)", "team", "design", "score R²", "power µW", "cells", "area mm² (utilisation)", "clock"]
MARK = "(organisers)"  # after the team name of an entry of the organisers (RULES.md, section 4)


def load_entries(folder):
    entries = [json.load(open(path)) for path in sorted(Path(folder).glob("*.json"))]
    return sorted(entries, key=lambda e: (not e.get("baseline"), e.get("received", e["evaluated"]), e["id"]))


def exact(value):
    """A number of an entry as the decimal it prints as."""
    return Decimal(repr(value))


def organisers_only(entry):
    """An entry of the organisers other than the baseline: listed, never a record."""
    return entry.get("organisers") and not entry.get("baseline")


def improvement(entry, record):
    """How an eligible entry raises the record (the entry of the current record, or None), or None."""
    if record is None:
        return "first record"
    score, power = exact(entry["score_r2_mean"]), exact(entry["p_avg_uW_mean"])
    record_score, record_power = exact(record["score_r2_mean"]), exact(record["p_avg_uW_mean"])
    if score >= record_score + exact(MARGIN):
        return f"+{score - record_score:.3f} R²"
    if score >= record_score and power <= exact(POWER_RATIO) * record_power:
        return f"{100 * (1 - power / record_power):.0f} % less power"
    return None


def provisional(entry, received):
    """Whether a submission received before the entry is waiting or in evaluation; never for the baseline."""
    return not entry.get("baseline") and any(item["status"] in PENDING and item["received"] < entry["received"]
                                             and not item.get("organisers") for item in received)


def classify(entries, received):
    """Split the eligible entries into records (in the order received) and the other eligible entries (by score)."""
    records, others = [], []
    for entry in entries:
        if not entry.get("eligible"):
            continue
        record = records[-1] if records else None
        how = None if organisers_only(entry) or (record and entry.get("no_record")) else improvement(entry, record)
        if how is None:
            others.append(entry)
        else:
            mark = provisional(entry, received)
            records.append(dict(entry, provisional=mark, improvement=how + (" (provisional)" if mark else "")))
    others.sort(key=lambda e: -e["score_r2_mean"])
    return records, others


def next_record(record):
    """The current record and the thresholds of the next one, as the paragraph of the page."""
    record_score, record_power = exact(record["score_r2_mean"]), exact(record["p_avg_uW_mean"])
    score = (record_score + exact(MARGIN)).quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
    power = (exact(POWER_RATIO) * record_power).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    state = ", provisional" if record["provisional"] else ""
    lines = [f"**Current record: {record['score_r2_mean']:.4f} at {record['p_avg_uW_mean']:.2f} µW "
             f"({text(record['team'])}){state}.** The next record needs a score of {score} or more, or at least the "
             f"record's score at {power} µW or less. The comparison uses the unrounded numbers."]
    if state:
        lines.append("A provisional record becomes final once every submission received before it has been evaluated.")
    return " ".join(lines)


def text(value):
    """Free text of a team for a Markdown page: one line, in which no character starts markup, a link or a table
    cell."""
    line = " ".join(str(value).split())
    for character in "\\|[]<>`*_":
        line = line.replace(character, "\\" + character)
    return line


def number(value, digits):
    return "-" if value is None else f"{value:.{digits}f}"


def clock(period_ns):
    """The clock frequency from the period, in the unit that reads best."""
    hz = 1e9 / period_ns
    for unit, scale in (("MHz", 1e6), ("kHz", 1e3)):
        if hz >= scale:
            return f"{hz / scale:.3g} {unit}"
    return f"{hz:.3g} Hz"


def area(entry):
    """Total (die) area in mm² with the utilisation of the hardening in parentheses."""
    die, util = entry.get("die_area_um2"), entry.get("utilisation_pct")
    if die is None:
        return "-"
    return f"{die / 1e6:.2f}" + (f" ({util:g} %)" if util is not None else "")


def arrival(received):
    """The arrival time as the page shows it: 2026-12-04 12:26:10 (UTC), or the date of a baseline."""
    return received.replace("T", " ").rstrip("Z")


def row(entry, extra):
    """One table row; the design links to the note EVALUATION.md in the entry's folder in submissions/."""
    team = text(entry["team"]) + (f" {MARK}" if organisers_only(entry) else "")
    design = f"[{text(entry.get('design', ''))}]({entry['folder']}/EVALUATION.md)"
    cells = entry.get("cells")
    cells = "-" if cells is None else f"{cells:,}".replace(",", " ")                 # 61 876
    return "| " + " | ".join([arrival(entry.get("received", entry["evaluated"])), team, design,
                              number(entry["score_r2_mean"], 4),
                              number(entry["p_avg_uW_mean"], 2), cells, area(entry), clock(entry["clock_period_ns"])]
                             + extra) + " |"


def design_link(item):
    """The design of a received submission, linked to the team's repository at the submitted commit."""
    design = text(item.get("design") or "-")
    url, commit = (item.get("repository") or "").strip(), item.get("commit") or ""
    if not url.startswith("https://") or any(character in url for character in " ()<>[]"):
        return design
    url = url.rstrip("/").removesuffix(".git")
    if commit and url.startswith("https://github.com/"):
        return f"[{design}]({url}/tree/{commit})"
    return f"[{design}]({url})" + (f" `{text(commit[:7])}`" if commit else "")


def submission_rows(items):
    """Rows of received submissions; an evaluated one links to its note EVALUATION.md."""
    return [f"| {arrival(item['received'])} | {text(item['team'])}"
            + (f" {MARK}" if item.get("organisers") else "") + f" | {design_link(item)} | "
            + (f"[evaluated](submissions/{item['id']}/EVALUATION.md)" if item["status"] == "evaluated"
               else item["status"]) + " |" for item in items]


def queue(received):
    """The queue: the submissions that wait, are in evaluation or in review, in the order of arrival."""
    items = sorted((item for item in received if item["status"] in PENDING), key=lambda i: (i["received"], i["id"]))
    if not items:
        return ["No submission is in the queue."]
    return ["| received (UTC) | team | design | status |", "|---|---|---|---|"] + submission_rows(items)


def all_submissions(received):
    """Every received submission, newest first, whatever its status."""
    items = sorted(received, key=lambda i: (i["received"], i["id"]), reverse=True)
    if not items:
        return ["None yet."]
    return ["| received (UTC) | team | design | status |", "|---|---|---|---|"] + submission_rows(items)


def table(header, rows, empty):
    """A Markdown table; a row with the text empty when there are no rows."""
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + (rows or ["| " + " | ".join(["", empty] + [""] * (len(header) - 2)) + " |"])


def main():
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--leaderboard", type=Path, default=root / "leaderboard",
                    help="the folder of entries/, notice.md and received.json (default: leaderboard/ of this "
                         "repository)")
    ap.add_argument("--out", type=Path, default=root, help="where LEADERBOARD.md is written (default: the repository)")
    a = ap.parse_args()
    received = load(a.leaderboard / "received.json")
    status = {item["id"]: item["status"] for item in received}
    entries = [e for e in load_entries(a.leaderboard / "entries") if status.get(e["id"], "evaluated") == "evaluated"]
    records, others = classify(entries, received)
    notice = a.leaderboard / "notice.md"

    lines = ["# Leaderboard", ""]
    if notice.is_file():
        lines += [notice.read_text().strip(), ""]
    lines += [next_record(records[-1]) if records else "There is no record yet.", "",
              "## Records", "",
              "The records, newest first. The first row is the current record. A record is an "
              f"eligible entry that scores at least {MARGIN} above the record before it, or that matches its score "
              f"with at most {100 * POWER_RATIO:.0f} % of its power ([RULES.md](RULES.md), section 3). A provisional "
              "record can still be replaced by a submission that arrived before it and waits for its evaluation or "
              "for our review.", ""]
    lines += table(HEADER + ["improvement"], [row(e, [e["improvement"]]) for e in reversed(records)], "*no record yet*")
    lines += ["", "## Other eligible entries", "",
              "Every other eligible entry, ordered by score. An entry that sets no record can still bring a useful "
              "idea, such as a new kind of network or a circuit that needs much less power. All of them are "
              "published, and all teams are invited to the summary paper.", ""]
    lines += table(HEADER, [row(e, []) for e in others], "*no entries yet*")
    lines += ["", "## The queue", "",
              "The submissions that wait for their evaluation, are in evaluation, or are evaluated and in our "
              "review, in the order in which they arrived. We start their evaluations in this order. The name of a "
              "design links to the team's repository at the submitted commit. After the review, an eligible entry "
              "moves to the tables above. A team has one submission waiting at a time: a newer one replaces it.", ""]
    lines += queue(received)
    lines += ["", "## All submissions", "", "Every submission we received, newest first.", ""]
    lines += all_submissions(received)
    lines += ["", "## How to read the columns", "",
              "- **received (UTC)**: when the submission arrived. We judge records in this order.",
              "- **score R²**: the mean R² over the test blocks of the three sessions.",
              "- **power µW**: the average power over the first 5000 test bins, the mean of the three sessions.",
              "- **cells**: the standard cells of the layout, tap and fill cells not counted.",
              "- **area**: the area of the die, with the utilisation at which it was placed.",
              "- **clock**: the clock frequency while the circuit works.", "",
              "The name of a design links to the note on its evaluation, in the folder of its evaluated files. "
              "The note also explains the design in brief."]
    (a.out / "LEADERBOARD.md").write_text("\n".join(lines) + "\n")
    print(f"records: {len(records)}, other eligible entries: {len(others)}, received submissions: {len(received)} -> "
          f"{a.out / 'LEADERBOARD.md'}")


if __name__ == "__main__":
    main()
