"""Equal-work default-mode regression comparison, isolated from pager firmware."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import platform
import re
import signal
import statistics
import subprocess
import time

HERE = Path(__file__).resolve().parent
COUPLED = HERE.parents[2]
SOURCE = COUPLED/'esp32sim'
OUT = HERE/'feature-off'
TIMEOUT = 240
BIN = {'base': HERE/'base-target/release', 'candidate': HERE/'engine/target/release'}
SHA = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
WORK = {'hello': ('esp32sim', 'none'), 'c3-hello': ('esp32sim-c3', 'none'),
        'c6-hello': ('esp32sim-c6', 'none'), 'pocket-tank': ('esp32sim', 'waveshare-amoled18-v2')}


def arguments(name):
    manifest = SOURCE/'web/wasm/fw'/f'{name}.json'
    spec = json.loads(manifest.read_text())
    args = ['--boot', 'rom', '--board', WORK[name][1], '--flash-mb', str(spec['flash_mb'])]
    if WORK[name][0] == 'esp32sim':
        args += ['--psram-mb', str(spec['psram_mb'])]
    inputs = {str(manifest.relative_to(COUPLED)): SHA(manifest)}
    for key, value in spec['files'].items():
        path = COUPLED/'roms'/value if key == 'rom' else SOURCE/'web/wasm/fw'/value
        inputs[str(path.relative_to(COUPLED))] = SHA(path)
        args += ['--'+key, str(path)]
    if name == 'pocket-tank':
        model = HERE/'assets/model_q4.bin'
        assert SHA(model) == 'b200bf87c78dc85c4d727f68941ac0b83cced9827037cc169cd2122d71002c2a'
        args += ['--flash-at', '0x290000='+str(model)]
        inputs[str(model.relative_to(COUPLED))] = SHA(model)
    return args+['--max-seconds', '30', '--no-dump'], inputs


def run(name, side, index, args):
    stem = OUT/f'{name}-{index}-{side}'
    command = ['/usr/bin/time', '-p', str(BIN[side]/WORK[name][0]), *args]
    with stem.with_suffix('.stdout').open('wb') as out, stem.with_suffix('.stderr').open('wb') as err:
        start = time.monotonic()
        proc = subprocess.Popen(command, stdout=out, stderr=err, start_new_session=True)
        try:
            code = proc.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            # /usr/bin/time is a wrapper; terminate its whole isolated group.
            # Do not hash output until the emulator can no longer append to it.
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                pass
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            code = 'timeout'
        wall = time.monotonic()-start
    text = stem.with_suffix('.stderr').read_text(errors='strict')
    match = re.search(r'\[emu\] stop: (.+?) — (.+?) insns in [\d.]+s wall = [\d.]+ Minsn/s; emulated ([\d.]+)s \((\d+) cycles\); (\d+) exceptions, (\d+) interrupts', text)
    cpu = re.search(r'^user\s+([\d.]+)$', text, re.M)
    item = dict(workload=name, side=side, repetition=index, returncode=code, wall_s=wall,
                user_s=float(cpu[1]) if cpu else None, work=match.groups() if match else None,
                stdout_sha256=SHA(stem.with_suffix('.stdout')), stderr_sha256=SHA(stem.with_suffix('.stderr')))
    with (OUT/'samples.jsonl').open('a') as file:
        file.write(json.dumps(item)+'\n')
    print(json.dumps(item), flush=True)
    assert code == 0 and match and cpu, item
    assert float(match[3]) >= 30, item
    return item


def main():
    global OUT, TIMEOUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='feature-off')
    parser.add_argument('--workload', choices=list(WORK), action='append')
    parser.add_argument('--timeout', type=int, default=240)
    options = parser.parse_args()
    assert Path(options.output).name == options.output and options.timeout > 0
    OUT = HERE/options.output
    TIMEOUT = options.timeout
    OUT.mkdir(exist_ok=False)
    plans = {name: arguments(name) for name in (options.workload or WORK)}
    contract = dict(base_commit='357b0e542dfe97d4c62ec4a15c01c4969164448c', simulated_seconds=30,
                    timeout_seconds=TIMEOUT, timeout_handling='isolated process group terminated before hashing',
                    driver_sha256=SHA(Path(__file__)),
                    repetitions=3, order='alternating base/candidate then candidate/base; no warmup exclusions',
                    correctness='Exact stdout bytes and stop/instruction/cycle/exception/interrupt fields for every sample',
                    performance='Report median user CPU and ratio, no preselected pass threshold; small sample on shared Mac',
                    timing_enabled=False, architecture=platform.machine(), platform=platform.platform(),
                    inputs={name: value[1] for name, value in plans.items()},
                    binary_hashes={side: {binary: SHA(folder/binary) for binary in sorted(set(x[0] for x in WORK.values()))} for side, folder in BIN.items()},
                    commands={name: args for name,(args, _) in plans.items()})
    # Normalize paths only in the published command receipt, not the execution.
    contract['commands'] = {n: [a.replace(str(COUPLED), '$COUPLED') for a in args] for n,args in contract['commands'].items()}
    (OUT/'contract.json').write_text(json.dumps(contract, indent=2)+'\n')
    results = {}
    for name, (args, _) in plans.items():
        samples = []
        for index in range(3):
            order = ['base', 'candidate'] if index % 2 == 0 else ['candidate', 'base']
            for side in order:
                samples.append(run(name, side, index, args))
        exact = len({s['stdout_sha256'] for s in samples}) == 1 and len({tuple(s['work']) for s in samples}) == 1
        med = {side: statistics.median(s['user_s'] for s in samples if s['side'] == side) for side in BIN}
        results[name] = dict(exact_work_and_stdout=exact, median_user_s=med,
                             candidate_over_base=med['candidate']/med['base'], samples=samples)
    report = dict(status='PASS' if all(r['exact_work_and_stdout'] for r in results.values()) else 'FAIL', results=results,
                  scope='Default-mode regression only; neither pager circuit nor timed-mode physical calibration.')
    (OUT/'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:{x:y for x,y in v.items() if x!='samples'} for k,v in results.items()}, indent=2))
    assert report['status'] == 'PASS'


if __name__ == '__main__':
    main()
