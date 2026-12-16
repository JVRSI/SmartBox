"""Guide and record independent post-wake threshold validation."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Uart, append_csv, confirm, show, sound
from sleep_test import FLASH, PHASE_FIELDS, observe

METRICS = ("detected_open new_a_motion new_b_motion a_impact b_impact old_a_motion old_b_motion "
           "a_cycles b_cycles peak_nanog max_rms_nanog").split()
FIELDS = ("attempt window scenario orientation intended_open intended_motion intended_impact gt_open gt_motion "
          "gt_impact action_confirmed status start_utc finish_utc sleep_ticks host_sleep_ms host_wake_to_start_ms "
          "imu_count light_count acquisition_ms acquisition_status a_time_us b_time_us "
          "a_energy_uJ_at_40_mW b_energy_uJ_at_40_mW").split() + METRICS
ORIENTATIONS = (
    ("upright", "Place the closed box upright on its usual base."),
    ("front_raised", "Support the front edge slightly higher than the back and let the board settle."),
    ("back_raised", "Support the back edge slightly higher than the front and let the board settle."),
    ("left_raised", "Support the left edge slightly higher than the right and let the board settle."),
)


def flash(directory, image):
    log = directory / f"flash-{image}.log"
    with log.open("w") as stream:
        result = subprocess.run(FLASH + ["-w", str(directory / "images" / f"{image}.elf"), "-v", "-rst"],
                                stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode or "Download verified successfully" not in log.read_text():
        raise RuntimeError(f"Flash verification failed. See {log}.")


def capture(port, folder, count, actions):
    uart = Uart(port, folder)
    windows = []
    samples = []
    row = None
    xyz = []
    sleep_start = None
    wake = None
    start_sound = None
    try:
        try:
            while True:
                uart.receive(.05)
        except TimeoutError:
            pass
        while len(windows) < count:
            now, wall, line = uart.receive(10)
            if line == "VAL SLEEP":
                sleep_start = now
            elif line.startswith("VAL WAKE ") and sleep_start is not None:
                wake = (now, int(line.split()[2]), (now - sleep_start) * 1000)
                sleep_start = None
            elif line == "VAL START":
                if wake is None:
                    row = None
                    continue
                row = dict(window=len(windows) + 1, start_utc=wall, sleep_ticks=wake[1],
                           host_sleep_ms=round(wake[2], 3), host_wake_to_start_ms=round((now-wake[0])*1000, 3))
                xyz = []
                wake = None
                text = "Perform the action now" if actions else "Keep the box untouched"
                show(f"▶ START {len(windows)+1}/{count} — {text}")
                if actions:
                    start_sound = sound("Glass")
            elif line.startswith("VAL FINISH ") and row is not None:
                imu, light, duration, status = map(int, line.split()[2:])
                row.update(finish_utc=wall, imu_count=imu, light_count=light,
                           acquisition_ms=duration, acquisition_status=status)
                if start_sound and start_sound.poll() is None:
                    start_sound.terminate()
                show(f"■ FINISH {len(windows)+1}/{count}")
                if actions:
                    sound("Tink")
            elif line == "THR END" and row is not None:
                full = (row.get("imu_count"), row.get("light_count"), row.get("acquisition_status")) == (60, 10, 0)
                row["status"] = "complete" if full and "b_cycles" in row and len(xyz) == 60 else "incomplete"
                windows.append(row)
                samples.extend(xyz)
                row = None
            elif line.startswith("THR ") and row is not None:
                row.update(zip(METRICS, map(int, line.split()[1:]), strict=True))
            elif line.startswith("XYZ ") and row is not None:
                sample, x, y, z = map(int, line.split()[1:])
                xyz.append(dict(window=row["window"], sample=sample, x=x, y=y, z=z))
            elif "failed" in line.lower() or line.startswith("Error:"):
                raise RuntimeError(line)
    finally:
        uart.close()
        for sample in samples:
            append_csv(folder / "samples.csv", list(sample), sample)
    return windows


def phase(port, directory, scenario, orientation, total, opened, moving, impact, instruction):
    complete = 0
    while complete < total:
        show(f"\n{scenario.replace('_', ' ').title()} / {orientation}, {complete}/{total} confirmed")
        show(instruction)
        input("Press Enter when ready. The terminal will use the next observed five-second sleep and wake. ")
        number = len(list(directory.glob("attempt-*"))) + 1
        folder = directory / f"attempt-{number:03d}"
        amount = 1 if moving else total - complete
        rows = capture(port, folder, amount, moving)
        label = ("Did the intended action happen entirely inside the window? [y/n] " if moving else
                 "Did the box stay closed in this orientation and untouched through every window in this batch? [y/n] ")
        confirmed = confirm(label)
        for row in rows:
            row.update(attempt=number, scenario=scenario, orientation=orientation, intended_open=opened,
                       intended_motion=moving, intended_impact=impact, action_confirmed=int(confirmed))
            if confirmed:
                row.update(gt_open=opened, gt_motion=moving, gt_impact=impact)
            else:
                row["status"] = "unconfirmed" if row["status"] == "complete" else row["status"]
            if row["status"] == "complete":
                row["status"] = "valid"
                complete += 1
            for name in ("a", "b"):
                if f"{name}_cycles" in row:
                    row[f"{name}_time_us"] = row[f"{name}_cycles"] / 80
                    row[f"{name}_energy_uJ_at_40_mW"] = row[f"{name}_cycles"] / 2000
            append_csv(directory / "fresh_windows.csv", FIELDS, row)
        show(f"{complete}/{total} confirmed and complete. Every attempt is retained.")


def run(port, directory):
    try:
        flash(directory, "post_wake_trace")
        for orientation, setup in ORIENTATIONS:
            phase(port, directory, "stationary", orientation, 5, 0, 0, 0,
                  setup + " Use a stable support and keep the box still until asked to confirm.")
        for opened in (0, 1):
            lid = "open" if opened else "closed"
            phase(port, directory, f"{lid}_gentle_motion", "normal", 5, opened, 1, 0,
                  f"Keep the lid {lid}. At the bright start chime, gently sway the box continuously "
                  "until the finish tick. Avoid knocks.")
        for opened, count in ((0, 3), (1, 2)):
            lid = "open" if opened else "closed"
            phase(port, directory, f"{lid}_impact", "normal", count, opened, 1, 1,
                  f"Set the box down and keep the lid {lid}. Give the side one gentle fingertip tap "
                  "just after the start chime, then keep it still.")
        (directory / "independent_complete").touch()
    finally:
        flash(directory, "production")
        show("Final production Release image flashed and verified. Checking five cycles over UART.")
        rows = observe(port, directory, "production", 5)
        for number, row in enumerate(rows, 1):
            append_csv(directory / "production_cycles.csv", PHASE_FIELDS, dict(row, test=number))
        if len(rows) == 5 and all(row["status"] == "complete" for row in rows):
            (directory / "production_verified").touch()
            show("Production restart and cadence check complete.")
        else:
            raise RuntimeError("Flash verified but production UART verification was incomplete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.port, args.directory.resolve())
