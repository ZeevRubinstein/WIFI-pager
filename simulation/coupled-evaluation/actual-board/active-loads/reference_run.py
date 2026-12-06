"""Bounded component tests of the TABLE translation; not board sign-off."""
import pathlib,sys,json,ast,argparse,threading,os,hashlib
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
ap=argparse.ArgumentParser();ap.add_argument('part',choices=['U3','U10']);ap.add_argument('--method',choices=['trap','gear'],default='trap');ap.add_argument('--dcr',type=float,default=0);ap.add_argument('--step',type=float);ap.add_argument('--original',action='store_true');ap.add_argument('--smoothing',type=float,default=0);ap.add_argument('--wall',type=int,default=45);ap.add_argument('--actual-passives',action='store_true');a=ap.parse_args()
tree=ast.parse((HERE/'qualify_vendor.py').read_text())
benches=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='benches' for t in n.targets))
out=HERE/'reference-review';model=out/(a.part+'-table-port.lib')
if a.smoothing:
    from table_port import write
    model=write(a.part,a.smoothing)
if a.original:model=HERE.parent/'models/TPS22950.lib' if a.part=='U10' else HERE/'models/TPS63000_TRANS-port.lib'
tag=a.part+('-original' if a.original else '-table-port')+'-'+a.method+f'-dcr{a.dcr:g}'+(f'-step{a.step:g}' if a.step else '')
if a.smoothing:tag+=f'-smooth{a.smoothing:g}'
if a.wall!=45:tag+=f'-wall{a.wall}'
bench=benches[a.part]
if a.actual_passives:
    assert a.part=='U3'
    from circuit import VALUES,PINS,pins,node
    lines=['Vinput '+node('VSYS')+' 0 PWL(0 0 10u 3.4 1m 3.4 1.01m 4.4)']
    for ref in ['R30','R31','R32','C30','C31','C32','C33','C34','L1']:
        lines.append(f'{ref} {pins(ref,[1,2])} {VALUES[ref].replace("M","meg").replace("H","")}')
    if a.dcr:
        lines[-1]=f'L1 {node("SW1")} l_dcr {VALUES["L1"].replace("H","")}'
        lines.append(f'RL1 l_dcr {node("SW2")} {a.dcr}')
    lines+=['Iload '+node('+3V3')+' 0 PWL(0 .08 1.5m .08 1.51m .45 2.5m .45 2.51m .08)',f'XU3 {pins("U3",range(1,11))} TPS63000_TRANS']
    bench='\n'.join(lines)+'\n';tag+='-actual-passives'
if a.dcr and not a.actual_passives:
    assert a.part=='U3';bench=bench.replace('L1 sw1 sw2 2.2u',f'L1 sw1 l_dcr 2.2u\nRL1 l_dcr sw2 {a.dcr}')
end=.003 if a.part=='U3' else .01;step=a.step or (20e-9 if a.part=='U3' else 1e-6)
vn,on=('n_VSYS','n_P3V3') if a.actual_passives else ('vin','out')
snapshot=out/(tag+'-model.lib');snapshot.write_bytes(model.read_bytes());model=snapshot
deck=f'{a.part} TABLE translation qualification\n.include "{model}"\n'+bench+f'.options method={a.method} reltol=.0005\n.save v({vn}) v({on}) i(Vinput)\n.end\n'
(out/(tag+'.cir')).write_text(deck);s=Spice();r=dict(part=a.part,model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),method=a.method,dcr=a.dcr,step_s=step,completed=False)
def finish():
    (out/(tag+'.json')).write_text(json.dumps(r,indent=2));(out/(tag+'.log')).write_text('\n'.join(s.lines));print(json.dumps(r,indent=2),flush=True)
def timeout():r['error']=f'{a.wall} second local watchdog';finish();os._exit(124)
timer=threading.Timer(a.wall,timeout);timer.daemon=True;timer.start()
try:
    s.load(deck);s.cmd(f'tran {step} {end} 0 {step}')
    def vec(n):
        v=s.lib.ngGet_Vec_Info(n.encode()).contents
        return [v.real[i] for i in range(v.length)]
    t=vec('time');v=vec(f'v({on})');vin=vec(f'v({vn})');current=vec('i(Vinput)')
    r.update(end_s=t[-1],completed=abs(t[-1]-end)<step,last_v=v[-1],min_v=min(v),max_v=max(v),points=len(t))
    windows=[(.0008,.00149),(.002,.00249)] if a.part=='U3' else [(.002,.0039),(.005,.0059),(.008,.0099)]
    r['windows']=[dict(start_s=lo,end_s=hi,min_v=min(v[i] for i,x in enumerate(t) if lo<x<hi),max_v=max(v[i] for i,x in enumerate(t) if lo<x<hi)) for lo,hi in windows if t[-1]>hi]
    stride=max(1,len(t)//10000);(out/(tag+'-trace.json')).write_text(json.dumps([dict(t=t[i],out=v[i],vin=vin[i],input_a=-current[i]) for i in range(0,len(t),stride)]))
except Exception as e:r['error']=str(e)
finally:timer.cancel();finish()
