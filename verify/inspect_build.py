#!/usr/bin/env python3
"""Verify generated ESP32 image integrity, artifact hashes, and flash placement."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("run", type=Path)
parser.add_argument("--python", required=True)
parser.add_argument("--core-directory", required=True, type=Path)
args = parser.parse_args()
run = args.run.resolve()
source = json.loads((run / "report.json").read_text())
assert source["status"] == "pass" and source["source_unchanged"]
checks = []
for name, expected in source["artifacts"].items():
    data = (run / name).read_bytes()
    assert len(data) == expected["bytes"]
    assert hashlib.sha256(data).hexdigest() == expected["sha256"]
checks.append("All four saved artifacts match the successful build hashes")

core = args.core_directory.resolve()
commands = [
    ("app-image", [args.python, str(core / "packages/tool-esptoolpy/esptool.py"), "--chip", "esp32s3", "image_info", str(run / "firmware.bin")]),
    ("boot-image", [args.python, str(core / "packages/tool-esptoolpy/esptool.py"), "--chip", "esp32s3", "image_info", str(run / "bootloader.bin")]),
    ("partitions", [args.python, str(core / "packages/framework-arduinoespressif32/tools/gen_esp32part.py"), str(run / "partitions.bin")]),
]
records = []
for name, command in commands:
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
    (run / (name + ".log")).write_text(result.stdout)
    assert result.returncode == 0, result.stdout
    if name.endswith("image"):
        assert "Checksum:" in result.stdout and "Validation Hash:" in result.stdout
        assert result.stdout.count("(valid)") == 2 and "(invalid)" not in result.stdout
    records.append({"name": name, "command": command, "status": "pass"})
checks.append("Espressif tools accepted application, bootloader checksums/hashes and partition table")

table = (run / "partitions.bin").read_bytes()
partitions = []
for position in range(0, len(table), 32):
    magic, = struct.unpack_from("<H", table, position)
    if magic != 0x50AA:
        break  # MD5 record / end; official parser above validates the complete table.
    _, kind, subtype, offset, size, label, flags = struct.unpack_from("<HBBII16sI", table, position)
    partitions.append({"name": label.rstrip(b"\0").decode(), "type": kind, "subtype": subtype, "offset": offset, "size": size})
ordered = sorted(partitions, key=lambda p: p["offset"])
assert len(ordered) == 4
for i, part in enumerate(ordered):
    assert part["size"] > 0 and part["offset"] >= 0x9000
    assert part["offset"] + part["size"] <= 8 * 1024 * 1024
    if i:
        assert ordered[i - 1]["offset"] + ordered[i - 1]["size"] <= part["offset"]
app = next(p for p in ordered if p["type"] == 0)
assert app["offset"] == 0x10000 and source["artifacts"]["firmware.bin"]["bytes"] <= app["size"]
assert source["artifacts"]["bootloader.bin"]["bytes"] <= 0x8000
assert source["artifacts"]["partitions.bin"]["bytes"] <= 0x1000
for name in ("firmware.bin", "bootloader.bin"):
    header = (run / name).read_bytes()[:24]
    assert header[0] == 0xE9
    assert struct.unpack_from("<H", header, 12)[0] == 9, "Image chip ID must be ESP32-S3"
    assert header[3] >> 4 == 3, "Image flash header must be 8 MB"
checks.append("Both images identify ESP32-S3 with 8 MB flash; images fit and partitions do not overlap")
report = {"status": "pass", "checks": checks, "commands": records, "partitions": partitions,
          "scope": "Build artifact validation only; no execution on an ESP32 or physical-board validation"}
(run / "image-validation.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
