#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/ST/STM32CubeCLT_1.22.0/STM32CubeProgrammer/bin:/opt/homebrew/bin:$PATH"
python3 sweep.py /dev/cu.usbmodem13403 ../runs/sleep-optimization-2026-12-16
