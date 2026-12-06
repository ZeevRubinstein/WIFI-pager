# Third-party material

## KiCad libraries

Bundled standard symbols and footprints originate from the KiCad library project and contributors. Project modifications/generators are retained alongside them. KiCad-derived library collections retain CC-BY-SA 4.0 with KiCad's design exception; this does not assign that license to the original pager firmware/design as a whole.

- Upstream: https://gitlab.com/kicad/libraries
- Terms: https://www.kicad.org/libraries/license/
- Included notices: `licenses/KiCad-Libraries.md`, `licenses/CC-BY-SA-4.0.txt`

## esp32sim

The isolated SPI FIFO patch applies to the revision in `simulation/dependencies/esp32sim.json`. The engine is not vendored. Its MIT notice is retained in `simulation/dependencies/LICENSE-esp32sim.txt` and applies to upstream code represented in the patch.

## Installed/private dependencies

PlatformIO, Arduino-ESP32, Adafruit display libraries, ArduinoJson, Rust crates and geometry tools are installed separately under their respective licenses. Their installed packages are excluded.

Manufacturer PDFs, SPICE models and restricted JST CAD are not redistributed. Obtain them from original sources under their applicable terms. Source references/hashes grant no redistribution rights.

No license has yet been selected for the original project material.
