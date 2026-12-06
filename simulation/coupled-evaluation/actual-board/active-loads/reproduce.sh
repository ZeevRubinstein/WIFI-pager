#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../../.."
PAGER_ACTIVE="$PWD/simulation/coupled-evaluation/actual-board/active-loads"
PAGER_SIM="$PWD/simulation/coupled-evaluation"
export RUSTUP_HOME="$PAGER_SIM/toolchain/rustup"
export CARGO_HOME="$PAGER_SIM/toolchain/cargo"
"$CARGO_HOME/bin/cargo" build --release --offline --manifest-path "$PAGER_ACTIVE/bridge/Cargo.toml"
python3 "$PAGER_ACTIVE/prepare.py"
python3 "$PAGER_ACTIVE/qualify_vendor.py" U7 --port
python3 "$PAGER_ACTIVE/qualify_latch.py" --model original
python3 "$PAGER_ACTIVE/qualify_latch.py" --model port
.tools/eda/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 "$PAGER_SIM/actual-board/check_boards.py"
python3 "$PAGER_SIM/actual-board/check_topology.py"
python3 "$PAGER_ACTIVE/qualify_envelopes.py"
python3 "$PAGER_ACTIVE/qualify_u2_hysteresis.py"
python3 "$PAGER_ACTIVE/qualify_motor.py"
# Vendor-model failure cases are retained under qualification; they are not
# silently replaced or counted as successful manufacturer qualification.
python3 "$PAGER_ACTIVE/stress_active.py" --step-us 50 --method trap
if python3 "$PAGER_ACTIVE/stress_active.py" --step-us 25 --method trap; then
  echo 'Heavy-load refinement completed; review against the retained failure.'
else
  echo 'Heavy-load refinement remains unqualified; failure evidence retained.'
fi
# Local host networking permission is required. Only 127.0.0.1:18443 is used.
python3 "$PAGER_ACTIVE/run_active.py" --case cycles --method trap
python3 "$PAGER_ACTIVE/run_active.py" --case battery-only --method trap
python3 "$PAGER_ACTIVE/run_active.py" --case cycles --quantum-us 2500 --spice-step-us 25 --method trap
python3 "$PAGER_ACTIVE/verify.py"
python3 "$PAGER_ACTIVE/plot.py"
python3 "$PAGER_ACTIVE/report.py"
