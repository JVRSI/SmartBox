"""Interactive SmartBox experiment. Run this in a visible macOS terminal."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import select
import subprocess
import termios
import time
import tty

HERE = Path(__file__).resolve().parent
SOUNDS = Path("/System/Library/Sounds")
SCENARIOS = [
    ("closed_stationary", 0, 0, 0),
    ("open_stationary", 1, 0, 0),
    ("closed_movement", 0, 1, 0),
    ("open_movement", 1, 1, 0),
    ("closed_impact", 0, 1, 1),
    ("open_impact", 1, 1, 1),
    ("subtle_movement", 0, 1, 0),
]
FIELDS = (
    "test scenario scenario_valid_number attempted_utc gt_open gt_motion gt_impact "
    "action_confirmed operator_note status imu_count light_count detected_open "
    "a_motion a_impact b_motion b_impact peak_mg a_peak_mg b_peak_mg max_block_rms_mg "
    "a_cycles b_cycles acquisition_ms session_start_utc session_finish_utc "
    "host_acquisition_ms sleep_ms host_sleep_ms period_ms host_period_ms"
).split()
METRICS = [
    (r"Box: (OPEN|CLOSED)", ("detected_open",)),
    (r"A: Motion=(\d), Impact=(\d), Peak=(\d+) mg", ("a_motion", "a_impact", "a_peak_mg")),
    (r"B: Motion=(\d), Impact=(\d), Peak=(\d+) mg", ("b_motion", "b_impact", "b_peak_mg")),
    (r"B: RMS=(\d+) mg", ("max_block_rms_mg",)),
    (r"A: (\d+) cycles", ("a_cycles",)),
    (r"B: (\d+) cycles", ("b_cycles",)),
]


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def append_csv(path, fields, row):
    new = not path.exists()
    with path.open("a", newline="") as out:
        writer = csv.DictWriter(out, fields)
        if new:
            writer.writeheader()
        writer.writerow(row)
        out.flush()
        os.fsync(out.fileno())


class Uart:
    def __init__(self, port, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        attributes = termios.tcgetattr(self.fd)
        attributes[4:6] = [termios.B115200, termios.B115200]
        termios.tcsetattr(self.fd, termios.TCSANOW, attributes)
        self.raw = (directory / "uart.raw").open("ab", buffering=0)
        self.timed = (directory / "uart.jsonl").open("a", buffering=1)
        self.pending = b""
        self.lines = []

    def close(self):
        os.close(self.fd)
        self.raw.close()
        self.timed.close()

    def log(self, **event):
        self.timed.write(json.dumps({"utc": utc(), "monotonic_s": time.monotonic(), **event}) + "\n")

    def send(self, byte):
        os.write(self.fd, byte)
        self.log(tx=byte.decode())

    def receive(self, timeout):
        deadline = time.monotonic() + timeout
        while not self.lines:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.fd], [], [], remaining)[0]:
                raise TimeoutError("UART read timed out")
            chunk = os.read(self.fd, 4096)
            if not chunk:
                raise OSError("UART closed")
            self.raw.write(chunk)
            now, wall = time.monotonic(), utc()
            fragments = (self.pending + chunk).split(b"\n")
            self.pending = fragments.pop()
            for fragment in fragments:
                line = fragment.decode("ascii", errors="replace").rstrip("\r")
                self.lines.append((now, wall, line))
                self.timed.write(json.dumps({"utc": wall, "monotonic_s": now, "rx": line}) + "\n")
        return self.lines.pop(0)


def show(message):
    print(message, flush=True)


def sound(name):
    return subprocess.Popen(["afplay", str(SOUNDS / f"{name}.aiff")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def countdown():
    for number in ("3", "2", "1"):
        show(number)
        target = time.monotonic() + 1
        voice = subprocess.Popen(["afplay", str(HERE / "countdown" / f"{number}.aiff")],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(max(0, target - time.monotonic()))
        voice.poll()


def acquire(uart, row):
    uart.send(b"?")
    if uart.receive(1)[2] != "VAL READY":
        raise ValueError("Unexpected UART response. Check the firmware and session log.")
    countdown()
    uart.send(b"g")
    deadline = time.monotonic() + 5
    start = None
    start_sound = None
    finished_sound = None
    try:
        while True:
            now, wall, line = uart.receive(max(0.01, deadline - time.monotonic()))
            if line == "VAL START":
                start = now
                row["session_start_utc"] = wall
                show("▶ ACQUISITION STARTED")
                start_sound = sound("Glass")
            elif line.startswith("VAL FINISH "):
                row["session_finish_utc"] = wall
                if start_sound and start_sound.poll() is None:
                    start_sound.terminate()
                show("■ ACQUISITION FINISHED")
                finished_sound = sound("Tink")
                imu, light, duration, status = map(int, line.split()[2:])
                row.update(imu_count=imu, light_count=light, acquisition_ms=duration,
                           host_acquisition_ms=round((now - start) * 1000, 3))
                if status or (imu, light) != (60, 10):
                    return "incomplete"
            else:
                parse_metrics(line, row)
                if "b_cycles" in row:
                    required = ("session_finish_utc", "detected_open", "a_cycles", "max_block_rms_mg",
                                "a_motion", "a_impact", "b_motion", "b_impact", "peak_mg")
                    return "complete" if all(key in row for key in required) else "missing_telemetry"
    finally:
        if start_sound and start_sound.poll() is None:
            start_sound.terminate()
        if finished_sound:
            finished_sound.wait()


def parse_metrics(line, row):
    for pattern, keys in METRICS:
        match = re.fullmatch(pattern, line)
        if match:
            for key, value in zip(keys, match.groups()):
                row[key] = (int(value == "OPEN") if key == "detected_open" else int(value))
    if "a_peak_mg" in row and "b_peak_mg" in row and row["a_peak_mg"] == row["b_peak_mg"]:
        row["peak_mg"] = row["a_peak_mg"]


def confirm(prompt):
    while True:
        response = input(prompt).strip().lower()
        if response in ("y", "n"):
            return response == "y"
        show("Enter y or n.")


def actual(prompt):
    while True:
        response = input(prompt).strip().lower()
        if response in ("y", "n", "?"):
            return {"y": 1, "n": 0, "?": ""}[response]
        show("Enter y, n, or ? for uncertain.")


def instructions(scenario, opened, motion, impact):
    show("Open the lid fully now." if opened else "Close the lid fully now.")
    if impact:
        show("Set the box down. At the bright start chime, give the side ONE gentle fingertip tap. "
             "Leave it still otherwise. The tap counts as both motion and impact.")
    elif scenario == "subtle_movement":
        show("At the bright start chime, make one very small, brief nudge of the box "
             "without tapping. Keep it still afterward.")
    elif motion:
        show("Hold the box still. At the bright start chime, gently sway the whole box continuously "
             "until the finish chime. Keep the lid fixed and avoid knocks.")
    else:
        show("Set the box on a stable surface. Keep it untouched before and throughout acquisition.")
    show("Keep that lid position from the countdown through the finish cue. "
         "The bright chime marks START and the short tick marks FINISH.")


def interactive(directory, port):
    path = directory / "attempts.csv"
    with path.open(newline="") if path.exists() else open(os.devnull) as prior:
        rows = list(csv.DictReader(prior))
    test = max((int(row["test"]) for row in rows), default=0)
    for scenario, opened, motion, impact in SCENARIOS:
        valid = sum(row["scenario"] == scenario and row["status"] == "valid" for row in rows)
        while valid < 5:
            show(f"\n{scenario.replace('_', ' ').title()} — valid window {valid + 1} of 5")
            instructions(scenario, opened, motion, impact)
            response = input("Press Enter when ready, or type q to pause: ").strip().lower()
            if response == "q":
                return False
            if response:
                continue
            test += 1
            row = dict(test=test, scenario=scenario, scenario_valid_number=valid + 1, attempted_utc=utc())
            status = "interrupted"
            try:
                uart = Uart(port, directory / f"attempt-{test:03d}")
                try:
                    status = acquire(uart, row)
                finally:
                    uart.close()
                confirmed = confirm("Did you perform the intended condition during the window? [y/n] ")
                row["action_confirmed"] = int(confirmed)
                if confirmed:
                    row.update(gt_open=opened, gt_motion=motion, gt_impact=impact)
                else:
                    row.update(gt_open=actual("Was the lid open throughout? [y/n/?] "),
                               gt_motion=actual("Was there physical motion? [y/n/?] "),
                               gt_impact=actual("Was there an impact? [y/n/?] "))
                    row["operator_note"] = input("Describe what happened, including before/after the cue: ")
                if confirmed and status == "complete":
                    status = "valid"
                    valid += 1
                elif status == "complete":
                    status = "action_unconfirmed"
            except (TimeoutError, OSError, ValueError) as error:
                status = "uart_failure"
                row["operator_note"] = str(error)
                show(str(error))
                return False
            finally:
                row["status"] = status
                append_csv(path, FIELDS, row)
                show(f"Attempt {test} recorded as {status}.")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if interactive(args.directory, args.port):
        (args.directory / "interactive_complete").touch()
        show("All 35 valid windows recorded. The sleep and restart check comes next.")
        raise SystemExit(0)
    show("Session paused. Logged attempts can be resumed.")
    raise SystemExit(2)
