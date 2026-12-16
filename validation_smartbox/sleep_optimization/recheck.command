#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:$PATH"
python3 recheck.py /dev/cu.usbmodem13403 ../runs/sleep-optimization-2026-12-16
