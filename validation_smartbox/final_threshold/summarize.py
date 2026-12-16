"""Export threshold metrics with explicit historical precision bounds."""
from collections import Counter
import csv
import math
from pathlib import Path
import re
from statistics import mean, median
import struct
import sys


def read(path):
    if not path.exists():
        return []
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows, fields=None):
    if not rows and fields is None:
        return
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def f32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def logged_mg(value):
    return int(f32(value * 1000))


def retrospective_prediction(logged, threshold, peak=False):
    floor_mg = logged_mg(threshold)
    if logged < floor_mg:
        return "0"
    if logged > floor_mg:
        return "1"
    if peak:
        # Nearby FP32 magnitudes form a 2^-24 g lattice below 1 g and
        # a subset of it above 1 g. The subtraction is exact in this range.
        step = 2**-24
        last_at_or_below = math.floor(threshold / step) * step
        if logged_mg(last_at_or_below) < logged:
            return "1"
    return "?"


def matrix(dataset, scope, decision, setting, bound, pairs):
    counts = Counter(pairs)
    tp, fp, tn, fn = (counts[key] for key in (("1", "1"), ("0", "1"), ("0", "0"), ("1", "0")))
    n = tp + fp + tn + fn
    return dict(dataset=dataset, scope=scope, decision=decision, setting=setting, bound=bound,
                windows=n, tp=tp, fp=fp, tn=tn, fn=fn,
                accuracy_pct=(tp + tn) * 100 / n if n else "",
                sensitivity_pct=tp * 100 / (tp + fn) if tp + fn else "",
                specificity_pct=tn * 100 / (tn + fp) if tn + fp else "")


def retrospective(source, directory):
    rows = [row for row in read(source) if row["status"] == "valid" and row["action_confirmed"] == "1"]
    if len(rows) != 35:
        raise ValueError("Expected the 35 original calibrated and independently labeled windows")
    windows = []
    for row in rows:
        windows.append(dict(test=row["test"], scenario=row["scenario"],
                            gt_open=row["gt_open"], gt_motion=row["gt_motion"], gt_impact=row["gt_impact"],
                            a_peak_logged_mg=row["a_peak_mg"], b_rms_logged_mg=row["max_block_rms_mg"],
                            old_a_motion=row["a_motion"], old_b_motion=row["b_motion"],
                            new_a_motion=retrospective_prediction(int(row["a_peak_mg"]), f32(.015), peak=True),
                            new_b_motion=retrospective_prediction(int(row["max_block_rms_mg"]), f32(.010)),
                            a_impact=row["a_impact"], b_impact=row["b_impact"], detected_open=row["detected_open"]))
    write(directory / "retrospective_windows.csv", windows)

    metrics = []
    for algo in "ab":
        metrics.append(matrix("retrospective", "all", f"{algo}_motion", "old", "exact_logged",
                              [(row["gt_motion"], row[f"old_{algo}_motion"]) for row in windows]))
        uncertain = any(row[f"new_{algo}_motion"] == "?" for row in windows)
        for bound, fill in (("all_ambiguous_negative", "0"), ("all_ambiguous_positive", "1")) if uncertain else (
            ("determined_from_logged_metrics", "0"),):
            metrics.append(matrix("retrospective", "all", f"{algo}_motion", "new", bound,
                                  [(row["gt_motion"], fill if row[f"new_{algo}_motion"] == "?" else
                                    row[f"new_{algo}_motion"]) for row in windows]))
        metrics.append(matrix("retrospective", "all", f"{algo}_impact", "same", "exact_logged",
                              [(row["gt_impact"], row[f"{algo}_impact"]) for row in windows]))
    metrics.append(matrix("retrospective", "all", "box_open", "same", "exact_logged",
                          [(row["gt_open"], row["detected_open"]) for row in windows]))
    write(directory / "retrospective_metrics.csv", metrics)


def fresh(directory):
    attempts = read(directory / "fresh_windows.csv")
    rows = [row for row in attempts if row["status"] == "valid" and row["action_confirmed"] == "1"]
    if not rows:
        return
    no_impact = [row for row in rows if row["gt_impact"] == "0"]
    metrics = []
    execution = []
    for algo in "ab":
        for scope, group in (("all", rows), ("stationary_and_gentle_motion", no_impact)):
            for setting in ("old", "new"):
                metrics.append(matrix("independent", scope, f"{algo}_motion", setting, "exact_on_device",
                                      [(row["gt_motion"], row[f"{setting}_{algo}_motion"]) for row in group]))
        metrics.append(matrix("independent", "all", f"{algo}_impact", "same", "exact_on_device",
                              [(row["gt_impact"], row[f"{algo}_impact"]) for row in rows]))
        for name, group in [("all", rows)] + [
            (name, [row for row in rows if row["scenario"] == name])
            for name in sorted({row["scenario"] for row in rows})
        ]:
            cycles = [int(row[f"{algo}_cycles"]) for row in group]
            execution.append(dict(group=name, algorithm=algo.upper(), windows=len(cycles),
                                  min_cycles=min(cycles), median_cycles=median(cycles), max_cycles=max(cycles),
                                  min_time_us=min(cycles)/80, median_time_us=median(cycles)/80, max_time_us=max(cycles)/80,
                                  min_energy_uJ_at_40_mW=min(cycles)/2000, median_energy_uJ_at_40_mW=median(cycles)/2000,
                                  max_energy_uJ_at_40_mW=max(cycles)/2000))
    metrics.append(matrix("independent", "all", "box_open", "same", "exact_on_device",
                          [(row["gt_open"], row["detected_open"]) for row in rows]))
    write(directory / "independent_metrics.csv", metrics)
    write(directory / "execution_summary.csv", execution)
    fields = ["orientation", "windows", "old_a_false_motion", "new_a_false_motion", "old_b_false_motion",
              "new_b_false_motion", "max_peak_mg", "max_rms_mg", "mean_x", "mean_y", "mean_z",
              "angle_from_upright_deg"]
    stationary = [row for row in rows if row["scenario"] == "stationary"]
    by_pose = []
    groups = {name: [row for row in stationary if row["orientation"] == name]
              for name in sorted({row["orientation"] for row in stationary})}
    vectors = {}
    for name, group in groups.items():
        samples = []
        for attempt in {row["attempt"] for row in group}:
            ids = {row["window"] for row in group if row["attempt"] == attempt}
            samples.extend(sample for sample in read(directory / f"attempt-{int(attempt):03d}" / "samples.csv")
                           if sample["window"] in ids)
        if samples:
            vectors[name] = [mean(int(sample[axis]) for sample in samples) for axis in "xyz"]

    for name, group in groups.items():
        counts = {f"{setting}_{algo}_false_motion": sum(row[f"{setting}_{algo}_motion"] == "1" for row in group)
                  for setting in ("old", "new") for algo in "ab"}
        vector = vectors.get(name)
        upright = vectors.get("upright")
        coordinates = dict(zip(("mean_x", "mean_y", "mean_z"), vector)) if vector else {}
        if vector and upright:
            dot = sum(x*y for x, y in zip(vector, upright)) / (math.hypot(*vector)*math.hypot(*upright))
            coordinates["angle_from_upright_deg"] = math.degrees(math.acos(max(-1, min(1, dot))))
        by_pose.append(dict(orientation=name, windows=len(group), **counts, **coordinates,
                            max_peak_mg=max(int(row["peak_nanog"])/10**6 for row in group),
                            max_rms_mg=max(int(row["max_rms_nanog"])/10**6 for row in group)))
    write(directory / "stationary_by_orientation.csv", by_pose, fields)


def timing(directory):
    windows = [row for row in read(directory / "fresh_windows.csv") if row["status"] == "valid"]
    production = read(directory / "production_cycles.csv")
    summary = []
    for dataset, rows, fields in (
        ("post_wake_trace", windows, ("sleep_ticks", "host_sleep_ms", "host_wake_to_start_ms", "acquisition_ms")),
        ("production_after_restore", production, ("host_period_ms",)),
    ):
        for field in fields:
            values = [float(row[field]) for row in rows if row.get(field)]
            if values:
                summary.append(dict(dataset=dataset, metric=field, windows=len(values),
                                    minimum=min(values), median=median(values), maximum=max(values)))
    write(directory / "timing_summary.csv", summary)

    raw = directory / "production" / "uart.raw"
    if not raw.exists():
        return
    frames = []
    frame = None
    for line in raw.read_text(errors="replace").splitlines():
        if line == "Acquisition successful":
            frame = dict(window=len(frames) + 1)
        elif frame is not None:
            matched = re.fullmatch(r"([AB]): Motion=(\d), Impact=(\d), Peak=(\d+) mg"
                                   r"(?:, RMS=(\d+) mg)?, (\d+) cycles", line)
            if not matched:
                continue
            algorithm, motion, impact, peak, rms, cycles = matched.groups()
            prefix = algorithm.lower()
            frame.update({f"{prefix}_motion": motion, f"{prefix}_impact": impact,
                          f"{prefix}_peak_mg": peak, f"{prefix}_cycles": cycles})
            if rms is not None:
                frame["b_rms_mg"] = rms
            if "a_cycles" in frame and "b_cycles" in frame:
                frames.append(frame)
                frame = None
    write(directory / "production_decisions.csv", frames)


if __name__ == "__main__":
    retrospective(Path(sys.argv[1]), Path(sys.argv[2]))
    fresh(Path(sys.argv[2]))
    timing(Path(sys.argv[2]))
