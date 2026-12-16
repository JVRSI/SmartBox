"""Summarize the stationary sleep sweep and its energy model."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

from build import DURATIONS, WINDOWS
from sweep import write


def summarize(directory):
    confirmation = directory / "operator_confirmation.json"
    confirmed = confirmation.exists() and json.loads(confirmation.read_text())["closed_stationary"] is True
    output = []
    for ticks in DURATIONS:
        path = directory / f"sleep-{ticks}" / "cycles.csv"
        if not path.exists():
            continue
        with path.open(newline="") as stream:
            cycles = list(csv.DictReader(stream))
        if len(cycles) != WINDOWS:
            raise ValueError(f"Expected {WINDOWS} cycles at {ticks} ticks")
        row = dict(sleep_ticks=ticks, cycles=len(cycles), operator_confirmed_stationary=int(confirmed),
                   complete=sum((r["imu_count"], r["light_count"]) == ("60", "10") for r in cycles),
                   a_motion_flags=sum(int(r["a_motion"]) for r in cycles),
                   b_motion_flags=sum(int(r["b_motion"]) for r in cycles),
                   a_impact_flags=sum(int(r["a_impact"]) for r in cycles),
                   b_impact_flags=sum(int(r["b_impact"]) for r in cycles),
                   imu_off_and_restarted=sum((int(r["imu_odr_off"]) & 0x0f, int(r["imu_odr_on"]) & 0x0f) == (0, 5)
                                             for r in cycles),
                   tickless_cycles=sum(int(r["tickless_calls"]) > 0 and int(r["stepped_ticks"]) > 0 for r in cycles),
                   sleep_imu_irqs=sum(int(r["sleep_imu_irqs"]) for r in cycles),
                   min_tickless_stepped_pct=min(int(r["stepped_ticks"]) / int(r["sleep_ticks"]) * 100
                                                 for r in cycles))
        for field in ("active_s", "sleep_s", "period_s", "active_energy_mJ",
                      "sleep_energy_mJ", "total_energy_mJ", "duty_pct", "average_power_mW"):
            values = [float(r[field]) for r in cycles]
            row.update({f"{field}_min": min(values), f"{field}_median": median(values), f"{field}_max": max(values)})
        output.append(row)
    write(directory / "comparison.csv", output)
    if output:
        for row in output:
            print(f"{row['sleep_ticks']} ticks, {row['complete']}/{row['cycles']} complete, "
                  f"motion A/B {row['a_motion_flags']}/{row['b_motion_flags']}, "
                  f"impact A/B {row['a_impact_flags']}/{row['b_impact_flags']}, "
                  f"active {row['active_s_median']:.4f} s, sleep {row['sleep_s_median']:.4f} s, "
                  f"period {row['period_s_median']:.4f} s, "
                  f"energy {row['total_energy_mJ_median']:.3f} mJ, "
                  f"average {row['average_power_mW_median']:.3f} mW")


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
