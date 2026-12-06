#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
PAGER_SIM="$PWD/simulation/coupled-evaluation/actual-board"
PAGER_EVAL="$PWD/simulation/coupled-evaluation"
export PLATFORMIO_CORE_DIR="$PWD/.tools/pio-core"
export RUSTUP_HOME="$PAGER_EVAL/toolchain/rustup"
export CARGO_HOME="$PAGER_EVAL/toolchain/cargo"
"$CARGO_HOME/bin/cargo" build --release --locked --offline --manifest-path "$PAGER_SIM/bridge/Cargo.toml"
.tools/pio/bin/platformio run -d firmware > "$PAGER_SIM/build/build.log" 2>&1
.tools/pio/bin/python .tools/pio-core/packages/tool-esptoolpy/esptool.py --chip esp32s3 merge_bin \
  -o "$PAGER_SIM/build/pager.bin" --flash_mode dio --flash_size 8MB --fill-flash-size 8MB \
  0x0 firmware/.pio/build/pager/bootloader.bin \
  0x8000 firmware/.pio/build/pager/partitions.bin \
  0xe000 .tools/pio-core/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin \
  0x10000 firmware/.pio/build/pager/firmware.bin
python3 "$PAGER_SIM/record_build.py"
.tools/eda/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 "$PAGER_SIM/check_boards.py"
python3 "$PAGER_SIM/check_topology.py"
c++ -std=c++11 firmware/tests/power_monitor.cpp -o "$PAGER_SIM/build/test-power-monitor"
"$PAGER_SIM/build/test-power-monitor"
python3 verify/usb_power.py --output "$PAGER_SIM/runs/host-usb-power.json"
python3 verify/off_power.py --output "$PAGER_SIM/runs/host-off-power.json"
python3 "$PAGER_SIM/run.py"
python3 "$PAGER_SIM/run.py" --quantum-us 2500
python3 "$PAGER_SIM/run.py" --mutation u4a-open --duration 5.8
python3 "$PAGER_SIM/run.py" --mutation u4b-open --duration 5.8
python3 "$PAGER_SIM/run.py" --profile supply-sweep --duration 3.8
python3 "$PAGER_SIM/verify.py"
python3 "$PAGER_SIM/plot.py"
