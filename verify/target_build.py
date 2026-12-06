#!/usr/bin/env python3
"""Build the inherited firmware in isolation and retain auditable artifacts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    return {str(p.relative_to(ROOT)): digest(p)
            for p in sorted((ROOT / "firmware").rglob("*"))
            if p.is_file() and p.name != ".DS_Store" and not any(x in p.parts for x in (".pio", "__pycache__"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pio", required=True, type=Path)
    parser.add_argument("--core-directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    before = sources()
    env = os.environ.copy()
    env["PLATFORMIO_CORE_DIR"] = str(args.core_directory.resolve())
    env["PLATFORMIO_SETTING_ENABLE_TELEMETRY"] = "No"
    started = time.time()
    report = {"scope": "Compile and link inherited ESP32-S3 firmware; not hardware acceptance",
              "source_hashes_before": before, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "artifacts": {}, "release_ready": False}
    with tempfile.TemporaryDirectory(prefix="pager-target-") as tmp:
        project = Path(tmp) / "firmware"
        shutil.copytree(ROOT / "firmware", project,
                        ignore=shutil.ignore_patterns(".pio", "__pycache__", ".DS_Store"))
        command = [str(args.pio.resolve()), "run", "--project-dir", str(project), "--environment", "pager"]
        report["command"] = command
        report["core_directory"] = env["PLATFORMIO_CORE_DIR"]
        with (output / "build.log").open("w") as log:
            process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, bufsize=1)
            def stream_output():
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    print(line, end="", flush=True)
            reader = threading.Thread(target=stream_output, daemon=True)
            reader.start()
            try:
                report["exit_code"] = process.wait(timeout=600)
                report["status"] = "pass" if process.returncode == 0 else "fail"
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                report.update(status="timeout", exit_code=None)
            finally:
                reader.join()
        if report["status"] == "pass":
            for name in ("firmware.bin", "firmware.elf", "bootloader.bin", "partitions.bin"):
                artifact = project / ".pio/build/pager" / name
                if not artifact.is_file():
                    report.update(status="fail", missing_artifact=name)
                    break
                shutil.copy2(artifact, output / name)
                report["artifacts"][name] = {"sha256": digest(artifact), "bytes": artifact.stat().st_size}
            # Capture the actual resolved package metadata, including transitive libraries.
            manifests = {}
            for base in (project / ".pio/libdeps/pager", args.core_directory / "platforms", args.core_directory / "packages"):
                for manifest in sorted(base.glob("*/package.json")) + sorted(base.glob("*/library.json")) + sorted(base.glob("*/library.properties")):
                    manifests[str(manifest.relative_to(base)) + " @ " + base.name] = manifest.read_text()
            (output / "resolved-packages.json").write_text(json.dumps(manifests, indent=2) + "\n")
    report["source_hashes_after"] = sources()
    report["source_unchanged"] = before == report["source_hashes_after"]
    if not report["source_unchanged"]:
        report["status"] = "fail"
    report["elapsed_seconds"] = round(time.time() - started, 2)
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("status", "source_unchanged", "elapsed_seconds", "artifacts")}))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
