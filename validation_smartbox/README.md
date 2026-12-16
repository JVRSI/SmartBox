# SmartBox experimental evidence

The submission datasets are grouped by experiment under [datasets](datasets). Primary CSVs and confirmation records are readable directly. Each `evidence.tar.gz` preserves the source CSVs, raw UART bytes, timestamp sidecars and applicable flash logs or source snapshots. The [archive manifest](datasets/manifest.json) lists file counts, SHA-256 checksums and the original local directories. Images and build logs are excluded from the archives. The original captures remain in the local, Git-ignored run directories.

| Dataset | What the experiment establishes |
|---|---|
| [01 Original validation](datasets/01-original-validation) | Seven operator-confirmed scenarios, five complete windows each, with the pre-calibration IMU and original motion thresholds. The production sleep check exposed stationary motion flags after restart. The sleep-phase and acquisition-phase challenges separate sampling coverage from classifier decisions. |
| [02 IMU wake and calibration](datasets/02-imu-wake-calibration) | Raw XYZ traces captured a near-zero-g first unmasked wake sample and sustained stationary bias with the original driver. Register masking, stale-output drainage and shield-specific calibration were verified on hardware. Five confirmed orientations informed the fit; the right-face attempts were excluded. The corrected setup passed ten stationary post-wake windows. |
| [03 Calibrated repeat](datasets/03-calibrated-repeat) | The seven original scenarios were repeated with the calibrated IMU at the original thresholds. Its 35 labeled windows are the input to the retrospective threshold comparison. The 5,000-tick production timing run measured the complete active phase and sleep separately. |
| [04 Final thresholds](datasets/04-final-thresholds) | Retrospective reclassification of the calibrated repeat plus an independent 35-window post-wake validation at the final thresholds with 5,000-tick sleep. The independent series comprises 20 stationary, 10 gentle-motion and five impact windows. It provides the final confusion matrices and execution-cycle measurements. |
| [05 Sleep duration](datasets/05-sleep-duration) | Twenty post-wake stationary windows per delay compared 5,000, 4,000, 3,000 and 2,000 ticks. The logs include phase times, sample counts, IMU mode and tickless-idle evidence. The follow-up regression and production cadence verify the selected 4,000-tick setting. |
| [06 Wake crossover](datasets/06-wake-crossover) | A single-boot 4–3–2–4 second crossover in a fixed orientation, five windows per setting, plus five full power-off starts. Raw XYZ, sample timestamps and register readbacks distinguish early-sample excursions from sustained bias. The original duration sweep saved only peak and RMS metrics, so its per-axis trajectory and orientation cannot be reconstructed. |

For example, to extract the final-threshold evidence into a separate directory:

```sh
mkdir -p /tmp/smartbox-evidence
tar -xzf datasets/04-final-thresholds/evidence.tar.gz -C /tmp/smartbox-evidence
```

Run this example from `validation_smartbox/`. In the archives, numeric decisions are paired with independently confirmed operator labels where applicable. A tap is labeled both motion and impact. Retrospective and independent results have separate CSVs.

The historical launchers target specific source snapshots. `build_images.py` expects `result_B` actuation and literal `osDelay(5000)`, present in revision `13fcf91` for the initial validation. The calibrated repeat used `0e2aaa8` with those anchors. The final-threshold build used `2f57e35` plus the working-tree patch preserved in its evidence archive as `firmware-source.diff`. Its adapter handles the `result_A` actuation change. The sleep sweep used `4112f3f` and the wake crossover used `6dc2e74`, both with the named sleep constant. The launchers assume the original macOS toolchain and USB port. Use isolated checkouts for historical reproduction and inspect each builder’s source anchors.

The tracked `build.log` and `imu_wake/*-build.log` are redundant build transcripts containing personal filesystem paths. `flash-interactive-first-attempt.log` and flash logs inside all six evidence archives contain an ST-LINK serial number. These identifiers are unnecessary for submission. The archives and original logs remain untouched.

See the [numerical reference](numerical-reference.md) for the final results and assumptions.
