"""Generate the wake investigation report from sample and decision CSV files."""
import csv
import json
from pathlib import Path
from statistics import mean, median
import sys


def read(path):
    if path.exists():
        with path.open(newline="") as stream:
            return list(csv.DictReader(stream))
    return []


def report(directory):
    text = [
        "# SmartBox IMU wake-up investigation", "",
        "The original validation is preserved separately. The sample CSVs here contain raw signed "
        "counts, RTOS timestamps relative to acquisition start, magnitude and absolute deviation "
        "using the production scale of 8192 counts/g. UART bytes and host timestamps are preserved "
        "in each capture directory.", "",
        "The original immediate capture found a near-zero-g startup sample. The large stationary "
        "deviation persisted after it and with the IMU left on. Masking therefore addresses startup "
        "validity, while the measured sensor offset addresses sustained false motion.", "",
        "## Stationary traces", "",
        "| Configuration | Complete windows | Samples | Median deviation (mg) | Peak deviation (mg) | "
        "A motion | B motion |", "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for variant, name, after_wake, pose in [
        ("before", "Original post-wake", True, False),
        ("continuous", "Original continuously running", False, False),
        ("settling", "Original immediate post-wake", True, False),
        ("pose-bottom-01", "Mask only, board upright", True, True),
        ("fixed_stationary", "Initial offset mapping trial", True, False),
        ("corrected/fixed_first_drdy", "Calibrated and masked, immediate post-wake", True, False),
        ("corrected/fixed_stationary", "Calibrated and masked, production timing", True, False),
    ]:
        folder = directory / variant
        if pose and not (folder / "confirmed").exists():
            continue
        windows = [row for row in read(folder / "windows.csv") if row["imu_count"] == "60"
                   and row["light_count"] == "10" and (not after_wake or row["after_wake"] == "1")]
        if not windows:
            continue
        selected = {row["window"] for row in windows}
        samples = [row for row in read(folder / "samples.csv") if row["window"] in selected]
        deviations = [float(row["deviation_mg"]) for row in samples]
        counts = [sum(row[f"{algo}_motion"] == "1" for row in windows) for algo in "ab"]
        text.append(f"| {name} | {len(windows)} | {len(deviations)} | {median(deviations):.2f} | "
                    f"{max(deviations):.2f} | {counts[0]}/{len(windows)} | {counts[1]}/{len(windows)} |")
    text.extend(["", "## First samples after wake", ""])
    for variant in ("settling", "corrected/fixed_first_drdy"):
        folder = directory / variant
        windows = {row["window"] for row in read(folder / "windows.csv") if row["after_wake"] == "1"}
        samples = [row for row in read(folder / "samples.csv") if row["window"] in windows and int(row["sample"]) <= 4]
        for row in samples:
            text.append(f"- {variant}, window {row['window']} sample {row['sample']}, "
                        f"{row['ms_from_start']} ms, XYZ {row['x_counts']}/{row['y_counts']}/{row['z_counts']} counts, "
                        f"magnitude {row['magnitude_mg']} mg and deviation {row['deviation_mg']} mg.")
    probe = directory / "offset_probe"
    probe_windows = [row for row in read(probe / "windows.csv") if row.get("offset_step")]
    if probe_windows:
        probe_samples = read(probe / "samples.csv")
        text.extend(["", "## Stationary offset register sweep", "",
                     "| Setting | Mean X/Y/Z (counts) | Peak (mg) | Max block RMS (mg) |",
                     "|---|---|---:|---:|"])
        labels = ("All zero", "X +32", "Y +32", "Z +32", "Initial positive-sign fit")
        for row in probe_windows:
            samples = [sample for sample in probe_samples if sample["window"] == row["window"]]
            if samples:
                axes = " / ".join(f"{mean(int(sample[f'{axis}_counts']) for sample in samples):.1f}"
                                  for axis in "xyz")
                text.append(f"| {labels[int(row['offset_step'])]} | {axes} | "
                            f"{row['peak_mg']} | {row['max_block_rms_mg']} |")
        text.extend(["", "Each +32 setting raised the corresponding output by about 256 counts. "
                     "The firmware uses the opposite sign to the fitted bias to correct the measured output."])
    confirmation = directory / "corrected/fixed_confirmation.txt"
    if confirmation.exists():
        text.extend(["", f"Operator confirmation for the final stationary test: {confirmation.read_text().strip()}."])
    text.extend(["", "## Controlled post-wake actions", "",
                 "| Attempt | Confirmed action | A motion / impact | B motion / impact | Peak (mg) |",
                 "|---|---:|---|---|---:|"])
    for stage, pattern in (("corrected", "movement-*"), ("corrected", "impact-*"),
                           ("followup", "sustained-*")):
        for folder in sorted((directory / stage).glob(pattern)):
            for row in read(folder / "windows.csv"):
                if row["after_wake"] == "1":
                    text.append(f"| {folder.name} | {row['action_confirmed']} | {row['a_motion']} / {row['a_impact']} | "
                                f"{row['b_motion']} / {row['b_impact']} | {row['peak_mg']} |")
    final_stage = "followup" if (directory / "followup/production_verified").exists() else "corrected"
    production = read(directory / final_stage / "production_cycles.csv")
    if production:
        periods = [float(row["host_period_ms"]) for row in production if row["host_period_ms"]]
        complete = sum(row["status"] == "complete" for row in production)
        text.extend(["", "## Production flash check", "",
                     f"Production UART reported {complete}/{len(production)} complete windows. "
                     f"The median host period was {median(periods):.1f} ms." if periods else
                     f"Production UART reported {complete}/{len(production)} complete windows."])
    fit = directory / "offset_fit.json"
    if fit.exists():
        data = json.loads(fit.read_text())
        text.extend(["", "## Sensor offset fit", "",
                     f"The {len(data['poses_sensor_xyz_g'])} included orientations yielded an estimated gravity sphere radius of "
                     f"{data['fitted_radius_mg']:.2f} mg. Sensor-native X, Y, Z hardware offsets "
                     f"were {data['hardware_offset_sensor_xyz']} in steps of 2⁻¹⁰ g. "
                     f"Excluded per operator instruction: {', '.join(data['excluded_poses']) or 'none'}."])
    text.extend(["", "## Reference", "",
                 "[ST AN5845, sections 3.6, 4.3.1 and 4.6]"
                 "(https://www.st.com/resource/en/application_note/an5845-lsm6dsv16bx-6axis-imu-with-sensor-fusion-ai-qvar-"
                 "hearable-features-for-tws-stmicroelectronics.pdf)", ""])
    (directory / "report.md").write_text("\n".join(text))


if __name__ == "__main__":
    report(Path(sys.argv[1]))
