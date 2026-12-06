#!/bin/sh
# Component-model tests only. No PCB, production firmware or coupled model edits.
set -eu
cd "$(dirname "$0")/.."
python3 table_port.py
python3 qualify_tables.py
python3 qualify_tables.py --smoothing 0.000001
python3 qualify_tables.py --smoothing 0.0000001
python3 reference_run.py U10
python3 reference_run.py U10 --step 0.0000005
python3 qualify_u10_static.py
python3 reference_run.py U3 --dcr 0.02135 --smoothing 0.000001 --wall 150 --actual-passives
python3 reference_run.py U3 --dcr 0.02135 --smoothing 0.000001 --wall 240 --actual-passives --step 0.00000001
python3 reference_run.py U3 --dcr 0.02135 --smoothing 0.0000001 --wall 240 --actual-passives
python3 reference_run.py U3 --original --dcr 0.02135 --actual-passives --wall 240
python3 reference_compare.py
python3 reference_summary.py
