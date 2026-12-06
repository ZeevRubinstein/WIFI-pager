#!/usr/bin/env python3
"""Build the Mac renderer and verify backend units, HTTP, TLS and five-device integration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
output = args.output.resolve()
output.mkdir(parents=True, exist_ok=False)
inputs = [p for p in sorted((ROOT / 'api').rglob('*')) if p.is_file() and p.name != '.DS_Store']
inputs += [ROOT / 'verify' / p for p in ('api.mjs', 'https.mjs', 'fleet.mjs', 'backend_check.py')]
def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
report = {'started_utc': datetime.now(timezone.utc).isoformat(), 'source_hashes_before': hashes(),
          'scope': 'Backend only: actual Mac renderer, SQLite, HTTP/TLS and five simulated device clients; no ESP32 execution', 'checks': []}
with tempfile.TemporaryDirectory(prefix='pager-backend-') as tmp:
    work = Path(tmp)
    shutil.copytree(ROOT / 'api', work / 'api', ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
    (work / 'verify').mkdir()
    for name in ('api.mjs','https.mjs','fleet.mjs'):
        shutil.copy2(ROOT / 'verify' / name, work / 'verify' / name)
    env = {k: v for k, v in os.environ.items() if k not in ('CALLER_TOKEN','DEVICE_TOKEN','DEVICES_FILE','LEGACY_DEVICE_ID','TLS_CERT','TLS_KEY','DB','PORT','BIND')}
    checks = [
        ('node-version', ['node','--version']),
        ('renderer-build', ['clang','-fobjc-arc','-framework','Foundation','-framework','CoreText','-framework','CoreGraphics','api/render.m','-o','api/pager-render']),
        ('units', ['node','--test','api/tests/identity.test.mjs','api/tests/migration.test.mjs','api/tests/init-fleet.test.mjs']),
        ('legacy-http', ['node','verify/api.mjs']),
        ('legacy-tls', ['node','verify/https.mjs']),
        ('five-device-http', ['node','verify/fleet.mjs']),
    ]
    for name, command in checks:
        print('Running '+name, flush=True)
        try:
            result = subprocess.run(command, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
            text = result.stdout
            record = {'name': name, 'command': command, 'exit_code': result.returncode, 'status': 'pass' if result.returncode == 0 else 'fail'}
        except subprocess.TimeoutExpired as error:
            partial = error.stdout or b''
            text = partial.decode(errors='replace') if isinstance(partial, bytes) else partial
            record = {'name': name, 'command': command, 'status': 'timeout'}
        (output / (name+'.log')).write_text(text)
        report['checks'].append(record)
        print(name+': '+record['status'], flush=True)
        if name == 'renderer-build':
            if record['status'] != 'pass':
                break
            report['renderer_sha256'] = hashlib.sha256((work / 'api/pager-render').read_bytes()).hexdigest()
report['source_hashes_after'] = hashes()
report['source_unchanged'] = report['source_hashes_before'] == report['source_hashes_after']
report['status'] = 'pass' if len(report['checks']) == 6 and all(r['status'] == 'pass' for r in report['checks']) and report['source_unchanged'] else 'fail'
report['finished_utc'] = datetime.now(timezone.utc).isoformat()
(output / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
print('Backend verification: '+report['status'], flush=True)
raise SystemExit(0 if report['status'] == 'pass' else 1)
