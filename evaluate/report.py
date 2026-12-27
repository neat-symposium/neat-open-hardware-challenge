#!/usr/bin/env python3
"""Assemble the evaluation of one submission into results.json and report.md (evaluate/evaluate.sh, its last step).

Usage: report.py <out dir> [--sessions "s1 s2 s3"] [--skip-flow] [--power-cap-uW 10] [--empty-r2-max 0.1]
                 [--prepared data/prepared] [--submission <submission dir>]
Reads from <out dir>: identity.json, lint.txt, regenerate.json (present when the regeneration check ran),
harden/harden.json, and per session accuracy.json, synth_view/rt.json, synth_view.json, empty.json, zero.json,
measure/measure.json and consistency.json; and the length of each test block from the prepared sessions. From the
accepted layout it reports the slew violations on clock pins and on pins of memory blocks at the nine corners
(flow/tools/slew_violations.py). With --submission it lists, for the committee, every file over 1 MB and every binary
file in pipeline/ and in rtl/ outside rtl/gen/ of the submission: trained parameters stored there would reach the
pipeline's copy (RULES.md, section 8). Neither decides anything.

The score is the mean R² over the sessions. A submission is eligible when every check passed and every result is present
(a missing result counts as a failed check): the evaluation ended within its 18 days; one netlist; no failed
regeneration; an RTL output for every bin of the whole test blocks; real time met over the whole test blocks, decided on
the output file of the synthesis view (flow/tools/rt_stats.py), which gives the RTL outputs, latencies and output times
on every bin; an empty-stream R² at most 0.1 over 5000 bins (a design that decodes without input shows a positive R²; an
output that is only noisy gives a negative one); the netlist placed and routed with setup and hold met at all nine
corners, no routing violation and within the limits of cells and memory blocks; per session a power measurement with
every delay annotated, real time met on the routed circuit and its outputs equal to the RTL outputs; a mean average
power within the limit (RULES.md, sections 2 and 8). The clock cycles and active time per bin of the whole test block
are reported next to those of the power window (RULES.md, section 2: the same circuit at all times); they decide
nothing. Nor does the zero-image R², over 5000 bins with every word of the image 0: it is reported for the committee,
which checks that an image does not only choose between fixed parts made for each session (RULES.md, section 6). A
design without an image has no zero-image run.
"""
import argparse
import codecs
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

from leaderboard import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "flow" / "tools"))
from slew_violations import slew_violations  # noqa: E402

CHECK_BINS = 5000
SESSIONS = "indy_20160622_01 indy_20160630_01 indy_20170131_02"
LARGE_BYTES = 10**6            # a file above 1 MB is listed for the committee


def load(path):
    return json.load(open(path)) if path.exists() else None


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def mean_of_all(values):
    """The mean, or None when any value is missing: a score needs every session."""
    return sum(values) / len(values) if values and all(v is not None for v in values) else None


def ns(value):
    """A slack in ns with two decimals (LibreLane writes an exact 0 as an integer)."""
    return fmt(None if value is None else float(value), 2)


def large_or_binary(submission):
    """The files over 1 MB and the binary files (a NUL byte, or bytes that are not UTF-8 text in the first megabyte) in
    pipeline/ and in rtl/ outside rtl/gen/: [{"path", "bytes", "binary"}], symbolic links aside."""
    found = []
    for top in ("pipeline", "rtl"):
        for root, dirs, files in os.walk(submission / top):
            if top == "rtl" and Path(root) == submission / "rtl":
                dirs[:] = [d for d in dirs if d != "gen"]
            for name in sorted(files):
                path = Path(root, name)
                if path.is_symlink() or not path.is_file():
                    continue
                with open(path, "rb") as f:
                    head = f.read(LARGE_BYTES)
                try:
                    codecs.getincrementaldecoder("utf-8")().decode(head, final=False)
                    binary = b"\0" in head
                except UnicodeDecodeError:
                    binary = True
                size = path.stat().st_size
                if size > LARGE_BYTES or binary:
                    found.append({"path": path.relative_to(submission).as_posix(), "bytes": size, "binary": binary})
    return sorted(found, key=lambda f: f["path"])


def fmt(value, digits=3):
    """A value for the report: "-" when missing, yes or no, a whole number in groups of three digits, another number
    with the given decimals (never "-0.000")."""
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}".replace(",", " ")                 # 61 876
    if not isinstance(value, float):
        return str(value)
    text = f"{value:.{digits}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def table(header, rows):
    """A Markdown table."""
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + ["| " + " | ".join(r) + " |" for r in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path, help="the out dir of evaluate/evaluate.sh")
    ap.add_argument("--sessions", default=SESSIONS, help="the sessions evaluated (default: all three)")
    ap.add_argument("--skip-flow", action="store_true", help="the flow was not run: no hardening and no power")
    ap.add_argument("--power-cap-uW", type=float, default=10.0, help="the power cap in µW (default 10)")
    ap.add_argument("--empty-r2-max", type=float, default=0.1,
                    help="the highest R² of the empty-stream check (default 0.1)")
    ap.add_argument("--prepared", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "prepared",
                    help="the prepared sessions, for the length of the test blocks (default: data/prepared)")
    ap.add_argument("--submission", type=Path, default=None, help="the evaluated submission (its files are listed)")
    a = ap.parse_args()
    out = a.out

    submission = load(out / "submission.json") or {}
    identity = load(out / "identity.json")
    regeneration = load(out / "regenerate.json")
    harden = load(out / "harden" / "harden.json") if not a.skip_flow else None
    lint = (out / "lint.txt").read_text().splitlines() if (out / "lint.txt").exists() else []
    lint_flags = [line for line in lint if line.startswith("FLAG")]
    files = large_or_binary(a.submission) if a.submission else None

    problems = []
    stopped = sorted(str(log.parent.relative_to(out)) for log in out.glob("**/sim.log")
                     if "time limit of the evaluation" in log.read_text(errors="replace"))
    if stopped:                                                    # RULES.md, section 8: 18 days for the evaluation
        problems.append("the evaluation reached its time limit of 18 days; stopped: " + ", ".join(stopped))
    if not (identity and identity.get("identical")):
        problems.append("the generated files differ between the sessions (not one netlist)")
    if regeneration:
        failed = [s for s, v in regeneration.items() if v == "failed"]
        if failed:
            problems.append("regeneration failed: " + ", ".join(failed))

    sessions = {}
    for s in a.sessions.split():
        d = out / s
        acc, rt, view = load(d / "accuracy.json"), load(d / "synth_view" / "rt.json"), load(d / "synth_view.json")
        empty, zero = load(d / "empty.json"), load(d / "zero.json")
        npz = a.prepared / f"{s}.npz"
        block = len(np.load(npz)["ind_test"]) if npz.is_file() else None
        row = {
            "r2": acc["r2"] if acc else None,
            "r2_x": acc["r2_x"] if acc else None,
            "r2_y": acc["r2_y"] if acc else None,
            "test_bins": acc["bins"] if acc else None,
            "test_block_bins": block,
            "real_time_met": bool(rt and rt.get("pass") and rt.get("bins") == block),
            "synth_view_equals_rtl": bool(view and view.get("equal")),
            "empty_stream_r2": empty.get("r2") if empty else None,
            "zero_image_r2": zero.get("r2") if zero and not zero.get("skipped") else None,
            "block_cycles_per_bin": rt.get("cycles_per_bin") if rt else None,
            "block_active_ns_mean": rt.get("active_ns_mean") if rt else None,
        }
        if not (acc and finite(acc["r2"])):
            problems.append(f"{s}: no accuracy result")
        elif acc["bins"] != block:
            problems.append(f"{s}: the RTL output has {acc['bins']} bins, the test block {block}")
        if not row["real_time_met"]:
            problems.append(f"{s}: real time not met over the whole test block (or not checked)")
        if not row["synth_view_equals_rtl"]:
            where = f"from bin {view['first_difference_bin']} on" if view else "(not compared)"
            problems.append(f"{s}: the synthesis view does not give the RTL outputs and latencies {where}")
        if not empty or empty.get("bins") != CHECK_BINS or not finite(empty.get("r2")):
            problems.append(f"{s}: empty-stream check incomplete")
        elif empty["r2"] > a.empty_r2_max:
            problems.append(f"{s}: empty-stream R² {empty['r2']:.3f} above {a.empty_r2_max}")
        if not a.skip_flow:
            measure, consistency = load(d / "measure" / "measure.json"), load(d / "consistency.json")
            row.update({
                "p_avg_uW": measure["p_total_uW"] if measure else None,
                "p_leak_uW": measure["p_leak_uW"] if measure else None,
                "e_bin_nJ": measure["e_bin_nJ"] if measure else None,
                "cycles_per_bin": measure["cycles_per_bin"] if measure else None,
                "active_ns_mean": measure.get("active_ns_mean") if measure else None,
                "latency_ns_max": measure["latency_ns_max"] if measure else None,
                "gls_real_time_met": measure.get("real_time_met") is True if measure else False,
                "gls_equals_rtl": bool(consistency and consistency.get("gls_equals_rtl")),
            })
            if measure is None:
                problems.append(f"{s}: no power measurement")
            elif not row["gls_real_time_met"]:
                problems.append(f"{s}: real time not met on the routed circuit")
            if measure is not None and measure.get("sdf_errors") != 0:
                problems.append(f"{s}: {measure.get('sdf_errors', 'uncounted')} delays of the routed circuit "
                                "not annotated")
            if not row["gls_equals_rtl"]:
                problems.append(f"{s}: the output of the routed circuit differs from the RTL output, or was not "
                                "compared")
        sessions[s] = row

    hardening, slew = None, None
    if a.skip_flow:
        problems.append("the flow was skipped: no layout and no power measurement")
    else:
        keys = ("cells", "cell_area_um2", "die_area_um2", "utilisation_pct", "hold_margin_ns", "setup_ws_ns",
                "hold_ws_ns", "setup_ws_all_corners_ns", "setup_worst_corner", "hold_ws_all_corners_ns",
                "hold_worst_corner", "pass", "reasons", "attempts")
        hardening = {k: harden.get(k) for k in keys} if harden else None
        resolved = out / "harden" / "runs" / "accepted" / "resolved.json"
        if hardening and hardening["hold_margin_ns"] is None and resolved.is_file():   # the accepted run's own setting
            hardening["hold_margin_ns"] = json.load(open(resolved)).get("GRT_RESIZER_HOLD_SLACK_MARGIN")
        if not (harden and harden.get("pass")):
            reasons = "; ".join(harden.get("reasons", [])) if harden else "no accepted run"
            problems.append(f"no accepted layout ({reasons})")
        elif (out / "harden" / "runs" / "accepted").is_dir():
            slew = slew_violations(str(out / "harden" / "runs" / "accepted"))

    score = mean_of_all([r["r2"] for r in sessions.values()])
    p_avg = None if a.skip_flow else mean_of_all([r["p_avg_uW"] for r in sessions.values()])
    if p_avg is not None and p_avg > a.power_cap_uW:
        problems.append(f"average power {p_avg:.3f} µW above the limit of {a.power_cap_uW:g} µW")
    results = {
        "team": submission.get("team"), "design": submission.get("design"),
        "clock_period_ns": submission.get("clock_period_ns"),
        "score_r2_mean": score, "p_avg_uW_mean": p_avg, "power_cap_uW": a.power_cap_uW,
        "eligible": not problems, "problems": problems,
        "harden": hardening, "slew_violations": slew, "lint_flags": lint_flags, "regeneration": regeneration,
        "sessions": sessions, "large_or_binary_files": files,
    }
    json.dump(results, open(out / "results.json", "w"), indent=1)

    lines = [f"# Evaluation: {text(submission.get('team', '?'))}: {text(submission.get('design', '?'))}", "",
             f"Score (mean test R²): **{fmt(score, 4)}**. Average power (mean of the sessions): **{fmt(p_avg)} µW** "
             f"(limit {a.power_cap_uW:g} µW). Eligible: **{'yes' if not problems else 'no'}**.", ""]
    if problems:
        lines += ["Problems:", "", *[f"- {p}" for p in problems], ""]
    if hardening:
        h = hardening
        cell_mm2 = h["cell_area_um2"] / 1e6 if h["cell_area_um2"] else None
        die_mm2 = h["die_area_um2"] / 1e6 if h["die_area_um2"] else None
        lines += [f"Layout: {fmt(h['cells'])} standard cells with {fmt(cell_mm2)} mm² of area, on a die of "
                  f"{fmt(die_mm2, 2)} mm² at {fmt(h['utilisation_pct'])} % utilisation. Hold margin of the timing "
                  f"repair: {fmt(h['hold_margin_ns'], 1)} ns. Worst slack at the typical corner (tt, 1.8 V, 25 °C): "
                  f"setup {ns(h['setup_ws_ns'])} ns, hold {ns(h['hold_ws_ns'])} ns. Over all nine corners: "
                  f"setup {ns(h['setup_ws_all_corners_ns'])} ns ({h['setup_worst_corner'] or '-'}), "
                  f"hold {ns(h['hold_ws_all_corners_ns'])} ns ({h['hold_worst_corner'] or '-'}).", ""]
        attempts = [f"{a.get('run') or 'u' + str(a['utilisation_pct'])} {a['status']} after {a['minutes']} min"
                    + (f" ({a['reason']})" if a.get("reason") else "") for a in h["attempts"] or []]
        if attempts:     # a crashed attempt is repeated once (run <tag>_retry), flow/harden.sh
            lines += ["Place and route: run " + "; run ".join(attempts) + ".", ""]
    if slew:
        tt = slew["corners"].get("nom_tt_025C_1v80", {})
        plural = lambda n, word: f"{n} {word}" + ("" if n == 1 else "s")
        memory = lambda n: f"{n} pin of a memory block" if n == 1 else f"{n} pins of memory blocks"
        all_tt = plural(tt.get("pins", 0), "pin")
        if slew["worst"]:
            found = (f"{plural(slew['clock_pins'], 'clock pin')} and {memory(slew['macro_pins'])} with a violation at "
                     f"one corner or more. At the typical corner with nominal parasitics: "
                     f"{plural(tt.get('clock_pins', 0), 'clock pin')} and {memory(tt.get('macro_pins', 0))}, of "
                     f"{all_tt} with a violation in the whole design. The worst, each at its worst corner:")
        else:
            found = (f"none. At the typical corner with nominal parasitics, {all_tt} of the whole design "
                     f"{'has' if tt.get('pins', 0) == 1 else 'have'} a violation.")
        lines += ["Slow signal edges (slew violations) on clock pins and on pins of memory blocks, at the nine "
                  "corners. They are reported and do not reject a layout. Found: " + found, ""]
        if slew["worst"]:
            lines += ["| pin | cell | corner | slew ns | limit ns |", "|---|---|---|---|---|"]
            lines += [f"| {f['pin']} | {f['cell'] or '-'} | {f['corner']} | {f['slew_ns']:.3f} | {f['limit_ns']:.3f} |"
                      for f in slew["worst"]]
            lines.append("")
    lines += ["Accuracy and checks, on the whole test block (the empty-stream check and the zero-image run on 5000 "
              "bins; the zero-image R² is information for the committee):", ""]
    lines += table(["session", "R²", "R² x", "R² y", "synthesis view = RTL", "real time", "empty R²", "zero-image R²"],
                   [[s, fmt(r["r2"], 4), fmt(r["r2_x"]), fmt(r["r2_y"]), fmt(r["synth_view_equals_rtl"]),
                     fmt(r["real_time_met"]), fmt(r["empty_stream_r2"]), fmt(r["zero_image_r2"])]
                    for s, r in sessions.items()])
    if not a.skip_flow:
        us = lambda value: value / 1000 if value is not None else None
        lines += ["", "Power, on the first 5000 test bins of the routed circuit:", ""]
        lines += table(["session", "power µW", "leakage µW", "energy/bin nJ", "cycles/bin", "latency max µs",
                        "routed circuit = RTL"],
                       [[s, fmt(r["p_avg_uW"]), fmt(r["p_leak_uW"]), fmt(r["e_bin_nJ"]), fmt(r["cycles_per_bin"], 1),
                         fmt(us(r["latency_ns_max"]), 1), fmt(r["gls_equals_rtl"])] for s, r in sessions.items()])
        lines += ["", "Activity per bin: the power window (the routed circuit, first 5000 bins) and the whole test "
                  "block (the synthesis view).", ""]
        lines += table(["session", "cycles/bin window", "cycles/bin block", "active µs/bin window",
                        "active µs/bin block"],
                       [[s, fmt(r["cycles_per_bin"], 1), fmt(r["block_cycles_per_bin"], 1),
                         fmt(us(r["active_ns_mean"]), 2), fmt(us(r["block_active_ns_mean"]), 2)]
                        for s, r in sessions.items()])
    lines += ["", "Lint of the Verilog files outside rtl/gen/: "
              + ("; ".join(lint_flags) if lint_flags else "nothing to inspect") + "."]
    if files is not None:
        listed = [f"{f['path']} ({f['bytes'] / 1e6:.1f} MB{', binary' if f['binary'] else ''})" for f in files]
        lines.append("Files over 1 MB or binary in pipeline/ and in rtl/ outside rtl/gen/, for the committee: "
                     + ("; ".join(listed) if listed else "none") + ".")
    if regeneration:
        lines.append("Our retraining on the sandbox data: "
                     + ", ".join(f"{s} {v}" for s, v in regeneration.items()) + ".")
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
