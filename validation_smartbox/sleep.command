#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/ST/STM32CubeCLT_1.22.0/STM32CubeProgrammer/bin:/opt/homebrew/bin:$PATH"
run="runs/hardware-2026-12-16"
python3 sleep_test.py /dev/cu.usbmodem13403 "$run"
python3 report.py "$run"
