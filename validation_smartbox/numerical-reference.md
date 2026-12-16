# SmartBox numerical reference

## Frozen configuration

| Item | Final value |
|---|---|
| CPU and build | 80 MHz, Release `-Os -g0 -DNDEBUG` |
| Acquisition | 60 IMU samples at nominal 60 Hz and 10 light samples at 10 Hz |
| Motion thresholds | A above 15 mg peak deviation, B above 10 mg RMS in either 30-sample block |
| Impact and light thresholds | Impact above 200 mg, open at or above 40 lx, closed at or below 10 lx |
| Sleep | 4,000 RTOS ticks at nominal 1 kHz |
| Shield IMU offsets | Native X/Y/Z register values −13 / +16 / −17 in steps of 2⁻¹⁰ g |

## Independent final-threshold validation

The independent algorithm test used the instrumented 5,000-tick sleep configuration and 35 operator-confirmed post-wake windows with full sample counts. It included 20 stationary windows across four orientations, 10 gentle-motion windows and five taps. A tap is a positive motion and impact label. [Independent confusion matrices](datasets/04-final-thresholds/independent_metrics.csv) · [Window data](datasets/04-final-thresholds/fresh_windows.csv)

| Decision | TP | FP | TN | FN | Accuracy | Sensitivity | Specificity |
|---|---:|---:|---:|---:|---:|---:|---:|
| Box open | 7 | 0 | 28 | 0 | 100% | 100% | 100% |
| A motion | 14 | 0 | 20 | 1 | 97.1% | 93.3% | 100% |
| B motion | 11 | 0 | 20 | 4 | 88.6% | 73.3% | 100% |
| A impact | 5 | 0 | 30 | 0 | 100% | 100% | 100% |
| B impact | 5 | 0 | 30 | 0 | 100% | 100% | 100% |

On gentle motion alone, A detected 9/10 and B detected 6/10. The independently measured 4,000-tick regression confirmed motion, opening and reclosing, and above-threshold taps with either lid state. One 132 mg closed-box tap fell below the 200 mg impact threshold; the focused repeat passed. [Regression attempts](datasets/05-sleep-duration/regression-4000/checks.csv) · [Focused repeat](datasets/05-sleep-duration/regression-4000/focused_recheck/checks.csv)

The separate retrospective comparison used the earlier calibrated 35-window dataset. Motion accuracy changed from 77.1% to 97.1% for A and from 57.1% to 74.3–85.7% for B. Four historical RMS values were logged as 10 mg at whole-mg precision, so the B result is a range. [Retrospective confusion matrices](datasets/04-final-thresholds/retrospective_metrics.csv)

## Processing profile

The DWT measured each production algorithm call over the independent final-threshold windows. Timing assumes 80 MHz. Modeled processing energy uses 40 mW active power. [Execution summary by scenario](datasets/04-final-thresholds/execution_summary.csv)

| Algorithm | Cycles, min / median / max | Time, min / median / max (µs) | Energy, min / median / max (µJ) |
|---|---:|---:|---:|
| A | 6,238 / 6,238 / 6,486 | 77.975 / 77.975 / 81.075 | 3.119 / 3.119 / 3.243 |
| B | 6,992 / 6,996 / 6,996 | 87.400 / 87.450 / 87.450 | 3.496 / 3.498 / 3.498 |

## Application timing and energy

The sleep sweep measured 20 complete stationary post-wake cycles per setting. Active time includes sensor restart, settling, acquisition, processing, actuation, normal UART output and sensor power-down. Timing below uses the host-scaled median; full ranges are in the [comparison CSV](datasets/05-sleep-duration/comparison.csv). The energy model uses 40 mW active and 15 µW asleep.

| Sleep ticks | Active / sleep / period (s) | Active / sleep energy (mJ) | Total (mJ/cycle) | Duty | Avg. power (mW) | False motion A/B |
|---|---:|---:|---:|---:|---:|---:|
| 5,000 | 1.0095 / 4.9779 / 5.9874 | 40.381 / 0.075 | 40.456 | 16.86% | 6.76 | 0/20 / 0/20 |
| **4,000** | **1.0097 / 3.9829 / 4.9925** | **40.386 / 0.060** | **40.446** | **20.22%** | **8.10** | **0/20 / 0/20** |
| 3,000 | 1.0097 / 2.9873 / 3.9970 | 40.389 / 0.045 | 40.434 | 25.26% | 10.12 | 20/20 / 20/20 |
| 2,000 | 1.0091 / 1.9924 / 3.0020 | 40.365 / 0.030 | 40.395 | 33.62% | 13.46 | 19/20 / 20/20 |

The 4,000-tick median cycle energy of 40.446 mJ includes both algorithm calls. Estimating an otherwise identical cycle with only one call gives **40.4424 mJ for A** after subtracting B’s 3.498 µJ, and **40.4428 mJ for B** after subtracting A’s 3.119 µJ. The estimated B-minus-A difference is **0.379 µJ per cycle**. This assumes the same 40 mW active power and unchanged acquisition, actuation, logging and sleep. The phase split has approximately 1 ms RTOS tick resolution, equivalent to 40 µJ at 40 mW. The DWT resolves individual calls, while a single-algorithm complete cycle was not measured.

All 80 acquisitions had full sample counts, zero stationary impact flags, and confirmed tickless-idle activity during sleep. The uninstrumented 4,000-tick image completed five verified cycles at a 4.992 s median host period. Per-call energy above is already inside the active phase. The energy totals are power-model estimates. [Production verification](datasets/05-sleep-duration/final-production/verified.json)

## Stationary wake investigation

The single-boot crossover held the box in one confirmed orientation. The figures give the number of flagged windows out of five and median signed magnitude bias. [Crossover and cold-start data](datasets/06-wake-crossover/phase_summary.csv)

| Condition | A / B false motion | Bias (mg) |
|---|---:|---:|
| 4 s, first | 0 / 0 | +6.87 |
| 3 s | 2 / 0 | +8.89 |
| 2 s | 5 / 5 | +15.89 |
| 4 s, return | 0 / 0 | +6.79 |
| Full power-off starts | 0 / 0 | +8.27 |

At 3 seconds, A's threshold crossings were confined to the first five samples. At 2 seconds, the bias persisted into the second block in all five windows. Mean Z was about 10 mg higher than at the first 4-second setting, while means X and Y moved by less than 0.2 mg. The mode, data-ready mask, and offset readbacks agreed across stages. These measurements establish a reversible short-sleep-associated output bias. They leave its component-level cause unresolved. The earlier four startup flags followed programmer resets, whereas the five separate full power cycles produced zero flags. The original sweep retained whole-mg peak and RMS but no XYZ data. [Register data](datasets/06-wake-crossover/register_analysis.csv) · [Historical summary](datasets/06-wake-crossover/historical_summary.csv)

## Release verification

The frozen production revision is `6818f3b64fc23a30e17ec23d36ba24a55fe27519`. Clean Release builds using both the pinned download and a hash-verified offline extraction produced the same ELF as the hardware-verified image. The build used GCC 14.3.1, CMake 4.3.1 and Ninja 1.13.2. The linker reported 35,032 B of flash and 23,320 B of RAM.

ELF SHA-256 `50205cc7c3d8a28589e9186658537bdee0913170607081a5e1e378153cfcb100`

The clean build reports three unused parameters in CubeMX-generated support files and an RWX load segment from the linker. No validation command handlers, trace buffers or trace markers are linked into the Release image. [Latest hardware verification](datasets/06-wake-crossover/production_verified.json)
