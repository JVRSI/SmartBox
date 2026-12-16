"""Record Release IMU traces and independently confirmed physical controls."""
import argparse
from pathlib import Path
import math
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Uart, append_csv, confirm, parse_metrics, show, sound
from sleep_test import FLASH, PHASE_FIELDS, observe

SAMPLE_FIELDS = "window sample ms_from_start x_counts y_counts z_counts magnitude_mg deviation_mg".split()
WINDOW_FIELDS = ("window scenario after_wake sleep_ms imu_count light_count detected_open a_motion a_impact "
                 "b_motion b_impact peak_mg a_peak_mg b_peak_mg max_block_rms_mg a_cycles b_cycles "
                 "acquisition_ms action_confirmed start_utc start_since_wake_ms offset_step").split()


def flash(image, directory, name):
    path = directory / f"flash-{name}.log"
    with path.open("w") as log:
        result = subprocess.run(FLASH + ["-w", str(image), "-v", "-rst"], stdout=log, stderr=subprocess.STDOUT)
    if result.returncode or "Download verified successfully" not in path.read_text():
        raise RuntimeError(f"Flash failed. See {path}")


def record(port, directory, scenario, amount, require_wake=False, interactive=False):
    directory.mkdir(parents=True, exist_ok=True)
    uart = Uart(port, directory)
    window = {}
    last_wake = None
    sleep_ms = None
    offset_step = None
    accepted = 0
    samples = []
    saved = []
    playing = None
    try:
        # Discard serial traffic buffered before opening; synchronize on the next complete marker.
        try:
            while True:
                uart.receive(.05)
        except TimeoutError:
            pass
        while accepted < amount:
            now, wall, line = uart.receive(10)
            if line.startswith("OFFSET STEP "):
                offset_step = int(line.split()[2])
            elif line.startswith("VAL WAKE "):
                last_wake = now
                sleep_ms = int(line.split()[2])
            elif line == "VAL START":
                window = dict(window=len(saved) + 1, scenario=scenario, start_utc=wall,
                              after_wake=int(last_wake is not None))
                if last_wake is not None:
                    window.update(sleep_ms=sleep_ms, start_since_wake_ms=round((now-last_wake)*1000, 3))
                if offset_step is not None:
                    window["offset_step"] = offset_step
                samples = []
                if interactive and last_wake is not None:
                    show("▶ START — perform the action now")
                    playing = sound("Glass")
                last_wake = None
            elif line.startswith("VAL FINISH ") and window:
                imu, light, duration, status = map(int, line.split()[2:])
                window.update(imu_count=imu, light_count=light, acquisition_ms=duration)
                if interactive and window["after_wake"]:
                    if playing and playing.poll() is None:
                        playing.terminate()
                    show("■ FINISH — stop")
                    sound("Tink")
                if status:
                    show(f"Acquisition status {status}")
            elif line == "XYZ END" and window:
                if interactive and window["after_wake"]:
                    window["action_confirmed"] = int(confirm("Was the intended action performed entirely inside the window? [y/n] "))
                for sample in samples:
                    append_csv(directory / "samples.csv", SAMPLE_FIELDS, sample)
                append_csv(directory / "windows.csv", WINDOW_FIELDS, window)
                saved.append(window)
                if (not require_wake or window["after_wake"]) and len(samples) == 60 and window.get("light_count") == 10 and window.get("action_confirmed", 1):
                    accepted += 1
                    show(f"{scenario}: {accepted}/{amount} captured")
                if interactive and window["after_wake"]:
                    break
            elif line.startswith("XYZ ") and window:
                index, tick, x, y, z = map(int, line.split()[1:])
                magnitude = 1000 * math.sqrt(x*x + y*y + z*z) / 8192
                samples.append(dict(window=window["window"], sample=index+1, ms_from_start=tick,
                                    x_counts=x, y_counts=y, z_counts=z,
                                    magnitude_mg=round(magnitude, 4), deviation_mg=round(abs(magnitude-1000), 4)))
            elif ("failed" in line.lower() or line.startswith("Error:")) and not line.startswith("XYZ"):
                raise RuntimeError(line)
            elif window:
                parse_metrics(line, window)
    finally:
        uart.close()
    return accepted


def baseline(port, directory):
    input("Close the box, set it on a stable surface and press Enter. Leave it untouched for the entire comparison (about 90 seconds). ")
    for mode, count, require_wake in (("before", 3, True), ("continuous", 3, False), ("settling", 8, False)):
        flash(HERE / "images" / f"{mode}.elf", directory, mode)
        record(port, directory / mode, mode, count, require_wake=require_wake)
    confirmed = confirm("Did the box stay closed and untouched throughout the comparison? [y/n] ")
    (directory / "baseline_confirmation.txt").write_text(f"Stationary throughout: {confirmed}\n")


def calibration(port, directory):
    flash(HERE / "images/mask-only.elf", directory, "mask-only")
    show("Six-face calibration. Keep the lid closed and keep the cable slack. "
         "Rest the box securely on each named face and press Enter once it is still.")
    faces = ("bottom", "top", "front", "back", "left", "right")
    for face in faces:
        attempt = 0
        while True:
            attempt += 1
            input(f"Rest the box on its {face} face, then press Enter: ")
            stage = directory / f"pose-{face}-{attempt:02d}"
            record(port, stage, face, 1, require_wake=True)
            if confirm("Did the box stay still on that face until capture finished? [y/n] "):
                (stage / "confirmed").touch()
                break
    (directory / "calibration_complete").touch()
    show("Calibration capture complete. Return the box to its usual upright position.")


def fixed(port, directory):
    input("Leave the closed box untouched and press Enter. The first capture checks the "
          "earliest masked samples. Then the diagnostic runs ten normal post-wake windows. ")
    flash(HERE / "images/fixed_settling.elf", directory, "fixed-first-drdy")
    record(port, directory / "fixed_first_drdy", "fixed_first_drdy", 1, require_wake=True)
    flash(HERE / "images/fixed.elf", directory, "fixed-trace")
    record(port, directory / "fixed_stationary", "fixed_stationary", 10, require_wake=True)
    confirmed = confirm("Did the box stay closed and untouched throughout the stationary captures? [y/n] ")
    (directory / "fixed_confirmation.txt").write_text(f"Stationary throughout: {confirmed}\n")


def controls(port, directory):
    for scenario in ("movement", "impact"):
        completed = 0
        trial = 0
        while completed < 3:
            trial += 1
            show(f"Closed-box {scenario}, window {completed+1}/3.")
            if scenario == "movement":
                show("Hold still until the start chime. Then gently sway the box until the finish tick.")
            else:
                show("Keep the box still. Give its side one gentle fingertip tap just after the start chime.")
            input("Press Enter when ready, then wait for the next wake and start chime. ")
            completed += record(port, directory / f"{scenario}-{trial:02d}", scenario, 1,
                                require_wake=True, interactive=True)


def sustained(port, directory):
    flash(HERE / "images/fixed.elf", directory, "fixed-trace")
    completed = trial = 0
    while completed < 2:
        trial += 1
        show("Hold the closed box securely and still, with the board stable and cables slack. "
             "At the start chime gently raise and lower it continuously until the finish tick. "
             "Do not touch the table or knock the box.")
        input(f"Sustained movement {completed + 1}/2. Press Enter when ready: ")
        completed += record(port, directory / f"sustained-{trial:02d}", "sustained", 1,
                            require_wake=True, interactive=True)


def check_production(port, directory):
    flash(HERE.parents[1] / "build/Release/SmartBox.elf", directory, "fixed-production")
    show("Production Release firmware flashed and verified. Reading three more production windows.")
    for index, row in enumerate(observe(port, directory, "production", 3), start=1):
        row["test"] = index
        append_csv(directory / "production_cycles.csv", PHASE_FIELDS, row)
    (directory / "production_verified").touch()
    show("Hardware session complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("baseline", "calibration", "probe", "fixed", "sustained"))
    parser.add_argument("port")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.phase == "baseline":
        baseline(args.port, args.directory)
    elif args.phase == "calibration":
        calibration(args.port, args.directory)
    elif args.phase == "probe":
        input("Keep the board supported and still in its current position. Press Enter when ready. "
              "Leave it untouched while the five offset settings are compared. ")
        flash(HERE / "images/offset_probe.elf", args.directory, "offset-probe")
        record(args.port, args.directory / "offset_probe", "offset_probe", 5, require_wake=True)
        confirmed = confirm("Did the board stay untouched through all five offset settings? [y/n] ")
        (args.directory / "offset_probe_confirmation.txt").write_text(f"Stationary throughout: {confirmed}\n")
    else:
        try:
            if args.phase == "fixed":
                fixed(args.port, args.directory)
                controls(args.port, args.directory)
            else:
                sustained(args.port, args.directory)
        finally:
            check_production(args.port, args.directory)
