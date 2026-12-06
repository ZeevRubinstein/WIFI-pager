# Development

## Prerequisites

- macOS, Xcode command-line tools (`clang` and `c++`) and OpenSSL.
- Node.js 24 for built-in SQLite and the TypeScript entry point.
- Python 3 for provisioning, checks and build orchestration.
- PlatformIO Core 6.1.19 for the pinned ESP32 build.
- KiCad 9.0.7 for the native boards and schematic.

Installed tools under `.tools/` are not distributed. `verify/with_tools.py` reflects the original Mac's installation layout; it is not an installer.

## Host tests

From the repository root:

```sh
python3 verify/host_checks.py --output /tmp/pager-host-checks
```

This reuses the existing keys, charging policy, ADC telemetry, provisioning, USB adapter and off-controller checks, followed by `verify/backend_check.py`. Logs and JSON results go into a new output directory. Backend tests need loopback networking and free ports 18787 and 18788. Host MCU primitives are stubbed; these checks do not establish circuit, radio or battery behavior.

## ESP32 build

```sh
python3 -m venv .tools/pio
.tools/pio/bin/pip install platformio==6.1.19
python3 verify/target_build.py \
  --pio .tools/pio/bin/pio \
  --core-directory .tools/pio-core \
  --output /tmp/pager-target-build
```

The build uses a disposable directory, captures resolved dependencies and writes application, bootloader, partitions, ELF, logs and source hashes. It does not flash hardware. Platform and direct library versions are pinned in `platformio.ini`; tool/transitive dependency downloads still need network access.

Follow [`api/README.md`](../api/README.md) to build the Mac renderer, generate separate device/caller credentials in a private directory and run the service. `firmware/provision.py` requires `pyserial`; real URL, trusted CA, device token and Wi-Fi credentials are supplied during setup. Flashing is a separate first-article bring-up step after electrical review.

## Hardware and geometry

Use the compact schematic and the two `Pager-Compact-direct-*.kicad_pcb` files linked from the root README. The boards are frozen quote baselines. The exported netlist retains original absolute-path metadata; its connectivity is unchanged. Project-local symbols and footprints accompany the schematic.

Geometry uses `verify/geometry-requirements.txt`. R2 depends on `compact-enclosure/build.py`, `rev-f/mechanical/`, the current board envelopes and compact-radio layout inputs. Some reviews also require privately obtained manufacturer drawings/CAD. Missing inputs are blockers, not passes.

Scripts retain original paths to preserve ongoing work. Historical generators need local intermediate boards/reports/references that are not distributed; they are research tools, not an automated release pipeline. Do not regenerate over the quoted PCB baselines. No final STL/Bambu release is approved.
