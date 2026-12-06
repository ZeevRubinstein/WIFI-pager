#!/usr/bin/env python3
"""Run existing firmware host checks and the real Mac backend checks."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    checks = []

    def run(name, command, timeout=180):
        try:
            result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, timeout=timeout)
            log, code = result.stdout, result.returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            log, code = str(error), 1
        (output / (name + '.log')).write_text(log)
        checks.append({'name': name, 'exit_code': code})
        print(name + ': ' + ('pass' if code == 0 else 'FAIL'), flush=True)
        return code == 0

    for name in ('keys', 'power', 'power_monitor'):
        binary = output / name
        if run(name + '-compile', ['c++', '-std=c++11',
                                  'firmware/tests/' + name + '.cpp', '-o', str(binary)]):
            run(name, [str(binary)])
    run('provision', [sys.executable, 'firmware/tests/provision_test.py'])
    for name, script in [('usb-control', 'usb_power.py'), ('off-control', 'off_power.py')]:
        run(name, [sys.executable, 'verify/' + script, '--output', str(output / (name + '.json'))])
    run('backend', [sys.executable, 'verify/backend_check.py', '--output', str(output / 'backend')], 400)
    passed = len(checks) == 10 and all(c['exit_code'] == 0 for c in checks)
    (output / 'report.json').write_text(json.dumps({
        'status': 'pass' if passed else 'fail',
        'finished_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Host firmware logic and Mac API; not target MCU or hardware qualification',
        'checks': checks}, indent=2) + '\n')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
