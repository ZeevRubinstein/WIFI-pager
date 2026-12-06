"""Bounded numerical experiment; never edits accepted models or PCB/firmware.

All binary behavioral decisions are regularized with the same tanh width.
Original RC networks, thresholds, device models and the external bench remain.
Tanh has nonzero tails and smoothing hysteresis feedback can shift its effective
trip points. See the pre-run contract; completion is not silicon qualification.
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
CONTRACT = HERE / 'u10-cascade-contract.json'
sys.path.insert(0, str(HERE.parents[1] / 'proof'))
import spice


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def replace_card(text, name, expression):
    pattern = r'(?m)^' + re.escape(name) + r'\s+([^\n]+)(?:\n\+[^\n]*)*'
    hits = list(re.finditer(pattern, text))
    assert len(hits) == 1, (name, len(hits))
    hit = hits[0]
    tokens = hit.group(0).split()
    assert tokens[3].upper() == 'VALUE', hit.group(0)
    new = f'{name} {tokens[1]} {tokens[2]} VALUE {{ {expression} }}'
    return text[:hit.start()] + new + text[hit.end():]


def port(original, width, model_kind):
    s = lambda x: f'U10_NS({x})'
    decisions = {
        'E_U3_ABM1': f'V(VIN)*{s("V(ON_INT)-0.5")}',
        'E_U3_ABM2': f'V(VIN)*(1-{s("V(ON_INT)-0.5")})',
        'E_U1_ABM4': f'V(U1_VIN_INT)*(1-{s("V(ON_INT)-0.5")})',
        'E_U1_ABM16': f'V(U1_VIN_INT)*(1-{s("V(ON_INT)-0.5")})',
        'E_U1_ABM3': f'V(U1_VIN_INT)*{s("V(U1_N16088617)-0.5")}',
        'G_U1_ABMII4': f'0.66m*{s("V(VRCP)-0.5")}',
        'E_U1_ABM15': s('V(U1_I_SENSE)-V(U1_N16204888)*0.995') if model_kind == 'parent' else s('V(ILIM)-0.5*0.995'),
        'E_U2_ABM6': f'V(VIN)*{s("V(U2_ON_INT1)-0.5")}',
        'E_U2_ABM5': f'V(VIN)*(1-{s("V(U2_ON_INT1)-0.5")})',
    }
    text = original
    edits = []
    for name, expression in decisions.items():
        text = replace_card(text, name, expression)
        edits.append(name)
    aa, bb = s('V(A)-VTHRESH'), s('V(B)-VTHRESH')
    gates = {
        'AND2_BASIC_GEN': f'{aa}*{bb}',
        'INV_BASIC_GEN': f'(1-{aa})',
        'BUF_BASIC_GEN': aa,
        'NOR2_BASIC_GEN': f'(1-{aa})*(1-{bb})',
    }
    for name, expression in gates.items():
        pattern = r'(?is)(\.SUBCKT ' + name + r'[^\n]*\n)(.*?)(\.ENDS ' + name + r')'
        match = re.search(pattern, text)
        assert match, name
        body = replace_card(match.group(2), 'E_ABMGATE', f'VSS+(VDD-VSS)*({expression})')
        assert 'RINT YINT Y 1\nCINT Y 0 1n\n' in body
        text = text[:match.start(2)] + body + text[match.end(2):]
        edits.append(name + '/E_ABMGATE')
    text = replace_card(text, 'EHYS', f'-V(HYS)*{s("V(1)-VTHRESH")}')
    text = replace_card(text, 'EOUT', f'VSS+(VDD-VSS)*{s("V(INP2)-V(INM1)")}')
    edits.extend(['COMPHYS_BASIC_GEN/EHYS', 'COMPHYS_BASIC_GEN/EOUT'])
    assert len(edits) == 15
    insert = '* Numerical experiment only; tanh has bounded nonzero tails.\n' + f'.func U10_NS(x) {{ 0.5*(1+tanh(x/{width:.12g})) }}\n'
    text = text.replace('.SUBCKT TPS22950_TRANS', insert + '.SUBCKT TPS22950_TRANS', 1)
    return text, edits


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
    out = HERE / 'u10-cascade-serialized-trial' / f'{a.model}-w{a.width:g}-{a.method}-s{a.step:g}'
    out.mkdir(parents=True, exist_ok=False)
    olddeck = HERE / 'u10-solver-comparison' / f'baseline47-{a.model}-startup/test.cir'
    deck = olddeck.read_text()
    includes = re.findall(r'^\.include "([^"]+)"', deck, re.M)
    assert len(includes) == 2
    original = Path(includes[0])
    model, changed_cards = port(original.read_text(), a.width, a.model)
    (out / 'model.lib').write_text(model)
    (out / 'model.patch').write_text(''.join(difflib.unified_diff(original.read_text().splitlines(True), model.splitlines(True), fromfile=str(original), tofile=str(out/'model.lib'))))
    deck = deck.replace(str(original), str(out/'model.lib'))
    assert deck.count('.options method=gear reltol=.0005') == 1
    deck = deck.replace('.options method=gear reltol=.0005', f'.options method={a.method} reltol=.0005')
    assert 'C_U2_C1         0 U2_CAP  1n IC=0' in original.read_text()
    assert 'C_U2_C6         0 U2_N14682998  1n IC=0' in original.read_text()
    deck = deck.replace('.save all', '.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n.save all')
    (out/'test.cir').write_text(deck)
    spice.LIB = TOOLS / 'install-baseline/lib/libngspice.0.dylib'
    inputs = {str(p):sha(p) for p in [Path(__file__), CONTRACT, original, olddeck, Path(includes[1]), spice.LIB, Path(spice.__file__)]}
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
