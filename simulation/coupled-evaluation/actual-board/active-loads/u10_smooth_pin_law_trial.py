"""Experimental differentiable ILIM pin-law trial. Never promotes itself to the pager model.

The DC resistor equation does not identify the internal transient transfer
function. This trial tests a stated hypothesis, not a silicon-validated model.
It retains TI's PMOS, gate drive, current-limit bypass delay and reverse block,
and the actual R80/R81/Q3/capacitor network. No GPIO-dependent current shortcut.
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

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from circuit import Spice, VALUES, node


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--gain',type=float,default=1.)
    ap.add_argument('--epsilon',type=float,default=1e-9)
    ap.add_argument('--step',type=float,default=1e-6)
    ap.add_argument('--method',choices=['trap','gear'],default='trap')
    ap.add_argument('--wall',type=int,default=45)
    a=ap.parse_args()
    dest=HERE/'u10-smooth-pin-law-trial'/f'gain{a.gain:g}-eps{a.epsilon:g}-{a.method}-step{a.step:g}'
    if dest.exists(): raise SystemExit('Refusing to overwrite an existing trial')
    dest.mkdir(parents=True)
    parent=HERE/'reference-review/U10-table-port.lib'
    old_deck=HERE/'u10-transition-review/pin-voltage-gain1-step1e-06-load1-init19100-tau0-trap-1e-06/test.cir'
    old_q3=old_deck.with_name('q3.lib')
    inputs={str(p):digest(p) for p in [parent,old_deck,old_q3,Path(__file__)]}
    original=parent.read_text(); model=original
    # TI's 2020 table knots give I_limit*R/K = 0.5 V at 624,1190,2300
    # ohm (0.49878 V at 20500 ohm). A constant 0.5 V comparator and this
    # nonlinear sense-current law reproduce the Rev B DC equation. They are
    # a modelling hypothesis, not a published silicon pin characteristic.
    # Epsilon regularizes the fractional-power derivative at I=0. No time
    # constant is added. It must be reduced and compared, not tuned to pass.
    # Smooth odd extension: zero pin current at I=0; finite, continuous
    # derivative; preserves the original TI mirror's signed-current behavior.
    # For positive I >> epsilon this tends to the same DC power law. Reverse
    # pin behavior is not specified by TI; this is still an experimental law.
    current=f'0.0005*V(U1_I_SENSE)*POW(V(U1_I_SENSE)*V(U1_I_SENSE)+{a.epsilon*a.epsilon:g},(1/1.072-1)/2)/POW(1.18,1/1.072)'
    model,n=re.subn(r'^G_U1_ABMII2[^\n]+$',
        '* EXPERIMENTAL inferred pin law; not TI-approved or transient-qualified.\n'
        f'B_U1_PIN_CURRENT U1_PIN_CURRENT 0 V={{{current}}}\n'
        'G_U1_ABMII2 0 ILIM U1_PIN_CURRENT 0 1',model,flags=re.M)
    assert n==1
    model,n=re.subn(r'^G_U1_ABMII3[^\n]+$',
        f'G_U1_ABMII3 U1_VSINT VOUT VALUE {{MAX(0,MIN(3.5,V(U1_I_SENSE)+{a.gain:g}*(0.5-V(ILIM,GND))))}}',model,flags=re.M)
    assert n==1
    model,n=re.subn(r'E_U1_ABM15[^\n]+\n\+[^\n]+',
        'E_U1_ABM15 U1_N16150229 0 VALUE {IF(V(ILIM,GND)>0.5*0.995,1,0)}',model)
    assert n==1
    (dest/'model.lib').write_text(model)
    (dest/'model.patch').write_text(''.join(difflib.unified_diff(original.splitlines(True),model.splitlines(True),fromfile=str(parent),tofile=str(dest/'model.lib'))))
    (dest/'q3.lib').write_bytes(old_q3.read_bytes())
    deck=old_deck.read_text()
    deck=re.sub(r'^\.include "[^\n]+/model.lib"',f'.include "{dest}/model.lib"',deck,flags=re.M)
    deck=re.sub(r'^\.include "[^\n]+/q3.lib"',f'.include "{dest}/q3.lib"',deck,flags=re.M)
    deck=deck.replace('.options method=trap reltol=.0005',f'.options method={a.method} reltol=.0005')
    (dest/'test.cir').write_text(deck)
    s=Spice(); started=time.monotonic()
    r=dict(status='EXPERIMENTAL PIN-LAW HYPOTHESIS; NOT INTEGRATION QUALIFIED',completed=False,
           inputs=inputs,settings=vars(a),model_sha256=digest(dest/'model.lib'),
           component_scope='Actual U10/R80/R81/Q3/C80/C20 topology, bench GPIO/source/load; no MCU or U4 execution',
           limitations=['DC equation does not establish ILIM pin transfer or comparator voltage over operating conditions.',
                        '0.5 V inferred from original TI model knots, not a datasheet-guaranteed pin threshold.',
                        'Q3 constant capacitances remain authored approximations.',
                        'No thermal/retry/whole-board/firmware/hardware qualification.',
                        'Legacy RLIM tables remain unused by the new limiting path; no resistance inference is used.'])
    def finish():
        r['wall_s']=time.monotonic()-started
        (dest/'solver.log').write_text('\n'.join(s.lines))
        (dest/'result.json').write_text(json.dumps(r,indent=2)+'\n')
        print(json.dumps({'case':dest.name,**{k:r.get(k) for k in ['completed','end_s','points','error','wall_s','pin_kcl_max_a']}}),flush=True)
    def watchdog():
        r['error']=f'{a.wall}s watchdog; not classified as convergence failure';finish();os._exit(124)
    timer=threading.Timer(a.wall,watchdog);timer.daemon=True;timer.start()
    try:
        s.load(deck);s.cmd(f'tran {a.step:g} .014 0 {a.step:g}')
        def vec(name):
            p=s.lib.ngGet_Vec_Info(name.encode())
            if not p or not p.contents.length: raise ValueError('Missing vector '+name)
            v=p.contents; return [v.real[i] for i in range(v.length)]
        trace={'t':vec('time')}
        for label,name in {'vin':'v('+node('VBUS_RAW')+')','out':'v('+node('VBUS')+')',
            'ilim':'v('+node('USB_ILIM')+')','q3_drain':'v('+node('USB_ILIM_HIGH')+')',
            'gate':'v('+node('CHG_EN2')+')','isense_a':'v(xu10.u1_i_sense)',
            'pin_current_a':'v(xu10.u1_pin_current)','bypass_control':'v(xu10.u1_isc)',
            'input_a':'i(vsource)'}.items(): trace[label]=vec(name)
        assert VALUES['R80']=='19.1k' and VALUES['R81']=='1.21k'
        trace['r80_a']=[x/19100 for x in trace['ilim']]
        trace['r81_a']=[(v-d)/1210 for v,d in zip(trace['ilim'],trace['q3_drain'])]
        trace['pin_kcl_a']=[m-x-y for m,x,y in zip(trace['pin_current_a'],trace['r80_a'],trace['r81_a'])]
        ts=trace['t']; r.update(completed=abs(ts[-1]-.014)<a.step,end_s=ts[-1],points=len(ts),
                               pin_kcl_max_a=max(abs(x) for x in trace['pin_kcl_a']))
        r['windows']=[]
        for label,lo,hi in [('low',.0015,.0019),('high',.004,.0059),('low-again',.007,.0079),
                           ('unplugged',.0095,.0099),('replug-low',.0108,.01099),('replug-high',.013,.0139)]:
            ix=[i for i,t in enumerate(ts) if lo<=t<=hi]
            if ix: r['windows'].append({'label':label,**{k:{'min':min(v[i] for i in ix),'max':max(v[i] for i in ix),
                         'mean':sum(v[i] for i in ix)/len(ix)} for k,v in trace.items() if k!='t'}})
        r['extrema']={k:[min(v),max(v)] for k,v in trace.items() if k!='t'}
        r['tail']=[{k:v[i] for k,v in trace.items()} for i in range(max(0,len(ts)-5),len(ts))]
        with gzip.open(dest/'trace.json.gz','wt') as f: json.dump(trace,f)
    except Exception as exc: r['error']=repr(exc)
    finally:
        timer.cancel()
        assert all(digest(Path(p))==h for p,h in inputs.items())
        finish()
    return 0 if r['completed'] else 2


if __name__=='__main__': sys.exit(main())
