"""Summarize the operator-confirmed SmartBox results and restart observations."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import median

from run import SCENARIOS


def rows(path):
    if not path.exists():
        return []
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def stats(values):
    values = list(values)
    return (min(values), median(values), max(values)) if values else ()


def fmt(values):
    return " / ".join(f"{value:.3f}".rstrip("0").rstrip(".") for value in values) or "—"


def confusion(valid, truth, prediction):
    counts = Counter((row[truth], row[prediction]) for row in valid)
    return tuple(counts[pair] for pair in [("1", "1"), ("0", "1"), ("0", "0"), ("1", "0")])


def cue_timing(directory, row):
    trace = directory / row["scenario"] / "uart.jsonl"
    if not trace.exists():
        return ""
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    phase = row["challenge_phase"]
    starts, ends = ("VAL SLEEP", "VAL WAKE ") if phase == "sleep" else ("VAL START", "VAL FINISH ")
    cue = next((index for index, event in enumerate(events) if event.get("cue") == phase), None)
    if cue is None:
        return ""
    start = next((event for event in reversed(events[:cue]) if event.get("rx") == starts), None)
    stop = next((event for event in events[cue:] if event.get("cue") == "stop"), None)
    end = next((event for event in events[cue:] if event.get("rx", "").startswith(ends)), None)
    if not all((start, stop, end)):
        return ""
    offset = events[cue]["monotonic_s"] - start["monotonic_s"]
    margin = end["monotonic_s"] - stop["monotonic_s"]
    return f" Host cues began {offset * 1000:.0f} ms after phase start and ended {margin * 1000:.0f} ms before phase end."


def report(directory):
    attempts = rows(directory / "attempts.csv")
    valid = [row for row in attempts if row["status"] == "valid"]
    counts = Counter(row["scenario"] for row in valid)
    lines = ["# SmartBox validation", "",
             f"{len(valid)} of 35 planned windows confirmed and complete across {len(attempts)} attempts.", "",
             "A gentle tap is labeled as both physical motion and impact. "
             "Subtle movement is a brief nudge with the box closed. "
             "The box-state positive class is open. Results describe the tested conditions and lighting.", "",
             "## Detection", "", "| Decision | TP | FP | TN | FN | Accuracy |",
             "|---|---:|---:|---:|---:|---:|"]
    decisions = [("Box state", "gt_open", "detected_open")]
    decisions += [(f"{algorithm.upper()} {event}", f"gt_{event}", f"{algorithm}_{event}")
                  for algorithm in ("a", "b") for event in ("motion", "impact")]
    for title, truth, prediction in decisions:
        tp, fp, tn, fn = confusion(valid, truth, prediction)
        accuracy = f"{(tp + tn) / len(valid):.1%}" if valid else "—"
        lines.append(f"| {title} | {tp} | {fp} | {tn} | {fn} | {accuracy} |")
    lines += ["", "## Execution and acquisition timing", "",
              "Each entry gives minimum / median / maximum. At 80 MHz, time in µs equals cycles "
              "divided by 80. At 40 mW, estimated energy in µJ equals time in µs multiplied by 0.04. "
              "Energy covers the profiled processing calls.", "",
              "| Scenario | Valid | Algorithm | Cycles | Time (µs) | Energy (µJ) | Acquisition (ms) |",
              "|---|---:|---|---:|---:|---:|---:|"]
    for scenario, *_ in SCENARIOS:
        windows = [row for row in valid if row["scenario"] == scenario]
        acquisition = stats(int(row["acquisition_ms"]) for row in windows)
        for algorithm in ("a", "b"):
            cycles = stats(int(row[f"{algorithm}_cycles"]) for row in windows)
            lines.append(f"| {scenario.replace('_', ' ')} | {counts[scenario]} | {algorithm.upper()} | "
                         f"{fmt(cycles)} | {fmt(c / 80 for c in cycles)} | "
                         f"{fmt(c / 2000 for c in cycles)} | {fmt(acquisition)} |")
    lines += ["", "## Algorithm disagreements", "",
              "| Test | Scenario | Ground truth motion / impact | A motion / impact | B motion / impact | "
              "Peak (mg) | Block RMS (mg) |", "|---:|---|---|---|---|---:|---:|"]
    disagreements = [row for row in valid if (row["a_motion"], row["a_impact"]) !=
                     (row["b_motion"], row["b_impact"])]
    for row in disagreements:
        lines.append("| {test} | {scenario} | {gt_motion} / {gt_impact} | {a_motion} / {a_impact} | "
                     "{b_motion} / {b_impact} | {peak_mg} | {max_block_rms_mg} |".format(**row))
    if not disagreements:
        lines.append("| — | No disagreements among confirmed windows | — | — | — | — | — |")
    lines += ["", "## Failed and incomplete attempts", ""]
    failures = [row for row in attempts if row["status"] != "valid"]
    if not failures:
        lines.append("No failed or incomplete attempts recorded.")
    for row in failures:
        note = row["operator_note"] or "No operator note"
        lines.append(f"- Attempt {row['test']}, {row['scenario']}, {row['status']}. {note}")
    lines += ["", "## Sleep and sensor restart", ""]
    sleep = rows(directory / "sleep_cycles.csv")
    baseline = [row for row in sleep if row["scenario"] == "sleep_baseline"]
    restarted = [row for row in baseline if row["after_observed_wake"] == "1"]
    complete = sum(row["status"] == "complete" for row in restarted)
    if baseline:
        lines.append(f"{complete} of {len(restarted)} baseline acquisitions after an observed wake "
                     "captured all 60 IMU and 10 light samples.")
        for field, label in (("sleep_ms", "Firmware sleep"), ("host_sleep_ms", "Host sleep"),
                             ("acquisition_ms", "Firmware acquisition"), ("host_period_ms", "Host period")):
            lines.append(f"- {label} in ms, minimum / median / maximum "
                         f"{fmt(stats(float(row[field]) for row in restarted if row[field]))}.")
        lines.append("- Baseline timing uses cycles after an observed wake. "
                     "The first buffered UART burst included multiple phase lines at the same host timestamp.")
        if restarted:
            a_positive = sum(row["a_motion"] == "1" for row in restarted)
            b_positive = sum(row["b_motion"] == "1" for row in restarted)
            confirmation = directory / "sleep_baseline_confirmation.json"
            if confirmation.exists() and json.loads(confirmation.read_text())["gt_motion"] == 0:
                lines.append(f"- The operator confirmed the box stayed closed and untouched. "
                             f"After observed wakes, A reported false motion on "
                             f"{a_positive}/{len(restarted)} windows and B on {b_positive}/{len(restarted)}.")
            else:
                lines.append(f"- Baseline motion output after observed wakes was positive on "
                             f"{a_positive}/{len(restarted)} windows for A and {b_positive}/{len(restarted)} for B.")
    else:
        lines.append("Sleep measurements pending.")
    for row in (record for record in sleep if record["scenario"] != "sleep_baseline"):
        if row["challenge_confirmed"] != "1" or row["status"] != "complete":
            lines.append(f"- {row['scenario']} was inconclusive ({row['status']}).")
        elif row["challenge_phase"] == "sleep":
            lines.append(f"- The operator confirmed a movement wholly inside sleep. "
                         f"The next window saw A motion={row['a_motion']} and B motion={row['b_motion']}. "
                         "The sleep-phase event had no acquisition window and is excluded from algorithm accuracy. "
                         "The next window's decisions describe its own samples."
                         + cue_timing(directory, row))
        elif row["challenge_phase"] == "acquisition":
            lines.append(f"- The operator confirmed movement during acquisition. "
                         f"A motion={row['a_motion']} and B motion={row['b_motion']}. "
                         f"The peak was {row['peak_mg']} mg and the maximum block RMS was "
                         f"{row['max_block_rms_mg']} mg. The binary decisions alone cannot distinguish "
                         "this movement from the stationary post-wake false positives."
                         + cue_timing(directory, row))
    production = rows(directory / "production_cycles.csv")
    if (directory / "production_restored").exists():
        count = sum(row["status"] == "complete" for row in production)
        periods = stats(float(row["host_period_ms"]) for row in production if row["host_period_ms"])
        lines.append(f"- The original Release image was flashed and verified. "
                     f"UART reported {count} complete acquisitions in {len(production)} recorded cycles, "
                     f"with host completion-to-completion periods of {fmt(periods)} ms.")
    (directory / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    report(parser.parse_args().directory)
