# Wi-Fi pager

An ESP32-S3 pager with a landscape ST7789 display, four physical keys, a rechargeable battery and a small HTTPS messaging service. Each device has its own address, credential and inbox. Firmware supports up to ten saved Wi-Fi profiles and confirms replies before sending them.

**Engineering prototype — not approved for manufacture or final enclosure printing.** The objective is five assembled devices, 16-hour battery operation and message delivery within five seconds. Those physical targets have not been demonstrated.

## Start here

| Area | Source |
| --- | --- |
| Firmware | [`firmware/src/`](firmware/src), [`platformio.ini`](firmware/platformio.ini), [`provision.py`](firmware/provision.py) |
| Mac backend and API | [`api/README.md`](api/README.md) |
| Current schematic | [`Pager-Compact.kicad_sch`](design-studies/compact-radio/electronics/Pager-Compact.kicad_sch) |
| Fixed JLCPCB layout | [`Pager-Compact-direct-jlc.kicad_pcb`](design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb) |
| Fixed PCBWay layout | [`Pager-Compact-direct-pcbway.kicad_pcb`](design-studies/compact-radio/electronics/Pager-Compact-direct-pcbway.kicad_pcb) |
| Exact quote BOMs and placement files | [`quotes/2026-12-04-direct/`](design-studies/compact-radio/quotes/2026-12-04-direct) — technical files only |
| Enclosure work in progress | [`assembly-r2/`](design-studies/compact-enclosure/assembly-r2), plus battery, key, display and harness review scripts |
| Native firmware/circuit simulation | [`simulation/README.md`](simulation/README.md) |
| Setup and host checks | [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) |
| Validation limits and open issues | [`docs/STATUS.md`](docs/STATUS.md) |

The current compact board uses an ESP32-S3-WROOM-1U-N8. `rev-f/` contains supporting generator code and earlier design inputs, not a separate released product.

## Quick checks

On macOS with Node.js 24, Python 3 and the Xcode command-line tools:

```sh
python3 verify/host_checks.py --output /tmp/pager-host-checks
```

This compiles and executes existing firmware host tests, exercises the power-control adapters and provisioning utility, builds the CoreText renderer in a temporary directory, and runs backend unit/HTTP/HTTPS/five-device checks. Use a new output directory for each run. No device credentials, public tunnel, ESP32 or vendor accounts are required.

The backend currently requires macOS for text rendering. Cloudflare deployment is future work.

## Publication scope

This repository contains source, selected design inputs and technical BOM/placement files. Generated images/traces, credentials, account records, downloaded manufacturer models and restricted JST CAD stay local. The coupled simulator needs additional local dependencies and is **not a one-command fresh-clone setup**. See [repository boundaries](docs/REPOSITORY.md).

Both quoted PCB files and production firmware were preserved byte-for-byte during repository preparation. There is no final STL/3MF release here.

See [third-party notices](THIRD_PARTY_NOTICES.md). No license has yet been selected for the original project material; third-party material retains its own license.
