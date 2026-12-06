"""Isolated engine comparison; does not replace the accepted simulator/model.

U10 cases reuse saved circuit/model inputs byte-for-byte. The parent controls
replace only the U10 model include with the TI TABLE port. The upstream circuit
is a solver regression test, never pager integration evidence.
"""
import argparse
import ctypes as C
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT / '.tools/ngspice-retry-review'
sys.path.insert(0, str(HERE.parents[1] / 'proof'))
import spice


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--engine', choices=['installed44', 'baseline47', 'retry47'], required=True)
    ap.add_argument('--case', choices=['pin-startup', 'pin-replug', 'smooth-startup',
                                      'smooth-control', 'parent-startup', 'parent-control', 'upstream'], required=True)
    ap.add_argument('--wall', type=int, default=60)
    a = ap.parse_args()
    out = HERE / 'u10-solver-comparison' / (a.engine + '-' + a.case)
    out.mkdir(parents=True, exist_ok=False)
    if a.engine != 'installed44':
        install = 'install-baseline' if a.engine == 'baseline47' else 'install-retry'
        spice.LIB = TOOLS / install / 'lib/libngspice.0.dylib'
    engine_inputs = {str(spice.LIB): sha(spice.LIB)}
    for f in sorted((spice.LIB.parent / 'ngspice').glob('*.cm')):
        engine_inputs[str(f)] = sha(f)
    inputs = {str(Path(__file__)): sha(Path(__file__)), str(Path(spice.__file__)): sha(Path(spice.__file__))}
    if a.case == 'upstream':
        source = TOOLS / 'retry-stall.cir'
        deck = source.read_text()
        command = 'run'
        end = 2.
        vectors = {'t': 'time', 'n5': 'v(n5)'}
    else:
        startup = a.case.endswith('startup')
        folder = 'u10-smooth-pin-law-trial' if a.case.startswith('smooth') else 'u10-pin-law-trial'
        run = 'gain1-eps1e-09-gear-step2.5e-07' if startup else 'gain1-eps1e-09-trap-step1e-06'
        source = HERE / folder / run / 'test.cir'
        deck = source.read_text()
        if a.case.startswith('parent'):
            parent = HERE / 'reference-review/U10-table-port.lib'
            deck, n = re.subn(r'^\.include "[^\n]+/model.lib"', f'.include "{parent}"', deck, flags=re.M)
            assert n == 1
        step = 2.5e-7 if startup else 1e-6
        command = f'tran {step:g} .014 0 {step:g}'
        end = .014
        vectors = {'t':'time', 'vin':'v(n_vbus_raw)', 'out':'v(n_vbus)',
                   'ilim':'v(n_usb_ilim)', 'q3_drain':'v(n_usb_ilim_high)',
                   'gate':'v(n_chg_en2)', 'isense_a':'v(xu10.u1_i_sense)',
                   'input_a':'i(vsource)', 'startup_cap':'v(xu10.u2_cap)',
                   'startup_on':'v(xu10.on_int)', 'clamp':'v(xu10.u1_clamp)'}
    inputs[str(source)] = sha(source)
    for name in re.findall(r'^\.include "([^"]+)"', deck, flags=re.M):
        inputs[name] = sha(Path(name))
    (out / 'test.cir').write_text(deck)
    r = {'case': a.case, 'engine': a.engine, 'completed': False, 'inputs': inputs,
         'engine_inputs': engine_inputs, 'deck_sha256': sha(out/'test.cir'), 'command': command,
         'scope': 'Solver isolation only; no firmware, U4 or full-board execution.',
         'model_qualified': False, 'expected_end_s': end}
    started = time.monotonic()
    # Use identical empty startup files on every engine, including the
    # installed library. Avoid importing a user's or build's solver settings.
    (out / 'scripts').mkdir()
    (out / 'scripts/spinit').write_text('* empty comparison startup\n')
    (out / '.spiceinit').write_text('* empty comparison user startup\n')
    os.environ['SPICE_LIB_DIR'] = str(out)
    os.environ['SPICE_USERINIT_DIR'] = str(out)
    os.chdir(out)
    r['startup_files'] = 'Explicit empty spinit and .spiceinit in the result directory.'
    s = spice.Spice()
    r['version'] = s.version
    r['library_initialization_log'] = list(s.lines)

    def save():
        r['wall_s'] = time.monotonic() - started
        (out / 'solver.log').write_text('\n'.join(s.lines) + '\n')
        (out / 'result.json').write_text(json.dumps(r, indent=2) + '\n')
        print(json.dumps({k:r.get(k) for k in ['case','engine','completed','end_s','points','error','wall_s']}), flush=True)

    def timeout():
        r['error'] = f'{a.wall}s watchdog; NOT a proven convergence failure'
        save()
        os._exit(124)

    timer = threading.Timer(a.wall, timeout)
    timer.daemon = True
    timer.start()
    try:
        # Command-line compatibility is set explicitly by Spice.
        s.load(deck)
        s.cmd(command)
        trace = {}
        for label, name in vectors.items():
            p = s.lib.ngGet_Vec_Info(name.encode())
            if not p or not p.contents.length or not p.contents.real:
                raise RuntimeError('Missing vector ' + name)
            v = p.contents
            trace[label] = [v.real[i] for i in range(v.length)]
        t = trace['t']
        finite = all(math.isfinite(x) for values in trace.values() for x in values)
        r.update(end_s=t[-1], points=len(t), all_finite=finite,
                 completed=finite and abs(t[-1]-end) <= 1e-12,
                 extrema={k:[min(v),max(v)] for k,v in trace.items() if k!='t'})
        if a.case != 'upstream':
            r['windows'] = []
            for label, lo, hi in [('low',.0015,.0019),('high',.004,.0059),
                                  ('low-again',.007,.0079),('unplugged',.0095,.0099),
                                  ('replug-low',.0108,.01099),('replug-high',.013,.0139)]:
                ix = [i for i,x in enumerate(t) if lo <= x <= hi]
                if ix:
                    r['windows'].append({'label':label, **{k:sum(v[i] for i in ix)/len(ix)
                                                            for k,v in trace.items() if k!='t'}})
        with gzip.open(out / 'trace.json.gz', 'wt') as f:
            json.dump(trace, f)
        s.cmd('rusage')
    except Exception as exc:
        r['error'] = repr(exc)
    finally:
        timer.cancel()
        r['unchanged_inputs'] = all(sha(Path(p)) == h for p,h in {**inputs, **engine_inputs}.items())
        save()
    return 0 if r['completed'] and r['unchanged_inputs'] else 2


if __name__ == '__main__':
    sys.exit(main())
