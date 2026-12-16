"""Summarize retained history and raw stationary crossover samples."""
from collections import defaultdict
import csv
import math
from pathlib import Path
import re
from statistics import mean, median, pstdev
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "wake_crossover"))
from session import write


def read(path):
    if path.exists():
        with path.open(newline="") as stream:
            return list(csv.DictReader(stream))
    return []


def history(source, destination):
    history_rows = []
    summary = []
    pattern = re.compile(r"A: Motion=(\d), Impact=(\d), Peak=(\d+) mg[^\r\n]*\n"
                         r"B: Motion=(\d), Impact=(\d), Peak=\d+ mg, RMS=(\d+) mg")
    for ticks in (5000, 4000, 3000, 2000):
        raw = (source / f"sleep-{ticks}" / "uart.raw").read_text()
        matches = pattern.findall(raw)
        if len(matches) != 21:
            raise ValueError(f"Expected 21 original decisions at {ticks} ticks, got {len(matches)}")
        rows = []
        for number, fields in enumerate(matches):
            a_motion, a_impact, peak, b_motion, b_impact, rms = map(int, fields)
            # With at most P per sample, k samples over 10 mg can put at most
            # k*P^2+(30-k)*10^2 into the sum of a 30-sample block.
            peak_upper = peak + 1.001
            rms_lower = rms - .001
            lower = math.ceil(max(0, 30 * (rms_lower**2 - 100)) / (peak_upper**2 - 100)) if rms > 10 else 0
            rows.append(dict(configured_ticks=ticks, window=number, cold=int(number == 0),
                             a_motion=a_motion, b_motion=b_motion, a_impact=a_impact, b_impact=b_impact,
                             peak_logged_mg=peak, max_rms_logged_mg=rms,
                             minimum_samples_above_10mg_in_rms_block=lower))
        history_rows.extend(rows)
        warm = rows[1:]
        summary.append(dict(configured_ticks=ticks, cold_peak_mg=rows[0]["peak_logged_mg"],
                            cold_max_rms_mg=rows[0]["max_rms_logged_mg"], warm_windows=len(warm),
                            a_motion=sum(row["a_motion"] for row in warm),
                            b_motion=sum(row["b_motion"] for row in warm),
                            warm_peak_min_mg=min(row["peak_logged_mg"] for row in warm),
                            warm_peak_median_mg=median(row["peak_logged_mg"] for row in warm),
                            warm_peak_max_mg=max(row["peak_logged_mg"] for row in warm),
                            warm_rms_min_mg=min(row["max_rms_logged_mg"] for row in warm),
                            warm_rms_median_mg=median(row["max_rms_logged_mg"] for row in warm),
                            warm_rms_max_mg=max(row["max_rms_logged_mg"] for row in warm),
                            min_guaranteed_samples_over_10mg=min(
                                row["minimum_samples_above_10mg_in_rms_block"] for row in warm)))
    write(destination / "historical_windows.csv", history_rows)
    write(destination / "historical_summary.csv", summary)


def fresh(directory):
    outputs = []
    samples = []
    configs = []
    folders = [("crossover", directory / "crossover")]
    folders += [(f"cold-{i}", directory / f"cold-{i}") for i in range(1, 6)]
    for label, folder in folders:
        points = defaultdict(list)
        for row in read(folder / "samples.csv"):
            xyz = [int(row[axis]) * 1000 / 8192 for axis in "xyz"]
            magnitude = math.hypot(*xyz)
            point = dict(source=label, frame=int(row["frame"]), sample=int(row["sample"]),
                         ms_after_init_or_restart=int(row["ms_after_enable"]),
                         x_mg=xyz[0], y_mg=xyz[1], z_mg=xyz[2],
                         magnitude_mg=magnitude, signed_bias_mg=magnitude - 1000,
                         deviation_mg=abs(magnitude - 1000))
            points[point["frame"]].append(point)
            samples.append(point)

        registers = {int(row["frame"]): row for row in read(folder / "registers.csv")}
        for frame in read(folder / "windows.csv"):
            i = int(frame["frame"])
            data = points[i]
            assert len(data) == 60
            phase = (("startup_flash", "4s_first", "3s", "2s", "4s_return")[(i + 4) // 5]
                     if label == "crossover" else "cold_power_cycle")
            for point in data:
                point["phase"] = phase
            deviation = [item["deviation_mg"] for item in data]
            signed = [item["signed_bias_mg"] for item in data]
            xyz_mean = [mean(item[f"{axis}_mg"] for item in data) for axis in "xyz"]
            rms = [math.sqrt(mean(value**2 for value in block)) for block in (deviation[:30], deviation[30:])]
            choices = int(frame["decisions"])
            out = dict(source=label, frame=i, phase=phase,
                       measured_sleep_ticks=int(frame["sleep_ticks"]),
                       a_motion=int(bool(choices & 1)), b_motion=int(bool(choices & 2)),
                       a_impact=int(bool(choices & 4)), b_impact=int(bool(choices & 8)),
                       first_sample_ms=data[0]["ms_after_init_or_restart"], imu_count=int(frame["imu_count"]),
                       light_count=int(frame["light_count"]), temp_raw=int(frame["temp_raw"]),
                       temp_c_est=25 + int(frame["temp_raw"])/256,
                       x_mean_mg=xyz_mean[0], y_mean_mg=xyz_mean[1], z_mean_mg=xyz_mean[2],
                       x_sd_mg=pstdev(point["x_mg"] for point in data),
                       y_sd_mg=pstdev(point["y_mg"] for point in data),
                       z_sd_mg=pstdev(point["z_mg"] for point in data),
                       mean_magnitude_mg=mean(point["magnitude_mg"] for point in data),
                       mean_signed_bias_mg=mean(signed), first_5_bias_mg=mean(signed[:5]),
                       last_55_bias_mg=mean(signed[5:]), peak_mg=max(deviation),
                       peak_sample=deviation.index(max(deviation)) + 1, peak_after_sample_5_mg=max(deviation[5:]),
                       a_crossings_first_5=sum(value > 15 for value in deviation[:5]),
                       a_crossings_last_55=sum(value > 15 for value in deviation[5:]),
                       rms_first_block_mg=rms[0], rms_second_block_mg=rms[1], max_rms_mg=max(rms),
                       firmware_peak_mg=int(frame["peak_ng"])/1e6, firmware_max_rms_mg=int(frame["rms_ng"])/1e6)
            if max(abs(out["firmware_peak_mg"]-max(deviation)), abs(out["firmware_max_rms_mg"]-max(rms))) > .001:
                raise ValueError(f"Archived samples do not match processing metrics: {out}")
            outputs.append(out)
            configs.append(dict(source=label, phase=phase, **registers[i],
                                odr_off=frame["odr_off"], odr_on=frame["odr_on"],
                                readback_ok=frame["readback_ok"]))
    if not outputs:
        return
    grouped = defaultdict(list)
    for row in outputs:
        grouped[row["phase"]].append(row)
    reference = grouped["4s_first"]
    reference_vec = [mean(row[f"{axis}_mean_mg"] for row in reference) for axis in "xyz"]
    aggregates = []
    for phase in ("startup_flash", "4s_first", "3s", "2s", "4s_return", "cold_power_cycle"):
        rows = grouped[phase]
        if not rows:
            continue
        vec = [mean(row[f"{axis}_mean_mg"] for row in rows) for axis in "xyz"]
        alignment = sum(a*b for a, b in zip(vec, reference_vec)) / (math.hypot(*vec)*math.hypot(*reference_vec))
        summary = dict(phase=phase, windows=len(rows), a_motion=sum(r["a_motion"] for r in rows),
                       b_motion=sum(r["b_motion"] for r in rows),
                       x_mean_mg=vec[0], y_mean_mg=vec[1], z_mean_mg=vec[2],
                       gravity_angle_from_first_4s_deg=math.degrees(math.acos(max(-1., min(1., alignment)))),
                       a_windows_crossing_after_sample_5=sum(r["a_crossings_last_55"] > 0 for r in rows),
                       b_windows_above_10mg_in_second_block=sum(r["rms_second_block_mg"] > 10 for r in rows))
        for key in ("first_sample_ms", "mean_signed_bias_mg", "first_5_bias_mg", "last_55_bias_mg",
                    "peak_mg", "max_rms_mg", "rms_first_block_mg", "rms_second_block_mg", "temp_c_est"):
            summary[f"median_{key}"] = median(r[key] for r in rows)
        aggregates.append(summary)
    write(directory / "sample_analysis.csv", samples)
    write(directory / "window_analysis.csv", outputs)
    write(directory / "register_analysis.csv", configs)
    write(directory / "phase_summary.csv", aggregates)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    history(directory.parent / "sleep-optimization-2026-12-16", directory)
    fresh(directory)
