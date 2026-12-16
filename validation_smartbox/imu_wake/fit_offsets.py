"""Fit a stationary gravity sphere to the six confirmed poses (no dependencies)."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean


def solve(matrix, values):
    for column in range(len(values)):
        pivot = max(range(column, len(values)), key=lambda row: abs(matrix[row][column]))
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        values[column], values[pivot] = values[pivot], values[column]
        divisor = matrix[column][column]
        if abs(divisor) < 1e-8:
            raise ValueError("Calibration orientations do not span three axes")
        matrix[column] = [value / divisor for value in matrix[column]]
        values[column] /= divisor
        for row in range(len(values)):
            if row == column:
                continue
            factor = matrix[row][column]
            matrix[row] = [a - factor * b for a, b in zip(matrix[row], matrix[column])]
            values[row] -= factor * values[column]
    return values


def read_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def fit(directory, excluded):
    poses = {}
    for marker in sorted(directory.glob("pose-*/confirmed")):
        folder = marker.parent
        window = next(row for row in reversed(read_rows(folder / "windows.csv"))
                      if row["after_wake"] == "1" and row["imu_count"] == "60")
        if window["scenario"] in excluded:
            continue
        samples = [row for row in read_rows(folder / "samples.csv") if row["window"] == window["window"]]
        if len(samples) != 60:
            raise ValueError(f"Missing samples for {folder.name}")
        # The driver reverses the sensor's Z/Y/X register order to native X/Y/Z.
        poses[window["scenario"]] = [mean(int(row[f"{axis}_counts"]) for row in samples) / 8192
                                     for axis in ("x", "y", "z")]
    pairs = [("bottom", "top"), ("front", "back"), ("left", "right")]
    paired = [(a, b) for a, b in pairs if a in poses and b in poses]
    if len(poses) < 5 or any(math.dist(poses[a], poses[b]) < 1.6 for a, b in paired):
        raise ValueError("Need at least five spanning poses and substantially opposite pairs")

    # ||v - center||^2 = radius^2 implies 2 v·center + k = ||v||^2.
    design = [[2*x, 2*y, 2*z, 1] for x, y, z in poses.values()]
    targets = [sum(component**2 for component in vector) for vector in poses.values()]
    columns = list(zip(*design))
    matrix = [[sum(a*b for a, b in zip(left, right)) for right in columns] for left in columns]
    rhs = [sum(a*b for a, b in zip(column, targets)) for column in columns]
    *center, intercept = solve(matrix, rhs)
    offset = [round(value * 1024) for value in center]
    if any(abs(value) > 127 for value in offset):
        raise ValueError("Fit exceeds the sensor hardware offset range")
    corrected = [value / 1024 for value in offset]
    result = {
        "poses_sensor_xyz_g": poses,
        "excluded_poses": sorted(excluded),
        "fitted_radius_mg": 1000 * math.sqrt(intercept + sum(value**2 for value in center)),
        "fitted_bias_sensor_xyz_mg": [value * 1000 for value in center],
        "hardware_offset_sensor_xyz": [-value for value in offset],
        "hardware_sign_basis": "The stationary register sweep measured +8 output counts per positive register step.",
        "predicted_corrected_pose_deviation_mg": {
            pose: 1000 * abs(math.dist(vector, corrected) - 1) for pose, vector in poses.items()
        },
    }
    (directory / "offset_fit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args()
    fit(args.directory, args.exclude)
