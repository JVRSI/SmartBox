"""Export numerical summaries for the calibrated SmartBox session."""
from collections import Counter
import csv
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import SCENARIOS

CPU_MHZ = 80
ACTIVE_MW = 40


def load(path):
    if not path.exists():
        return []
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, rows, fields):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)


def stats(values):
    return {"min": min(values), "median": median(values), "max": max(values)}


def summarize_classification(directory, valid):
    targets = [
        ("box_open", "gt_open", "detected_open"),
        ("a_motion", "gt_motion", "a_motion"),
        ("b_motion", "gt_motion", "b_motion"),
        ("a_impact", "gt_impact", "a_impact"),
        ("b_impact", "gt_impact", "b_impact"),
    ]
    groups = [("all", valid)] + [
        (name, [row for row in valid if row["scenario"] == name]) for name, *_ in SCENARIOS
    ]
    confusion = []
    execution = []
    for scenario, rows in groups:
        if not rows:
            continue
        for name, truth, result in targets:
            counts = Counter((row[truth], row[result]) for row in rows)
            tp, fp, tn, fn = (counts[key] for key in (("1", "1"), ("0", "1"), ("0", "0"), ("1", "0")))
            confusion.append(dict(scenario=scenario, decision=name, windows=len(rows),
                                  tp=tp, fp=fp, tn=tn, fn=fn,
                                  accuracy_pct=round(100 * (tp + tn) / len(rows), 6)))
        for algorithm in ("a", "b"):
            cycles = [int(row[f"{algorithm}_cycles"]) for row in rows]
            metrics = {}
            for unit, values in (
                ("cycles", cycles),
                ("time_us", [cycles / CPU_MHZ for cycles in cycles]),
                ("energy_uJ_at_40_mW", [cycles * ACTIVE_MW / (CPU_MHZ * 1000) for cycles in cycles]),
                ("acquisition_ms", [float(row["acquisition_ms"]) for row in rows]),
            ):
                metrics.update({f"{stat}_{unit}": value for stat, value in stats(values).items()})
            execution.append(dict(scenario=scenario, algorithm=algorithm.upper(), windows=len(rows), **metrics))
    write(directory / "confusion_matrices.csv", confusion,
          ["scenario", "decision", "windows", "tp", "fp", "tn", "fn", "accuracy_pct"])
    if execution:
        write(directory / "execution_summary.csv", execution, list(execution[0]))

    windows = []
    for row in valid:
        entry = {key: row[key] for key in
                 ("test", "scenario", "imu_count", "light_count", "acquisition_ms", "a_cycles", "b_cycles")}
        for algorithm in ("a", "b"):
            processing_us = int(row[f"{algorithm}_cycles"]) / CPU_MHZ
            entry[f"{algorithm}_time_us"] = processing_us
            entry[f"{algorithm}_energy_uJ_at_40_mW"] = round(processing_us * ACTIVE_MW / 1000, 7)
        windows.append(entry)
    if windows:
        write(directory / "processing_by_window.csv", windows, list(windows[0]))
    if valid:
        distinct = [row for row in valid if (row["a_motion"], row["a_impact"]) != (row["b_motion"], row["b_impact"])]
        write(directory / "algorithm_disagreements.csv", distinct, list(valid[0]))


def summarize_energy(directory):
    phase = load(directory / "energy_phase_cycles.csv")
    timed_host = load(directory / "timed_production_host_periods.csv")
    production = load(directory / "production_cycles.csv")
    phase_fields = [
        ("active_ms", "ms"), ("sleep_ms", "ms"), ("period_ms", "ms"), ("duty_pct", "%"),
        ("active_energy_mJ_at_40_mW", "mJ"), ("sleep_s", "mJ per mW of sleep power"),
        ("active_average_mW_at_40_mW", "mW"), ("sleep_fraction", "fraction"),
    ]
    host_scaled = []
    if phase and timed_host:
        ratio = median(float(row["host_period_ms"]) for row in timed_host) / median(
            float(row["period_ms"]) for row in phase)
        for row in phase:
            duration_keys = ("active_ms", "sleep_ms", "period_ms", "active_energy_mJ_at_40_mW")
            host_scaled.append(dict(row, **{key: float(row[key]) * ratio for key in duration_keys},
                                    host_to_tick_ratio=ratio))

    energy = []
    for dataset, records, fields in (
        ("production_timing_copy", phase, phase_fields),
        ("production_timing_host_scaled", host_scaled, phase_fields + [("host_to_tick_ratio", "ratio")]),
        ("timed_copy_host", timed_host, [("host_period_ms", "ms")]),
        ("restored_production_host", production, [("host_period_ms", "ms")]),
    ):
        for field, unit in fields:
            values = []
            for row in records:
                if field == "sleep_s":
                    values.append(float(row["sleep_ms"]) / 1000)
                elif field == "active_average_mW_at_40_mW":
                    values.append(ACTIVE_MW * float(row["duty_pct"]) / 100)
                elif field == "sleep_fraction":
                    values.append(float(row["sleep_ms"]) / float(row["period_ms"]))
                elif row.get(field):
                    values.append(float(row[field]))
            if values:
                energy.append(dict(dataset=dataset, quantity=field, unit=unit,
                                   cycles=len(values), **stats(values)))
    if energy:
        write(directory / "energy_inputs.csv", energy,
              ["dataset", "quantity", "unit", "cycles", "min", "median", "max"])


def summarize(directory):
    attempts = load(directory / "attempts.csv")
    valid = [row for row in attempts if row["status"] == "valid" and row["action_confirmed"] == "1"]
    summarize_classification(directory, valid)
    summarize_energy(directory)
    if attempts:
        write(directory / "failed_attempts.csv",
              [row for row in attempts if row["status"] != "valid"], list(attempts[0]))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
