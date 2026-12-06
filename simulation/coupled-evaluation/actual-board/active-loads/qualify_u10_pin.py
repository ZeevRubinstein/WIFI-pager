"""Component qualification using actual U10/R80/R81/Q3/C80 connections.

External source/cable and resistor load are explicit bench boundaries. This is
not claimed to execute the whole board or firmware. Results include failures.
"""
import argparse
import hashlib
import json
import os
import pathlib
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from circuit import Spice, PINS, VALUES, pins, node
from u10_pin_feedback import OUT, build

ap = argparse.ArgumentParser()
ap.add_argument('--step', type=float, default=1e-6)
ap.add_argument('--load', type=float, default=1)
ap.add_argument('--initial-rlim', type=float, default=19100)
ap.add_argument('--tau', type=float, default=0)
ap.add_argument('--gain', type=float, default=5)
ap.add_argument('--q3', choices=['switch','mos'], default='switch')
ap.add_argument('--wall', type=int, default=50)
ap.add_argument('--original-table', action='store_true')
a = ap.parse_args()
model = HERE/'reference-review/U10-table-port.lib' if a.original_table else build(a.tau,a.gain)
tag = ('table-parent' if a.original_table else f'pin-voltage-gain{a.gain:g}') + f'-step{a.step:g}-load{a.load:g}-init{a.initial_rlim:g}-tau{a.tau:g}'
if a.q3!='switch':tag+='-q3'+a.q3
dest = OUT / tag
dest.mkdir(exist_ok=True)
(dest/'model.lib').write_bytes(model.read_bytes())
# Extract unchanged Q3 model without loading unrelated power-device models.
active = (HERE/'models/active.lib').read_text()
q3 = active[active.index('.subckt AO3400A_SWITCH'):]
q3 = q3[:q3.index('.ends')+len('.ends')]
if a.q3=='mos':
    q3='''* Authored continuous low-frequency AO3400A model, not AOS SPICE.
* AOS AO3400A datasheet: Vth typ1.05V; Rds max48/32/26.5mohm
* at Vgs2.5/4.5/10V. KP and series resistances fit these bounds.
* Constant Ciss630p/Crss50p are typical at Vds15V, not a charge model.
* Intended only for Q3's sub-mA resistor-selection branch; no Q2 substitution.
.subckt AO3400A_SWITCH G S D
Mchannel D G S S Q3_LOW_CURRENT
.model Q3_LOW_CURRENT NMOS(level=1 Vto=1.05 Kp=24.63054 Rd=.01 Rs=.01 Is=1n)
Cgs G S 580p
Cgd G D 50p
.ends
'''
(dest/'q3.lib').write_text(q3+'\n')
lines = [
    'U10 actual resistor switching network; component qualification only',
    f'.include "{dest}/model.lib"', f'.include "{dest}/q3.lib"',
    'Vsource supply 0 PWL(0 0 10u 5)', 'Rsource supply cable .15',
    'Vattach attached 0 PWL(0 1 8m 1 8.001m 0 10m 0 10.001m 1)',
    f'Scable cable {node("VBUS_RAW")} attached 0 CABLE',
    '.model CABLE SW(Ron=.001 Roff=1e12 Vt=.5 Vh=.1)',
    'Vgpio gpio 0 PWL(0 0 2m 0 2.01m 3.3 6m 3.3 6.01m 0 11m 0 11.01m 3.3)',
    f'Rgpio gpio {node("CHG_EN2")} 30',
]
for ref in ['R80','R81','C80','C20']:
    lines.append(f'{ref} {pins(ref,[1,2])} {VALUES[ref]}')
lines += [f'XQ3 {pins("Q3",[1,2,3])} AO3400A_SWITCH',
          f'XU10 {pins("U10",["A2","C1","C2","B1","A1","B2"])} TPS22950_TRANS PARAMS: RLIM={a.initial_rlim}',
          f'Rload {node("VBUS")} 0 {a.load}',
          '.options method=trap reltol=.0005', '.save all', '.end']
deck='\n'.join(lines)+'\n'
(dest/'test.cir').write_text(deck)
s=Spice()
r={'scope':'U10 component with actual R80/R81/Q3/C80 nets; explicit bench source/load',
   'completed':False, 'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),
   'step_s':a.step, 'load_ohm':a.load, 'initial_rlim_ohm':a.initial_rlim,'tau_s':a.tau,'feedback_gain':a.gain,
   'q3_model':a.q3}

def finish():
    (dest/'result.json').write_text(json.dumps(r,indent=2)+'\n')
    (dest/'solver.log').write_text('\n'.join(s.lines))
    print(json.dumps({k:v for k,v in r.items() if k not in ['windows','all_signal_extrema']},indent=2),flush=True)

def timeout():
    r['error']=f'{a.wall}s watchdog';finish();os._exit(124)

timer=threading.Timer(a.wall,timeout);timer.daemon=True;timer.start()
try:
    s.load(deck);s.cmd(f'tran {a.step} .014 0 {a.step}')
    def vec(name):
        p=s.lib.ngGet_Vec_Info(name.encode())
        if not p:raise ValueError('missing vector '+name)
        v=p.contents
        return [v.real[i] for i in range(v.length)]
    ts=vec('time')
    signals={k:vec(n) for k,n in {
        'vin':f'v({node("VBUS_RAW")})','out':f'v({node("VBUS")})',
        'ilim':f'v({node("USB_ILIM")})','gate':f'v({node("CHG_EN2")})',
        'r_inferred':'v(xu10.u1_rlim_val)','limit_a':'v(xu10.u1_n16204888)',
        'isense_a':'v(xu10.u1_i_sense)','mirror_scale':'v(xu10.u1_n16204226)',
        'input_a':'i(vsource)'}.items()}
    r.update(completed=abs(ts[-1]-.014)<a.step,end_s=ts[-1],points=len(ts))
    r['windows']=[]
    for label,lo,hi in [('low',.0015,.0019),('high',.004,.0059),
                        ('low-again',.007,.0079),('unplugged',.0095,.0099),
                        ('replug-low',.0108,.01099),('replug-high',.013,.0139)]:
        indices=[i for i,t in enumerate(ts) if lo<=t<=hi]
        if indices:r['windows'].append({'label':label,**{k:{'min':min(v[i] for i in indices),'max':max(v[i] for i in indices),'mean':sum(v[i] for i in indices)/len(indices)} for k,v in signals.items()}})
    stride=max(1,len(ts)//10000)
    (dest/'trace.json').write_text(json.dumps([{'t':ts[i],**{k:v[i] for k,v in signals.items()}} for i in range(0,len(ts),stride)]))
    r['all_signal_extrema']={k:[min(v),max(v)] for k,v in signals.items()}
except Exception as e:r['error']=repr(e)
finally:timer.cancel();finish()
sys.exit(0 if r['completed'] else 2)
