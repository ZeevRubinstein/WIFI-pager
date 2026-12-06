#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../../.."
PAGER_CASE="$PWD/simulation/coupled-evaluation/actual-board/usb-removal"
PAGER_BOARD="$PWD/simulation/coupled-evaluation/actual-board"
python3 "$PAGER_CASE/build_model.py"
.tools/eda/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 "$PAGER_BOARD/check_boards.py"
python3 "$PAGER_BOARD/check_topology.py"
for voltage in 1.6001 3.3 5 6.5; do
  for model in original port; do
    python3 "$PAGER_CASE/qualify_model.py" --model "$model" --test hysteresis --supply "$voltage"
  done
done
for ramp in 10 100 500; do
  python3 "$PAGER_CASE/qualify_model.py" --model port --test power --ramp-us "$ramp"
done
# Expected negative control: retained original model fails this same setup.
if python3 "$PAGER_CASE/run_cycles.py" --case cycles --original-model; then
  echo 'Unexpected original-model success: investigate the negative control.' >&2
  exit 1
fi
python3 "$PAGER_CASE/run_cycles.py" --case cycles
python3 "$PAGER_CASE/run_cycles.py" --case cycles --quantum-us 2500 --spice-step-us 25
python3 "$PAGER_CASE/run_cycles.py" --case battery-only
python3 "$PAGER_CASE/run_cycles.py" --case battery-attach
python3 "$PAGER_CASE/verify.py"
python3 "$PAGER_CASE/plot.py"
