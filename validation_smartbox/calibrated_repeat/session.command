#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/ST/STM32CubeCLT_1.22.0/STM32CubeProgrammer/bin:/opt/homebrew/bin:$PATH"
python3 session.py /dev/cu.usbmodem13403 ../runs/calibrated-repeat-2026-12-16
