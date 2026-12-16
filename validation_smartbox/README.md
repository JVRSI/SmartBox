# SmartBox controlled validation

The Terminal session runs one acquisition after each readiness confirmation.
Keep the room lighting, box placement, and sensor orientation consistent where
the scenario permits. Fix the lid position before the countdown. The spoken
countdown precedes the start chime. A short tick marks the end of acquisition.
Answer the physical-action prompt from observation. If an action fell outside
the interval, answer no and record the actual condition and timing. The attempt
remains in the CSV and the same scenario repeats until it has five valid windows.

The first six conditions cover each combination of open or closed with rest,
continuous gentle motion, and a gentle fingertip tap. The last five windows
use a brief subtle nudge with the lid closed. The tap is positive ground truth
for both motion and impact. The light decision is the final hysteretic box
state in each window. Place the computer away from the sensors and use room
lighting that reflects the intended use.

The build helper exports tracked source from HEAD into ignored build directories
and adds markers there. The Release configuration uses the repository's compiler
flags. The acquisition and processing object files matched the production build
byte for byte. The interactive wrapper controls the start over UART and leaves
the sensors running between windows. The sleep build keeps production sensor
power-down, the 5,000-tick delay, and the restart path, with UART phase markers.
The exact original Release image is restored afterward. Its unmodified UART
output provides an additional acquisition-to-acquisition timing check.

`validation.command` starts or resumes the physical series. `sleep.command` runs
the separate sleep protocol and restores the original image. The first sleep
stage observes repeated restarts with the box still. Two operator-confirmed
movement challenges compare a brief event fully inside sleep with a brief
event inside acquisition. The sleep-phase event has no sensor window and
is outside the detection-accuracy denominator.

The session directory under `runs/` contains `attempts.csv`, stage CSVs,
byte-for-byte UART files and timestamped JSONL sidecars. The JSONL clock is
the host receive time, so USB buffering can cause several lines to share a
timestamp. Firmware durations use the RTOS tick. The production image emits
an acquisition-completion line and the production host period uses those
consecutive lines. The report script reads the saved CSVs and can be rerun
while the session is in progress.

The build depends on the original Release CMake build and its cached CMSIS-DSP
checkout. The Terminal launchers use the lab Mac's ST-LINK virtual COM port,
Python and CubeCLT paths. The three generated images and run files are ignored
by Git and remain available on disk.
