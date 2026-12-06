"""Diagnose the rejected U10 extension; never promote a run on convergence alone.

Reuses an existing component deck. The default keeps byte-identical IC/Q3
models and varies only integration method/step. An explicit optional limiter
equation trial records its diff; Q3 and external circuitry stay intact.
Captures the actual ILIM
branch currents by Ohm's law so capacitive switching cannot be mistaken for
an external resistor change. This is not firmware or whole-board validation.
"""
import argparse
import difflib
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from circuit import Spice, VALUES, node

ap = argparse.ArgumentParser()
ap.add_argument('--gain', type=float, default=1)
ap.add_argument('--initial-rlim', type=float, default=19100)
ap.add_argument('--load', type=float, default=1)
ap.add_argument('--q3', choices=['switch', 'mos'], default='switch')
ap.add_argument('--method', choices=['trap', 'gear'], default='gear')
ap.add_argument('--step', type=float, default=1e-6)
ap.add_argument('--wall', type=int, default=45)
ap.add_argument('--limiter', choices=['original', 'limit-feedforward'], default='original')
a = ap.parse_args()
source_tag = (f'pin-voltage-gain{a.gain:g}-step1e-06-load{a.load:g}'
              f'-init{a.initial_rlim:g}-tau0')
if a.q3 != 'switch':
    source_tag += '-q3' + a.q3
source = HERE / 'u10-pin-feedback' / source_tag
dest = HERE / 'u10-transition-review' / (source_tag + f'-{a.method}-{a.step:g}')
if a.limiter != 'original':
    dest = dest.with_name(dest.name + '-' + a.limiter)
if (dest / 'result.json').exists():
    raise SystemExit('Evidence already exists; choose a new condition rather than overwrite it')
dest.mkdir(parents=True, exist_ok=True)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

deck = (source / 'test.cir').read_text()
inputs = {}
for filename in ['test.cir', 'model.lib', 'q3.lib']:
    inputs[str(source / filename)] = digest(source / filename)
    if filename != 'test.cir':
        (dest / filename).write_bytes((source / filename).read_bytes())
        deck = deck.replace(str(source / filename), str(dest / filename))
if a.limiter == 'limit-feedforward':
    original = (dest / 'model.lib').read_text()
    # Restore the TI current-limit feedforward term rather than feeding the
    # measured output current back with exactly unity gain. At the intended
    # steady limit I=I_limit and V(ILIM)=Vref, both equations have the same
    # operating point. Transient equivalence is NOT assumed or claimed.
    corrected, count = re.subn(
        r'^(G_U1_ABMII3[^\n]*MAX\(0,MIN\(2,)V\(U1_I_SENSE\)(\+[^\n]*)$',
        r'\1V(U1_N16204888)\2', original, flags=re.M)
    assert count == 1
    (dest / 'model.lib').write_text(corrected)
    (dest / 'model.patch').write_text(''.join(difflib.unified_diff(
        original.splitlines(True), corrected.splitlines(True),
        fromfile=str(source / 'model.lib'), tofile=str(dest / 'model.lib'))))
deck, n = re.subn(r'^\.options method=trap reltol=\.0005$',
                 f'.options method={a.method} reltol=.0005', deck, flags=re.M)
assert n == 1
(dest / 'test.cir').write_text(deck)
s = Spice()
started = time.monotonic()
r = {'scope': 'Rejected U10 extension component diagnostic, not integration',
     'completed': False, 'inputs': inputs, 'settings': vars(a),
     'model_changed': a.limiter != 'original', 'reltol': .0005,
     'candidate_model_sha256': digest(dest / 'model.lib')}

def finish():
    r['wall_s'] = time.monotonic() - started
    (dest / 'solver.log').write_text('\n'.join(s.lines))
    (dest / 'result.json').write_text(json.dumps(r, indent=2) + '\n')
    print(json.dumps({'case': dest.name, **{k:r.get(k) for k in
          ['completed', 'end_s', 'points', 'error', 'wall_s', 'pin_kcl_max_a']}}), flush=True)

def watchdog():
    r['error'] = f'{a.wall}s watchdog; not classified as convergence failure'
    finish()
    os._exit(124)

timer = threading.Timer(a.wall, watchdog)
timer.daemon = True
timer.start()
try:
    s.load(deck)
    s.cmd(f'tran {a.step:g} .014 0 {a.step:g}')
    def vec(name):
        ptr = s.lib.ngGet_Vec_Info(name.encode())
        if not ptr or not ptr.contents.length:
            raise ValueError('Missing simulation vector ' + name)
        v = ptr.contents
        return [v.real[i] for i in range(v.length)]
    trace = {'t': vec('time')}
    for label, name in {
        'vin': 'v(' + node('VBUS_RAW') + ')', 'out': 'v(' + node('VBUS') + ')',
        'ilim': 'v(' + node('USB_ILIM') + ')', 'q3_drain': 'v(' + node('USB_ILIM_HIGH') + ')',
        'gate': 'v(' + node('CHG_EN2') + ')', 'r_inferred': 'v(xu10.u1_rlim_val)',
        'limit_a': 'v(xu10.u1_n16204888)', 'isense_a': 'v(xu10.u1_i_sense)',
        'mirror_scale': 'v(xu10.u1_n16204226)', 'ilim_ref': 'v(xu10.u1_ilim_ref)',
        'limit_bypass_control': 'v(xu10.u1_isc)', 'input_a': 'i(vsource)',
    }.items():
        trace[label] = vec(name)
    assert VALUES['R80'] == '19.1k' and VALUES['R81'] == '1.21k'
    trace['r80_a'] = [v / 19100 for v in trace['ilim']]
    trace['r81_a'] = [(v - d) / 1210 for v, d in zip(trace['ilim'], trace['q3_drain'])]
    trace['mirror_a'] = [i / k for i, k in zip(trace['isense_a'], trace['mirror_scale'])]
    trace['pin_kcl_a'] = [m - x - y for m, x, y in
                          zip(trace['mirror_a'], trace['r80_a'], trace['r81_a'])]
    times = trace['t']
    r.update(completed=abs(times[-1] - .014) < a.step, end_s=times[-1], points=len(times),
             pin_kcl_max_a=max(abs(x) for x in trace['pin_kcl_a']))
    r['windows'] = []
    for label, lo, hi in [('low', .0015, .0019), ('high', .004, .0059),
                          ('low-again', .007, .0079), ('unplugged', .0095, .0099),
                          ('replug-low', .0108, .01099), ('replug-high', .013, .0139)]:
        indices = [i for i, t in enumerate(times) if lo <= t <= hi]
        if indices:
            r['windows'].append({'label': label, **{k: {
                'min': min(v[i] for i in indices), 'max': max(v[i] for i in indices),
                'mean': sum(v[i] for i in indices) / len(indices)}
                for k, v in trace.items() if k != 't'}})
    r['tail'] = [{k: v[i] for k, v in trace.items()} for i in range(max(0, len(times)-8), len(times))]
    r['extrema'] = {k: [min(v), max(v)] for k, v in trace.items() if k != 't'}
    with gzip.open(dest / 'trace.json.gz', 'wt') as f:
        json.dump(trace, f)
except Exception as exc:
    r['error'] = repr(exc)
finally:
    timer.cancel()
    finish()
sys.exit(0 if r['completed'] else 2)
