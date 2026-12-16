"""Flash and verify the selected, uninstrumented production image."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from sleep_test import observe, PHASE_FIELDS
from run import append_csv
from sweep import flash


def verify(port, directory):
    ticks = int((directory / "selection.txt").read_text())
    folder = directory / "final-production"
    folder.mkdir(exist_ok=True)
    image = ROOT / "build/Release/SmartBox.elf"
    binary = image.read_bytes()
    if b"SOPT HEADER" in binary or b"REG START" in binary:
        raise RuntimeError("Temporary diagnostic markers found in final image")
    flash(image, folder / "flash.log")
    rows = observe(port, folder, "production", 5)
    for number, row in enumerate(rows, start=1):
        append_csv(folder / "cycles.csv", PHASE_FIELDS, dict(row, test=number))
    if len(rows) != 5 or any(row["status"] != "complete" for row in rows):
        raise RuntimeError("Final flash verified, but acquisition cadence verification was incomplete")
    periods = [float(row["host_period_ms"]) for row in rows if row["host_period_ms"]]
    with (directory / "comparison.csv").open(newline="") as stream:
        comparison = next(row for row in csv.DictReader(stream) if int(row["sleep_ticks"]) == ticks)
    expected_ms = float(comparison["period_s_median"]) * 1000
    if len(periods) != 5 or abs(median(periods) - expected_ms) > 100:
        raise RuntimeError("Final cadence does not match the selected sleep duration")
    source = (ROOT / "Application/app_main.c").read_text()
    if not any(line.split() == ["#define", "SLEEP_DURATION_TICKS", f"{ticks}U"] for line in source.splitlines()):
        raise RuntimeError("The production source does not match the selected sleep duration")
    (folder / "verified.json").write_text(json.dumps({
        "sleep_ticks": ticks, "production_cycles": len(periods), "complete_acquisitions": len(rows),
        "host_period_ms_min": min(periods), "host_period_ms_median": median(periods),
        "host_period_ms_max": max(periods), "elf_sha256": hashlib.sha256(binary).hexdigest(),
    }, indent=2) + "\n")


if __name__ == "__main__":
    verify(sys.argv[1], Path(sys.argv[2]).resolve())
