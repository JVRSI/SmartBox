"""Run the calibrated controlled windows and measure the production phase boundaries."""
import argparse
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Uart, append_csv, interactive, show
from sleep_test import FLASH, PHASE_FIELDS, observe


def flash(directory, image):
    log = directory / f"flash-{image}.log"
    with log.open("w") as stream:
        process = subprocess.run(FLASH + ["-w", str(directory / "images" / f"{image}.elf"), "-v", "-rst"],
                                 stdout=stream, stderr=subprocess.STDOUT)
    if process.returncode or "Download verified successfully" not in log.read_text():
        raise RuntimeError(f"Flash verification failed. See {log}.")
    show(f"Verified the {image} Release image on the board.")


def timing(port, directory):
    uart = Uart(port, directory / "timed_production_uart")
    records = []
    finishes = []
    tick_hz = None
    start = time.monotonic()
    try:
        while time.monotonic() - start < 105:
            now, wall, line = uart.receive(10)
            if line == "Acquisition successful":
                finishes.append({"acquisition_finished_utc": wall,
                                 "host_monotonic_s": now})
                show(f"Production timing capture: {len(finishes)}/13 acquisitions seen")
            elif line.startswith("ENERGY TICK_HZ "):
                tick_hz = int(line.split()[2])
            elif line == "ENERGY END":
                if len(records) != 12:
                    raise RuntimeError("Expected 12 complete production phase records")
                break
            elif line.startswith("ENERGY "):
                number, active, sleep, period, imu, light = map(int, line.split()[1:])
                if not tick_hz or active + sleep != period:
                    raise RuntimeError(f"Invalid phase trace: {line}")
                records.append(dict(cycle=number, tick_hz=tick_hz, active_ticks=active,
                                    sleep_ticks=sleep, period_ticks=period,
                                    imu_count=imu, light_count=light,
                                    active_ms=active * 1000 / tick_hz, sleep_ms=sleep * 1000 / tick_hz,
                                    period_ms=period * 1000 / tick_hz,
                                    duty_pct=active / period * 100,
                                    active_energy_mJ_at_40_mW=active * 40 / tick_hz))
            elif "failed" in line.lower() or line.startswith("Error:"):
                raise RuntimeError(line)
        else:
            raise TimeoutError("Timed production phase capture did not finish")
    finally:
        uart.close()
        for row in records:
            append_csv(directory / "energy_phase_cycles.csv", list(row), row)
        for previous, current in zip(finishes, finishes[1:]):
            row = dict(current, host_period_ms=(current["host_monotonic_s"] - previous["host_monotonic_s"]) * 1000)
            append_csv(directory / "timed_production_host_periods.csv", list(row), row)
    if any((row["imu_count"], row["light_count"]) != (60, 10) for row in records):
        raise RuntimeError("At least one timed production cycle had an incomplete acquisition.")


def finish_production(port, directory):
    flash(directory, "production")
    show("Checking application cadence on the restored, uninstrumented Release image.")
    rows = observe(port, directory, "production", 8)
    for number, row in enumerate(rows, 1):
        append_csv(directory / "production_cycles.csv", PHASE_FIELDS, dict(row, test=number))
    if len(rows) != 8 or any(row["status"] != "complete" for row in rows):
        raise RuntimeError("Production flash verified, but UART cadence verification was incomplete.")
    (directory / "production_verified").touch()
    show("Production firmware restored and verified. Experiment complete.")


def run(port, directory):
    try:
        if not (directory / "interactive_complete").exists():
            flash(directory, "interactive")
            if not interactive(directory, port):
                show("Controlled series paused. Any completed attempts are on disk.")
                return
            (directory / "interactive_complete").touch()
        input("All 35 windows are recorded. Leave the box closed and stationary, then press Enter "
              "for automatic production timing (about 80 seconds). ")
        flash(directory, "timing")
        timing(port, directory)
    finally:
        finish_production(port, directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.port, args.directory.resolve())
