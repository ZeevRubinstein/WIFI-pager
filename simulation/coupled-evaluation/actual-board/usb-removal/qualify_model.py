"""Component-level port qualification. These benches do not replace board tests."""
import pathlib,sys,json,ctypes as C,argparse,hashlib
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
ap=argparse.ArgumentParser();ap.add_argument('--model',choices=['original','port'],required=True);ap.add_argument('--test',choices=['hysteresis','power'],required=True);ap.add_argument('--supply',type=float,default=5);ap.add_argument('--ramp-us',type=float,default=100);args=ap.parse_args()
model=HERE/'TLV7041-ngspice.lib' if args.model=='port' else HERE.parent/'models/TLV7041.lib'
tag=f'{args.model}-{args.test}-{args.supply:g}V-{args.ramp_us:g}us'
out=HERE/'qualification';out.mkdir(exist_ok=True)
if args.test=='hysteresis':
 source=f'Vcc vcc 0 {args.supply}\nVin inp 0 PWL(0 .99 10u .99 110u 1.01 210u .99 220u .99)'
 end=.00022;step=2e-8
else:
 r=args.ramp_us*1e-6
 # Three complete off/on cycles, including cold startup with VCC=0.
 pts=[(0,0)]
 for t in [.001,.003,.005]:pts.extend([(t,0),(t+r,5),(t+.001,5),(t+.001+r,0)])
 source='Vcc vcc 0 PWL('+ ' '.join(f'{t:.12g} {v}' for t,v in pts)+')\nVin inp 0 .9'
 end=.007;step=min(r/30,2e-6)
d=f'''TLV7041 numerical-port unit qualification
.include "{model}"
{source}
Vminus inn 0 1
Vpull pull 0 3.3
Rpull pull out 10k
XU4 inp inn out vcc 0 TLV7041
.save v(vcc) v(inp) v(out) i(Vcc) i(Vpull)
.options method=gear reltol=.0001
.end
'''
s=Spice();s.load(d);s.cmd(f'tran {step} {end} 0 {step} uic')
def vector(n):
 v=s.lib.ngGet_Vec_Info(n.encode()).contents
 return [v.real[i] for i in range(v.length)]
result={'model':args.model,'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'test':args.test,'supply':args.supply,'ramp_us':args.ramp_us,'completed':abs(s.value('time')-end)<1e-10}
if result['completed']:
 t=vector('time');v=vector('v(out)');vi=vector('v(inp)');vc=vector('v(vcc)');ip=vector('i(Vpull)');iq=vector('i(Vcc)')
 transitions=[{'t':t[i],'input_v':vi[i],'vcc':vc[i],'rising':v[i]>v[i-1]} for i in range(1,len(t)) if (v[i]>.5*3.3)!=(v[i-1]>.5*3.3)]
 result['transitions']=[x for x in transitions if x['t']>1e-5]
 if args.test=='hysteresis':
  use=[x for x in transitions if x['t']>1e-5]
  result['pass']=len(use)==2 and use[0]['rising'] and not use[1]['rising'] and 1.0039<use[0]['input_v']<1.0043 and .9957<use[1]['input_v']<.9961
 else:
  off=[i for i in range(len(t)) if vc[i]<.01 and t[i]>.0001 and min(abs(t[i]-j) for j in [.001,.003,.005,.002+args.ramp_us*1e-6,.004+args.ramp_us*1e-6,.006+args.ramp_us*1e-6])>1e-5]
  on=[i for i in range(len(t)) if vc[i]>4.99 and min(abs(t[i]-j) for j in [.001+args.ramp_us*1e-6,.003+args.ramp_us*1e-6,.005+args.ramp_us*1e-6])>1e-5]
  result['POR_check_scope']='Settled off state, excludes first 10us of supply edges; retain observed startup transient in full trace.'
  result.update(off_output_min_v=min(v[i] for i in off),off_pullup_current_max_a=max(abs(ip[i]) for i in off),off_supply_current_max_a=max(abs(iq[i]) for i in off),on_output_max_v=max(v[i] for i in on))
  result['pass']=result['off_output_min_v']>3.29 and result['off_pullup_current_max_a']<1e-6 and result['on_output_max_v']<.1
 # Downsample plot data only; transition checks use every accepted solver point.
 stride=max(1,len(t)//2000)
 (out/(tag+'-trace.json')).write_text(json.dumps([{'t':t[i],'vcc':vc[i],'vin':vi[i],'vout':v[i]} for i in range(0,len(t),stride)]))
else:result.update(pass_=False,failed_time_s=s.value('time'));result['pass']=False
(out/(tag+'.json')).write_text(json.dumps(result,indent=2));(out/(tag+'.log')).write_text('\n'.join(s.lines));(out/(tag+'.cir')).write_text(d)
print(json.dumps(result,indent=2))
