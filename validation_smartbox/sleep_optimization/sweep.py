"""Capture the four stationary timing runs, preserving raw UART."""
import csv
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build import DURATIONS, WINDOWS
from run import Uart, confirm, show
from sleep_test import FLASH

PHASES = ("cycle active_ticks sleep_ticks period_ticks tickless_calls stepped_ticks "
          "sleep_imu_irqs imu_count light_count decisions imu_odr_off imu_odr_on").split()


def write(path, rows):
    if rows:
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def flash(image, log):
    with log.open("w") as stream:
        process = subprocess.run(FLASH + ["-w", str(image), "-v", "-rst"], stdout=stream, stderr=subprocess.STDOUT)
    if process.returncode or "Download verified successfully" not in log.read_text():
        raise RuntimeError(f"Flash verification failed. See {log}.")


def capture(port, folder, expected):
    uart = Uart(port, folder)
    records, finishes = [], []
    tick_hz = None
    acquisitions = 0
    try:
        while True:
            time, utc, line = uart.receive(12)
            if line in ("Acquisition successful", "Acquisition incomplete"):
                acquisitions += 1
                finishes.append(dict(acquisition=acquisitions, host_monotonic_s=time,
                                     host_utc=utc, complete=int(line == "Acquisition successful")))
                if acquisitions in (1, 6, 11, 16, 21):
                    show(f"{expected} ticks: {max(0, acquisitions - 1)}/{WINDOWS} post-wake acquisitions observed")
            elif line.startswith("SOPT HEADER "):
                _, _, ticks, tick_hz = line.split()
                tick_hz = int(tick_hz)
                if int(ticks) != expected:
                    raise RuntimeError(f"Wrong firmware duration: {line}")
            elif line == "SOPT END":
                if len(records) != WINDOWS:
                    raise RuntimeError(f"Expected {WINDOWS} timed records, got {len(records)}")
                break
            elif "failed" in line.lower() or line.startswith("Error:"):
                raise RuntimeError(line)
            elif line.startswith("SOPT "):
                row = dict(zip(PHASES, map(int, line.split()[1:]), strict=True))
                row.update(tick_hz=tick_hz, configured_sleep_ticks=expected)
                records.append(row)
    finally:
        uart.close()
        write(folder / "firmware_ticks.csv", records)
        write(folder / "host_acquisitions.csv", finishes)
    if not tick_hz or len(finishes) < WINDOWS:
        raise RuntimeError(f"Missing timing reference at {expected} ticks")
    if any(row["active_ticks"] + row["sleep_ticks"] != row["period_ticks"] for row in records):
        raise RuntimeError(f"Invalid phase boundaries at {expected} ticks")
    periods = [(b["host_monotonic_s"] - a["host_monotonic_s"]) for a, b in zip(finishes, finishes[1:])]
    clock_ratio = median(periods) / (median(row["period_ticks"] for row in records) / tick_hz)
    for row in records:
        active = row["active_ticks"] / tick_hz * clock_ratio
        sleep = row["sleep_ticks"] / tick_hz * clock_ratio
        period = active + sleep
        energy = active * 40 + sleep * .015
        row.update(active_s=active, sleep_s=sleep, period_s=period, host_to_rtos_ratio=clock_ratio,
                   a_motion=int(bool(row["decisions"] & 1)), b_motion=int(bool(row["decisions"] & 2)),
                   a_impact=int(bool(row["decisions"] & 4)), b_impact=int(bool(row["decisions"] & 8)),
                   open=int(bool(row["decisions"] & 16)), active_energy_mJ=active * 40,
                   sleep_energy_mJ=sleep * .015, total_energy_mJ=energy,
                   duty_pct=active / period * 100, average_power_mW=energy / period)
    write(folder / "cycles.csv", records)
    show(f"{expected} ticks: recorded {len(records)} timed post-wake cycles.")


def run(port, directory):
    input("Close the box and set it upright on a stable surface. Press Enter when it has settled. "
          "Leave it untouched for all four configurations (about seven minutes). ")
    try:
        for ticks in DURATIONS:
            folder = directory / f"sleep-{ticks}"
            folder.mkdir(exist_ok=True)
            image = directory / "images" / f"measure-{ticks}.elf"
            flash(image, folder / "flash.log")
            show(f"Starting {ticks}-tick stationary Release run.")
            capture(port, folder, ticks)
        (directory / "sweep_complete").touch()
    finally:
        flash(directory / "images/baseline-production.elf", directory / "restore-baseline.log")
        show("Original 5,000-tick production Release restored and flash-verified pending your selection.")
    stationary = confirm("Was the box closed and untouched for all four runs? [y/n] ")
    (directory / "operator_confirmation.json").write_text(json.dumps({"closed_stationary": stationary}) + "\n")
    show("Sweep complete. Return to chat to review and select a duration.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]).resolve())
