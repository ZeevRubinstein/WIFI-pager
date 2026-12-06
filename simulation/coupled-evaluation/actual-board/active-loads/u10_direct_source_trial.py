"""Equivalent behavioral-source experiment; preserves every source expression.

Remove the intermediate unity-source realization of E/G VALUE by using direct
B voltage/current sources. Refuse branch-current references. No smoothing is
introduced here. Existing 10 uV cascade sources are optional diagnostic inputs.
"""
import argparse
import difflib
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
CONTRACT = HERE / 'u10-direct-source-contract.json'
sys.path.insert(0, str(HERE.parents[1] / 'proof'))
import spice


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def port(original, width, model_kind):
    pattern = r'(?m)^([EG]\S+)\s+(\S+)\s+(\S+)\s+VALUE\s*(\{[^\n]*(?:\n\+[^\n]*)*)'
    matches = list(re.finditer(pattern, original))
    expected = 18 if model_kind == 'parent' else 17
    assert len(matches) == expected, (model_kind, len(matches))
    names = {m.group(1).lower() for m in matches}
    for ref in re.findall(r'(?i)\bI\s*\(\s*([^()]+)\s*\)', original):
        assert ref.strip().lower() not in names, ref
    for line in original.splitlines():
        t = line.split()
        if t and t[0][0].upper() in ('F','H'):
            assert len(t)>3 and t[3].lower() not in names, line
    assert not any(name+'_int1' in original.lower() for name in names)
    changed = []
    def replace(m):
        name, positive, negative, expression = m.groups()
        expression = re.sub(r'\n\+\s*', ' ', expression)
        kind = 'V' if name[0]=='E' else 'I'
        changed.append(dict(name=name,positive=positive,negative=negative,kind=kind,expression=expression))
        return f'BDS_{name} {positive} {negative} {kind} = {expression}'
    return re.sub(pattern, replace, original), changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', choices=['parent','pin','smooth'], required=True)
    ap.add_argument('--width', type=float, required=True)
    ap.add_argument('--method', choices=['gear','trap'], default='gear')
    ap.add_argument('--step', type=float, default=2.5e-7)
    ap.add_argument('--wall', type=int, default=60)
    a = ap.parse_args()
    contract = json.loads(CONTRACT.read_text())
    assert a.width in contract['widths_v']
    assert a.step in [contract['primary_maxstep_s'], contract['refinement_maxstep_s']]
    out = HERE / 'u10-direct-source-trial' / f'{a.model}-w{a.width:g}-{a.method}-s{a.step:g}'
    out.mkdir(parents=True, exist_ok=False)
    olddeck = HERE / 'u10-solver-comparison' / f'baseline47-{a.model}-startup/test.cir'
    deck = olddeck.read_text()
    includes = re.findall(r'^\.include "([^"]+)"', deck, re.M)
    assert len(includes) == 2
    decksource = Path(includes[0])
    original = (HERE/'u10-cascade-trial'/f'{a.model}-w1e-05-gear-s2.5e-07/model.lib') if a.width else decksource
    model, changed_cards = port(original.read_text(), a.width, a.model)
    (out / 'model.lib').write_text(model)
    (out / 'model.patch').write_text(''.join(difflib.unified_diff(original.read_text().splitlines(True), model.splitlines(True), fromfile=str(original), tofile=str(out/'model.lib'))))
    deck = deck.replace(str(decksource), str(out/'model.lib'))
    assert deck.count('.options method=gear reltol=.0005') == 1
    deck = deck.replace('.options method=gear reltol=.0005', f'.options method={a.method} reltol=.0005')
    assert 'C_U2_C1         0 U2_CAP  1n IC=0' in original.read_text()
    assert 'C_U2_C6         0 U2_N14682998  1n IC=0' in original.read_text()
    deck = deck.replace('.save all', '.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n.save all')
    (out/'test.cir').write_text(deck)
    spice.LIB = TOOLS / 'install-baseline/lib/libngspice.0.dylib'
    inputs = {str(p):sha(p) for p in [Path(__file__), CONTRACT, original, decksource, olddeck, Path(includes[1]), spice.LIB, Path(spice.__file__)]}
    for p in (spice.LIB.parent/'ngspice').glob('*.cm'):
        inputs[str(p)] = sha(p)
    (out/'scripts').mkdir()
    (out/'scripts/spinit').write_text('* empty experiment startup\n')
    (out/'.spiceinit').write_text('* empty experiment user startup\n')
    os.environ['SPICE_LIB_DIR'] = str(out)
    os.environ['SPICE_USERINIT_DIR'] = str(out)
    os.chdir(out)
    r = dict(settings=vars(a), inputs=inputs, completed=False, phase='loading', model_sha256=sha(out/'model.lib'), changed_cards=changed_cards, scope=contract['scope'])
    started = time.monotonic()
    s = spice.Spice()
    def finish():
        r['wall_s'] = time.monotonic()-started
        (out/'solver.log').write_text('\n'.join(s.lines)+'\n')
        (out/'result.json').write_text(json.dumps(r,indent=2)+'\n')
        print(json.dumps({'case':out.name,**{k:r.get(k) for k in ['completed','end_s','points','error','wall_s']}}), flush=True)
    def timeout():
        r['error'] = 'Simulation watchdog expired; not a proven convergence failure'
        finish()
        os._exit(124)
    timer = threading.Timer(a.wall,timeout)
    timer.daemon = True
    timer.start()
    try:
        s.load(deck)
        s.cmd('listing e')
        r['phase'] = 'solving'
        s.cmd(f'tran {a.step:g} .014 0 {a.step:g}')
        timer.cancel()
        r['solver_wall_s'] = time.monotonic()-started
        r['phase'] = 'extracting'
        names = {'t':'time','vin':'v(n_vbus_raw)','out':'v(n_vbus)',
                 'ilim':'v(n_usb_ilim)','gate':'v(n_chg_en2)','isense_a':'v(xu10.u1_i_sense)',
                 'cap':'v(xu10.u2_cap)','on':'v(xu10.on_int)',
                 'delay_node':'v(xu10.u2_n14682998)','buffer_drive':'v(xu10.x_u2_u43.yint)',
                 'input_a':'i(vsource)','quiescent_drive':'v(xu10.u3_n14549380)',
                 'quiescent_cap':'v(xu10.u3_n14543258)',
                 'limit_compare':'v(xu10.u1_n16150229)','on_comparator':'v(xu10.u2_on_int1)'}
        trace = {}
        for k,name in names.items():
            p = s.lib.ngGet_Vec_Info(name.encode())
            assert p and p.contents.real, name
            v = p.contents
            trace[k] = [v.real[i] for i in range(v.length)]
        assert len(trace['t']) > 1
        assert all(len(v)==len(trace['t']) and all(map(math.isfinite,v)) for v in trace.values())
        assert all(b>a for a,b in zip(trace['t'],trace['t'][1:]))
        assert abs(trace['cap'][0])<1e-12 and abs(trace['delay_node'][0])<1e-12
        r['declared_initial_states_honored'] = True
        r.update(end_s=trace['t'][-1], points=len(trace['t']), completed=abs(trace['t'][-1]-.014)<=1e-12,
                 extrema={k:[min(v),max(v)] for k,v in trace.items() if k!='t'})
        r['phase'] = 'writing'
        with gzip.open(out/'trace.json.gz','wt') as f:
            json.dump(trace,f)
        r['phase'] = 'finished'
    except Exception as exc:
        r['error'] = repr(exc)
    finally:
        timer.cancel()
        r['unchanged_inputs'] = all(sha(Path(p))==h for p,h in inputs.items())
        assert r['unchanged_inputs']
        finish()
    return 0 if r['completed'] else 2


if __name__ == '__main__':
    sys.exit(main())
