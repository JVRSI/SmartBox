"""Observe restarts with sensor power-down and the production five-second delay."""
import argparse
from pathlib import Path
import subprocess
import time

from run import HERE, FIELDS, Uart, append_csv, confirm, parse_metrics, show, sound


FLASH = ["STM32_Programmer_CLI", "-c", "port=SWD", "mode=UR", "reset=HWrst", "freq=1000"]
PHASE_FIELDS = FIELDS + ["after_observed_wake", "challenge_phase", "cue_delay_ms",
                        "challenge_motion", "challenge_confirmed"]


def flash(image, directory):
    log_file = directory / f"flash-{image}.log"
    with log_file.open("w") as log:
        result = subprocess.run(FLASH + ["-w", str(HERE / "images" / f"{image}.elf"), "-v", "-rst"],
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode or "Download verified successfully" not in log_file.read_text():
        raise RuntimeError(f"Flash or verification failed. See {log_file}.")
    show(f"Verified {image} image on the board.")


def ms(end, start):
    return round((end - start) * 1000, 3)


def stop(uart):
    show("■ STOP MOVING")
    uart.log(cue="stop")
    sound("Tink")


def observe(port, directory, test_name, count, phase=None):
    traces = directory / test_name
    uart = Uart(port, traces)
    collected = []
    row = {}
    start = None
    sleep_start = None
    after_wake = False
    armed = False
    event_row = False
    finished = None
    cue_due = None
    stop_due = None
    try:
        while len(collected) < count:
            due = min((value for value in (cue_due, stop_due) if value is not None), default=None)
            try:
                now, wall, line = uart.receive(8 if due is None else max(0.001, due - time.monotonic()))
            except TimeoutError:
                if due == cue_due and cue_due is not None:
                    uart.log(cue=phase)
                    show("▶ MOVE NOW (SENSORS ASLEEP)")
                    sound("Glass")
                    stop_due = due + 0.65
                    cue_due = None
                    continue
                if due == stop_due and stop_due is not None:
                    stop(uart)
                    stop_due = None
                    continue
                raise
            if line == "VAL START":
                if row:
                    row["host_period_ms"] = ms(now, start)
                    if phase is None or event_row:
                        collected.append(row)
                if len(collected) >= count:
                    break
                row = dict(scenario=test_name, session_start_utc=wall,
                           after_observed_wake=int(after_wake), status="incomplete")
                start = now
                event_row = armed
                armed = False
                if event_row:
                    row["challenge_phase"] = phase
                    row["cue_delay_ms"] = 1200 if phase == "sleep" else 0
                if event_row and phase == "acquisition":
                    uart.log(cue=phase)
                    show("▶ MOVE NOW (ACQUISITION)")
                    sound("Glass")
                    stop_due = now + 0.65
                after_wake = False
            elif line.startswith("VAL FINISH ") and row:
                imu, light, duration, status = map(int, line.split()[2:])
                row.update(session_finish_utc=wall, imu_count=imu, light_count=light,
                           acquisition_ms=duration, host_acquisition_ms=ms(now, start))
                if (imu, light, status) == (60, 10, 0):
                    row["status"] = "complete"
            elif line == "VAL SLEEP":
                sleep_start = now
                if phase and not event_row and not armed:
                    armed = True
                    if phase == "sleep":
                        cue_due = now + 1.2
            elif line.startswith("VAL WAKE "):
                after_wake = True
                if row and sleep_start is not None:
                    row.update(sleep_ms=int(line.split()[2]), host_sleep_ms=ms(now, sleep_start))
            elif line == "Acquisition successful" and test_name == "production":
                if row:
                    row["host_period_ms"] = ms(now, finished)
                    collected.append(row)
                row = dict(scenario=test_name, session_finish_utc=wall, status="complete")
                finished = now
            elif line == "Acquisition incomplete" and test_name == "production":
                if row:
                    row["host_period_ms"] = ms(now, finished)
                    collected.append(row)
                row = dict(scenario=test_name, session_finish_utc=wall, status="incomplete")
                finished = now
            elif "failed" in line.lower() or line.startswith("Error:"):
                row.update(scenario=test_name, status="firmware_error", operator_note=line)
                break
            elif row:
                parse_metrics(line, row)
    except (TimeoutError, OSError, ValueError) as error:
        row.update(scenario=test_name, status="uart_failure", operator_note=str(error))
    finally:
        if row and len(collected) < count:
            collected.append(row)
        uart.close()
    return collected


def exercise(port, directory):
    path = directory / "sleep_cycles.csv"
    input("\nSleep/restart test. Close the lid, set the box down and press Enter when ready. "
          "Leave it still for about 40 seconds while the board cycles. ")
    baseline = observe(port, directory, "sleep_baseline", 6)
    for index, row in enumerate(baseline, 1):
        row["test"] = index
        append_csv(path, PHASE_FIELDS, row)
    show(f"Logged {len(baseline)} baseline cycles.")
    for phase in ("sleep", "acquisition"):
        attempt = 0
        while True:
            attempt += 1
            input(f"\n{phase.title()} challenge. Keep the box CLOSED. Press Enter when ready, "
                  "then KEEP STILL until the bright chime. At the chime, gently sway the box "
                  "without tapping until the short stop tick, then hold it still. ")
            rows = observe(port, directory, f"{phase}_challenge_{attempt:02d}", 1, phase)
            confirmed = confirm("Did you briefly sway only between the chime and the stop tick, "
                                "with the lid closed and no taps? [y/n] ")
            for row in rows:
                row["test"] = attempt
                row["challenge_confirmed"] = int(confirmed)
                if confirmed and "challenge_phase" in row:
                    row.update(challenge_motion=1, gt_open=0, gt_motion=int(phase == "acquisition"), gt_impact=0)
                if not confirmed:
                    row["operator_note"] = input("Describe what occurred and when: ")
                append_csv(path, PHASE_FIELDS, row)
            if not any(row["status"] == "complete" and "challenge_phase" in row for row in rows):
                show("The phase comparison is incomplete. See the sleep UART log.")
                break
            if confirmed:
                break
            show("Attempt retained. Repeat the same challenge.")


def run(port, directory):
    try:
        flash("sleep", directory)
        exercise(port, directory)
    finally:
        flash("production", directory)
        show("Checking repeated acquisitions on the restored production image.")
        for number, row in enumerate(observe(port, directory, "production", 3), start=1):
            row["test"] = number
            append_csv(directory / "production_cycles.csv", PHASE_FIELDS, row)
        (directory / "production_restored").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.port, args.directory)
