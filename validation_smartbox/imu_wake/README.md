# IMU wake investigation

The original validation was preserved. This investigation's data lives under
`runs/`. The trace firmware is built in a disposable directory with the
production Release preset. It buffers the per-sample timestamps and prints
the readings after acquisition, outside the timing and processing loop.
Each run keeps the UART bytes, host timestamp sidecar, per-window decisions,
and signed sample counts with computed magnitudes and deviations.

- `before` uses the original acquisition and five-second production sleep.
- `continuous` leaves the same accelerometer continuously enabled between windows.
- `settling` starts acquisition immediately after wake to expose the first
  unmasked data-ready sample. Its subsequent windows show whether the bias persists.
- `pose-*` records attempted stationary sensor orientations using the
  mask-only Release image. Five poses were retained for this fit. Opposing poses should be substantially separated.
  `fit_offsets.py` fits a gravity sphere without relying on exact pose angles.
- `fixed_first_drdy` tests the first available data-ready with masking enabled.
- `fixed_stationary` uses the normal restart delay and a five-second sleep
  for each counted window. The movement and impact attempts use that same
  firmware and record the operator's confirmation before counting a window.
- `production` logs the final, uninstrumented Release firmware after flash verification.

AN5845 §3.6 specifies one startup sample to discard at 60 Hz in high-performance
mode with LPF2 and HP disabled. §4.3.1 specifies the sensor's data-ready mask and
the 300 µs minimum power-down dwell before selecting a high-performance ODR.
The firmware drains the pre-wake latch while the IMU is still down. The hardware
mask then suppresses unsettled data-ready signals. The acquisition task keeps its
existing pending-sample drain and collects 60 fresh samples.

The production offset configuration is specific to the shield under test. The
stationary register sweep measured an additive response at 2⁻¹⁰ g per step
on this hardware. The firmware programs values opposite to the fitted bias. Calibrate a replacement shield independently before reusing
the same thresholds. The accelerometer output scale, the light path, and the
classifier code are unchanged.

[ST AN5845](https://www.st.com/resource/en/application_note/an5845-lsm6dsv16bx-6axis-imu-with-sensor-fusion-ai-qvar-hearable-features-for-tws-stmicroelectronics.pdf)
