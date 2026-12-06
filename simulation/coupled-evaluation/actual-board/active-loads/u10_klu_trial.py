"""Test explicit zero initial states already declared in the original U10 model.

Only BUF_BASIC_GEN's ideal comparator is changed, inside +/- width volts.
Its 0.5 V threshold and original 1 ohm / 1 nF network remain. No circuit value,
ILIM law, solver tolerance or board/firmware artifact is changed by this runner.
Smoothing is NOT a known silicon characteristic or a qualification shortcut.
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

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
TOOLS=ROOT/'.tools/ngspice-retry-review'
sys.path.insert(0,str(HERE.parents[1]/'proof'))
import spice

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def port(original,width):
    pattern=r'(\.SUBCKT BUF_BASIC_GEN[^\n]*\n)(.*?)(\.ENDS BUF_BASIC_GEN)'
    match=re.search(pattern,original,re.S);assert match
    body=match.group(2)
    x=f'((V(A)-VTHRESH)/{width:g})'
    val=f'IF(V(A)<=VTHRESH-{width:g},0,IF(V(A)>=VTHRESH+{width:g},1,0.5+0.75*{x}-0.25*{x}*{x}*{x}))'
    replacement='* Numerical regularization only; identity outside stated microvolt band.\n'+f'E_ABMGATE YINT 0 VALUE {{VSS+(VDD-VSS)*({val})}}\n'
    changed,n=re.subn(r'E_ABMGATE[^\n]*\n\+[^\n]*\n',replacement,body)
    assert n==1
    assert 'RINT YINT Y 1\nCINT Y 0 1n\n' in changed
    return original[:match.start(2)]+changed+original[match.end(2):]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--model',choices=['parent','pin','smooth'],required=True)
    ap.add_argument('--width',type=float,required=True)
    ap.add_argument('--method',choices=['gear','trap'],default='gear')
    ap.add_argument('--step',type=float,default=2.5e-7)
    ap.add_argument('--wall',type=int,default=45)
    ap.add_argument('--initial',choices=['declared','op'],default='declared')
    a=ap.parse_args();assert 0<=a.width<=1e-6
    out=HERE/'u10-klu-trial'/f'{a.model}-{a.initial}-w{a.width:g}-{a.method}-s{a.step:g}'
    out.mkdir(parents=True,exist_ok=False)
    old=HERE/'u10-solver-comparison'/f'baseline47-{a.model}-startup'
    olddeck=old/'test.cir';deck=olddeck.read_text()
    includes=re.findall(r'^\.include "([^"]+)"',deck,re.M)
    assert len(includes)==2
    original=Path(includes[0]);model=port(original.read_text(),a.width) if a.width else original.read_text()
    (out/'model.lib').write_text(model)
    (out/'model.patch').write_text(''.join(difflib.unified_diff(original.read_text().splitlines(True),model.splitlines(True),fromfile=str(original),tofile=str(out/'model.lib'))))
    deck=deck.replace(str(original),str(out/'model.lib'))
    deck=deck.replace('.options method=gear reltol=.0005',f'.options method={a.method} reltol=.0005')
    assert 'C_U2_C1         0 U2_CAP  1n IC=0' in original.read_text()
    assert 'C_U2_C6         0 U2_N14682998  1n IC=0' in original.read_text()
    if a.initial=='declared':deck=deck.replace('.save all','.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n.save all')
    (out/'test.cir').write_text(deck)
    spice.LIB=TOOLS/'install-baseline/lib/libngspice.0.dylib'
    inputs={str(p):sha(p) for p in [Path(__file__),original,olddeck,Path(includes[1]),spice.LIB,Path(spice.__file__)]}
    for p in (spice.LIB.parent/'ngspice').glob('*.cm'):inputs[str(p)]=sha(p)
    (out/'scripts').mkdir();(out/'scripts/spinit').write_text('* empty comparison startup\n')
    (out/'.spiceinit').write_text('* empty comparison user startup\n')
    os.environ['SPICE_LIB_DIR']=str(out);os.environ['SPICE_USERINIT_DIR']=str(out);os.chdir(out)
    r=dict(settings=vars(a),inputs=inputs,completed=False,model_sha256=sha(out/'model.lib'),
           scope='Component/model numerical experiment; no MCU/U4/full-board run or silicon validation.')
    started=time.monotonic();s=spice.Spice();s.cmd('set klu')
    def finish():
        r['wall_s']=time.monotonic()-started
        (out/'solver.log').write_text('\n'.join(s.lines)+'\n')
        (out/'result.json').write_text(json.dumps(r,indent=2)+'\n')
        print(json.dumps({'case':out.name,**{k:r.get(k) for k in ['completed','end_s','points','error','wall_s']}}),flush=True)
    def timeout():r['error']='Watchdog expired; not a proven convergence failure';finish();os._exit(124)
    timer=threading.Timer(a.wall,timeout);timer.daemon=True;timer.start()
    try:
        s.load(deck);s.cmd(f'tran {a.step:g} .014 0 {a.step:g}')
        names={'t':'time','vin':'v(n_vbus_raw)','out':'v(n_vbus)','ilim':'v(n_usb_ilim)',
               'gate':'v(n_chg_en2)','isense_a':'v(xu10.u1_i_sense)',
               'cap':'v(xu10.u2_cap)','on':'v(xu10.on_int)',
               'delay_node':'v(xu10.u2_n14682998)','buffer_drive':'v(xu10.x_u2_u43.yint)','input_a':'i(vsource)'}
        trace={}
        for k,name in names.items():
            p=s.lib.ngGet_Vec_Info(name.encode());assert p and p.contents.real,name
            v=p.contents;trace[k]=[v.real[i] for i in range(v.length)]
        assert all(len(v)==len(trace['t']) and all(map(math.isfinite,v)) for v in trace.values())
        if a.initial=='declared':assert abs(trace['cap'][0])<1e-12 and abs(trace['delay_node'][0])<1e-12
        r['declared_initial_states_honored']=a.initial=='declared'
        assert any('Using KLU as Direct Linear Solver' in x for x in s.lines)
        r.update(end_s=trace['t'][-1],points=len(trace['t']),completed=abs(trace['t'][-1]-.014)<=1e-12,
                 extrema={k:[min(v),max(v)] for k,v in trace.items() if k!='t'})
        with gzip.open(out/'trace.json.gz','wt') as f:json.dump(trace,f)
    except Exception as exc:r['error']=repr(exc)
    finally:
        timer.cancel();r['unchanged_inputs']=all(sha(Path(p))==h for p,h in inputs.items());assert r['unchanged_inputs'];finish()
    return 0 if r['completed'] else 2

if __name__=='__main__':sys.exit(main())
