"""Capture the short stationary crossover and five independent USB power cycles."""
import csv
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Uart, append_csv, confirm, show
from sleep_test import FLASH, PHASE_FIELDS, observe

FRAME_FIELDS = ("frame sleep_ticks imu_count light_count decisions elapsed_ms peak_ng rms_ng temp_raw "
                "odr_off odr_on readback_ok").split()
REGISTER_FIELDS = ("int1_ctrl ctrl1 ctrl3 ctrl4 ctrl8 ctrl9 status offset_z offset_y offset_x").split()


def flash(image, log):
    with log.open("w") as stream:
        result = subprocess.run(FLASH + ["-w", str(image), "-v", "-rst"], stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode or "Download verified successfully" not in log.read_text():
        raise RuntimeError(f"Flash verification failed. See {log}")


def write(path, rows):
    if rows:
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def collect(port, folder, expected, request=False):
    uart = Uart(port, folder)
    frames, xyz, registers = [], [], []
    completed = 0
    started = False
    try:
        if request:
            for _ in range(12):
                uart.send(b"r")
                try:
                    while True:
                        _, _, line = uart.receive(.5)
                        if line.startswith("DIAG BEGIN "):
                            started = True
                            break
                        if "failed" in line.lower() or line.startswith("Error:"):
                            raise RuntimeError(line)
                except TimeoutError:
                    continue
                break
            if not started:
                raise RuntimeError("Cold-start frame did not respond to the UART request")
        while True:
            _, _, line = uart.receive(9)
            words = line.split()
            if line.startswith("DIAG FRAME "):
                frames.append(dict(zip(FRAME_FIELDS, map(int, words[2:]), strict=True)))
            elif line.startswith("DIAG XYZ "):
                xyz.append(dict(zip(("frame", "sample", "ms_after_enable", "x", "y", "z"),
                                    map(int, words[2:]), strict=True)))
            elif line.startswith("DIAG REG "):
                registers.append(dict(zip(("frame", *REGISTER_FIELDS), map(int, words[2:]), strict=True)))
            elif line == "DIAG END":
                break
            elif line == "Acquisition successful" and not request:
                completed += 1
                if completed in (1, 6, 11, 16, 21):
                    show(f"Crossover: {completed - 1}/20 post-wake windows finished. Keep the box untouched.")
            elif line == "Acquisition incomplete" or "failed" in line.lower() or line.startswith("Error:"):
                raise RuntimeError(line)
    finally:
        uart.close()
        write(folder / "windows.csv", frames)
        write(folder / "samples.csv", xyz)
        write(folder / "registers.csv", registers)
    if len(frames) != expected or len(registers) != expected:
        raise RuntimeError(f"Expected {expected} complete diagnostic frames, received {len(frames)}")
    for row in frames:
        if (row["imu_count"], row["light_count"], row["readback_ok"]) != (60, 10, 1):
            raise RuntimeError(f"Incomplete acquisition or register readback: {row}")
        if [point["sample"] for point in xyz if point["frame"] == row["frame"]] != list(range(1, 61)):
            raise RuntimeError(f"Missing sample indices: {row}")


def serial_ports():
    return {str(path) for path in Path("/dev").glob("cu.usbmodem*")}


def usb_transition(previous):
    deadline = time.monotonic() + 120
    while previous in serial_ports():
        if time.monotonic() > deadline:
            raise TimeoutError("USB serial device did not disconnect")
        time.sleep(.1)
    disappeared = time.monotonic()
    while not (ports := serial_ports()):
        if time.monotonic() > deadline:
            raise TimeoutError("USB serial device did not reconnect")
        time.sleep(.1)
    if previous in ports:
        return previous, time.monotonic() - disappeared
    if len(ports) != 1:
        raise RuntimeError(f"Cannot identify reconnected ST-LINK serial port: {sorted(ports)}")
    return next(iter(ports)), time.monotonic() - disappeared


def run(port, directory):
    input("Close the box and place it in a stable position. Place slack in the USB cable now. "
          "Press Enter when ready and leave the box completely untouched until the experiment ends. ")
    images = directory / "images"
    try:
        flash(images / "crossover.elf", directory / "flash-crossover.log")
        collect(port, directory / "crossover", 21)
        flash(images / "cold.elf", directory / "flash-cold.log")
        show("\nFive cold starts next. Disconnect power at the computer or supply end so the box does not move.")
        for trial in range(1, 6):
            show(f"Cold start {trial}/5. Unplug the STM32 USB cable now, wait at least three seconds, "
                 "then reconnect it. If the sensors have separate power, disconnect and reconnect that supply too.")
            port, absent_seconds = usb_transition(port)
            folder = directory / f"cold-{trial}"
            folder.mkdir(exist_ok=True)
            (folder / "usb_power_cycle.json").write_text(json.dumps({"usb_absent_s": absent_seconds}) + "\n")
            collect(port, folder, 1, request=True)
            show(f"Cold start {trial}/5 captured.")
        confirmed = confirm("Did the box stay closed, untouched and in the same orientation throughout? [y/n] ")
        power = confirm("Were the STM32, shield and sensors unpowered during all five USB disconnects? [y/n] ")
        (directory / "operator_confirmation.json").write_text(json.dumps({
            "closed_stationary_same_orientation": confirmed, "all_five_true_power_cycles": power
        }) + "\n")
    finally:
        flash(images / "production.elf", directory / "restore-production.log")
        show("4,000-tick production Release image restored and flash-verified. Checking three live cycles.")
        rows = observe(port, directory, "production", 3)
        for number, row in enumerate(rows, start=1):
            append_csv(directory / "production_cycles.csv", PHASE_FIELDS, dict(row, test=number))
        if len(rows) != 3 or any(row["status"] != "complete" for row in rows):
            raise RuntimeError("Restored firmware flashed, but UART verification was incomplete")
        periods = [float(row["host_period_ms"]) for row in rows]
        if abs(median(periods)-4992) > 100:
            raise RuntimeError("Restored cycle period does not match the 4,000-tick production image")
        (directory / "production_verified.json").write_text(json.dumps({
            "sleep_ticks": 4000, "cycles": len(rows), "host_period_ms_median": median(periods)
        }) + "\n")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]).resolve())
