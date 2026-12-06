#!/usr/bin/env python3
"""Record the inherited pager baseline without changing design inputs.

This is an inventory/regression runner, not a fabrication-release gate.
All design files and test binaries run in a disposable copy. Reports retain
commands, input hashes, tool versions, logs, and explicit failures/skips.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--kicad", default=shutil.which("kicad-cli"))
    parser.add_argument("--geometry-python", default=sys.executable)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"started_utc": datetime.now(timezone.utc).isoformat(),
              "scope": "Inherited Rev E baseline; NOT a release or physical validation",
              "host": platform.platform(), "python": sys.version,
              "input_sha256": {}, "checks": []}
    inputs = []
    for folder in ("firmware", "api", "rev-e/electronics", "rev-e/mechanical", "rev-e/assembly"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and not any(p in ("__pycache__", ".pio") for p in path.parts):
                inputs.append(path)
    inputs.extend(ROOT / p for p in ("verify/baseline.py", "verify/api.mjs", "verify/https.mjs"))
    report["input_sha256"] = {str(p.relative_to(ROOT)): digest(p) for p in inputs}

    with tempfile.TemporaryDirectory(prefix="pager-baseline-") as temporary:
        work = Path(temporary)
        for folder in ("firmware", "api", "rev-e", "verify"):
            shutil.copytree(ROOT / folder, work / folder,
                            ignore=shutil.ignore_patterns("__pycache__", ".pio", "runs"))
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
               "KICAD_CONFIG_HOME": str(work / "kicad-config")}
        (work / "kicad-config").mkdir()

        def run(name, command, timeout=60):
            record = {"name": name, "command": [str(x) for x in command],
                      "cwd": str(work), "log": name + ".log"}
            try:
                result = subprocess.run(command, cwd=work, env=env, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        timeout=timeout)
                record.update(exit_code=result.returncode,
                              status="pass" if result.returncode == 0 else "fail")
                text = result.stdout
            except (OSError, subprocess.TimeoutExpired) as error:
                record.update(status="blocked", error=str(error))
                partial = getattr(error, "stdout", "") or ""
                text = (partial.decode(errors="replace") if isinstance(partial, bytes) else partial) + "\n" + str(error)
            (output / record["log"]).write_text(text)
            report["checks"].append(record)
            print(name, record["status"], flush=True)
            return record

        run("node-version", ["node", "--version"])
        run("compiler-version", ["c++", "--version"])
        key_build = run("keys-build", ["c++", "-std=c++11", "firmware/tests/keys.cpp", "-o", str(work / "keys-test")])
        if key_build["status"] == "pass":
            run("keys-host", [str(work / "keys-test")])
        run("provision-host", [sys.executable, "firmware/tests/provision_test.py"])
        renderer = run("renderer-build", ["clang", "-fobjc-arc", "-framework", "Foundation", "-framework", "CoreText", "-framework", "CoreGraphics", "api/render.m", "-o", "api/pager-render"])
        if renderer["status"] == "pass":
            report["renderer_sha256"] = digest(work / "api/pager-render")
            run("api-host", ["node", "verify/api.mjs"])
            run("https-host", ["node", "verify/https.mjs"])
        else:
            report["checks"].append({"name": "api-and-https-host", "status": "blocked", "reason": "renderer build failed"})

        if args.kicad:
            run("kicad-version", [args.kicad, "version"])
            drc = run("pcb-drc", [args.kicad, "pcb", "drc", "--format", "json", "--exit-code-violations", "-o", str(output / "drc.json"), "rev-e/electronics/Pager-E.kicad_pcb"])
            if (output / "drc.json").exists():
                data = json.loads((output / "drc.json").read_text())
                drc["counts"] = {k: len(data.get(k, [])) for k in ("violations", "unconnected_items", "schematic_parity")}
                if any(drc["counts"].values()):
                    drc["status"] = "fail"
                drc["scope"] = "Existing routed copper and configured rules; no refill, ERC, or schematic parity proof"
        else:
            report["checks"].append({"name": "pcb-drc", "status": "blocked", "reason": "kicad-cli unavailable"})

        with (ROOT / "rev-e/electronics/BOM.csv").open(newline="") as f:
            bom = list(csv.DictReader(f))
        with (ROOT / "rev-e/assembly/sourcing.csv").open(newline="") as f:
            sourcing = list(csv.DictReader(f))
        missing = sorted({row["MPN"] for row in bom} - {row["MPN"] for row in sourcing})
        report["checks"].append({"name": "bom-sourcing-parity", "status": "fail" if missing else "pass", "missing_exact_mpns": missing,
                                  "scope": "Exact MPN membership only; no availability or electrical interchangeability check"})
        probe = run("geometry-dependencies", [args.geometry_python, "-c", "import numpy,trimesh,manifold3d; print('Geometry imports available')"])
        if probe["status"] == "pass":
            run("keys-geometry", [args.geometry_python, "rev-e/mechanical/check_keys.py"], timeout=180)
        else:
            report["checks"].append({"name": "keys-geometry", "status": "blocked", "reason": "Missing geometry dependencies; historical results are not a fresh pass"})
        report["checks"].extend([
            {"name": "esp32-target-build", "status": "not-run", "reason": "Separate toolchain/dependency restoration required"},
            {"name": "hardware-integration", "status": "not-run", "reason": "No assembled hardware exercised"},
            {"name": "electrical-simulation", "status": "not-run", "reason": "No qualified power simulation in inherited baseline"},
        ])
    report["input_changes"] = [str(p.relative_to(ROOT)) for p in inputs if digest(p) != report["input_sha256"][str(p.relative_to(ROOT))]]
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    report["release_ready"] = False
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Report:", output / "report.json")
    return int(bool(report["input_changes"]) or any(c["status"] != "pass" for c in report["checks"]))


if __name__ == "__main__":
    sys.exit(main())
