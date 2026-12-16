"""Four physical checks at the operator's chosen sleep duration."""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import Uart, append_csv, confirm, show, sound
from sweep import flash

FIELDS = ("attempt test gt_open gt_motion gt_impact confirmed status detected_open "
          "imu_count light_count acquisition_status a_motion b_motion a_impact b_impact a_cycles b_cycles").split()
TRIALS = (
    ("closed_motion", 0, 1, 0, "Keep the box closed. At the start chime gently raise and lower it "
                             "continuously until the finish tick. Keep it clear of the table."),
    ("closed_tap", 0, 1, 1, "Set the closed box on the table. Give its side one gentle fingertip tap "
                          "just after the start chime."),
    ("open_tap", 1, 1, 1, "Open the box now and leave the lid open. Give the side one gentle tap "
                        "just after the start chime."),
    ("closed_again", 0, 0, 0, "Close the lid now. Set the box down and keep it untouched through the finish tick."),
)


def capture(port, folder):
    uart = Uart(port, folder)
    armed = False
    window = None
    start_sound = None
    try:
        try:
            while True:
                uart.receive(.05)
        except TimeoutError:
            pass
        while True:
            _, _, line = uart.receive(8)
            if line == "REG READY":
                armed = True
            elif armed and line == "REG START":
                window = {}
                show("▶ START")
                start_sound = sound("Glass")
            elif window is not None and line.startswith("REG END "):
                imu, light, status = map(int, line.split()[2:])
                window.update(imu_count=imu, light_count=light, acquisition_status=status)
                if start_sound and start_sound.poll() is None:
                    start_sound.terminate()
                show("■ FINISH")
                sound("Tink")
                if (imu, light, status) != (60, 10, 0):
                    return window
            elif window is not None and line.startswith("Box: "):
                window["detected_open"] = int(line == "Box: OPEN")
            elif window is not None and line.startswith(("A: ", "B: ")):
                match = re.fullmatch(r"([AB]): Motion=(\d), Impact=(\d), Peak=\d+ mg"
                                     r"(?:, RMS=\d+ mg)?, (\d+) cycles", line)
                if match:
                    algorithm, motion, impact, cycles = match.groups()
                    prefix = algorithm.lower()
                    window.update({f"{prefix}_motion": int(motion), f"{prefix}_impact": int(impact),
                                   f"{prefix}_cycles": int(cycles)})
                    if prefix == "b":
                        return window
            elif "failed" in line.lower() or line.startswith("Error:"):
                raise RuntimeError(line)
    finally:
        uart.close()


def run(port, directory, ticks):
    folder = directory / f"regression-{ticks}"
    folder.mkdir(exist_ok=True)
    flash(directory / "images" / f"regression-{ticks}.elf", folder / "flash.log")
    show(f"Running four short checks at {ticks:,} sleep ticks.")
    passed = 0
    attempt = 0
    for name, opened, motion, impact, instruction in TRIALS:
        while True:
            attempt += 1
            show("\n" + instruction)
            input("Press Enter when ready and wait for the start chime. ")
            row = capture(port, folder / f"attempt-{attempt:02d}")
            did_action = confirm("Did the box state and intended action match the instructions for this window? [y/n] ")
            row.update(attempt=attempt, test=name, confirmed=int(did_action))
            if did_action:
                row.update(gt_open=opened, gt_motion=motion, gt_impact=impact)
                expected = (opened, motion, motion, impact, impact)
                observed = tuple(row.get(key) for key in ("detected_open", "a_motion", "b_motion", "a_impact", "b_impact"))
                row["status"] = "pass" if observed == expected else "classification_mismatch"
                if row["status"] == "pass":
                    passed += 1
            else:
                row["status"] = "action_unconfirmed"
            append_csv(folder / "checks.csv", FIELDS, row)
            if did_action:
                break
            show("Attempt retained. Repeat the same check.")
    (folder / "completed.json").write_text(json.dumps({"passed": passed, "checks": len(TRIALS)}) + "\n")
    show("Physical regression complete. The final Release build will be flashed after checking these results.")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]).resolve(), int(sys.argv[3]))
