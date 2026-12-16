"""Repeat only confirmed regression mismatches on the running trace build."""
import csv
from pathlib import Path
import sys

from regression import FIELDS, TRIALS, append_csv, capture, confirm, show


def recheck(port, directory):
    ticks = int((directory / "selection.txt").read_text())
    base = directory / f"regression-{ticks}"
    folders = base / "focused_recheck"
    folders.mkdir(exist_ok=True)
    with (base / "checks.csv").open(newline="") as stream:
        needed = {row["test"] for row in csv.DictReader(stream) if row["status"] == "classification_mismatch"}
    for name, opened, motion, impact, instruction in TRIALS:
        if name not in needed:
            continue
        show(instruction)
        attempt = 0
        while True:
            attempt += 1
            input("Press Enter when ready and wait for the start chime. ")
            row = capture(port, folders / f"{name}-{attempt:02d}")
            checked = confirm("Did the box state and intended action match the instructions for this window? [y/n] ")
            row.update(attempt=attempt, test=name, confirmed=int(checked))
            if checked:
                expected = (opened, motion, motion, impact, impact)
                observed = tuple(row.get(key) for key in
                                 ("detected_open", "a_motion", "b_motion", "a_impact", "b_impact"))
                row.update(gt_open=opened, gt_motion=motion, gt_impact=impact,
                           status="pass" if observed == expected else "classification_mismatch")
            else:
                row["status"] = "action_unconfirmed"
            append_csv(folders / "checks.csv", FIELDS, row)
            if checked:
                break
    (folders / "complete").touch()
    show("Focused recheck complete.")


if __name__ == "__main__":
    recheck(sys.argv[1], Path(sys.argv[2]).resolve())
