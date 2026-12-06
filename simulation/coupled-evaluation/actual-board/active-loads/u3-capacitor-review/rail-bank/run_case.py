"""One ngspice process per retained U3 sensitivity case."""
from pathlib import Path
import hashlib
import json
import sys
import time
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]))
from circuit import Spice

name=sys.argv[1];refine=len(sys.argv)>2 and sys.argv[2]=='--refine'
contract=json.loads((HERE/'contract.json').read_text())
case=next(x for x in contract['cases'] if x['name']==name)
tag=name+('-10ns' if refine else '-20ns');step=10e-9 if refine else case['step_s']
assert not (HERE/(tag+'.json')).exists(),'Never overwrite a retained run'
assert hashlib.sha256((HERE/'TPS63000-syntax-only.lib').read_bytes()).hexdigest()==contract['model_sha256']
start=time.monotonic();s=Spice();result={'name':name,'tag':tag,'step_s':step,'completed':False,'model_sha256':contract['model_sha256']}
try:
    s.load((HERE/(name+'.cir')).read_text());s.cmd(f'tran {step} .003 0 {step}')
    def vector(n):
        v=s.lib.ngGet_Vec_Info(n.encode()).contents
        return np.ctypeslib.as_array(v.real,shape=(v.length,)).copy()
    t=vector('time');v=vector('v(n_P3V3)');vin=vector('v(n_VSYS)');current=-vector('i(Vinput)');inductor=vector('i(L1)')
    np.savez_compressed(HERE/(tag+'.npz'),time_s=t,output_v=v,input_v=vin,input_a=current,inductor_a=inductor)
    assert np.all(np.isfinite(v)) and np.all(np.diff(t)>=0)
    end=abs(t[-1]-.003)<=step;mask=t>=contract['limits']['post_startup_from_s']
    result.update(completed=bool(end),end_s=float(t[-1]),points=len(t),output_startup_min_v=float(v.min()),output_peak_v=float(v.max()))
    if mask.any():
        result.update(post_startup_min_v=float(v[mask].min()),post_startup_max_v=float(v[mask].max()),
                      inductor_peak_a=float(np.abs(inductor[mask]).max()))
        result['rail_screen_passed']=bool(end and v[mask].min()>=3.0 and v[mask].max()<=3.6)
        result['windows']=[{'start_s':lo,'end_s':hi,'min_v':float(v[(t>=lo)&(t<=hi)].min()),
                             'max_v':float(v[(t>=lo)&(t<=hi)].max()),'mean_v':float(np.mean(v[(t>=lo)&(t<=hi)]))}
                           for lo,hi in [(.0008,.001),(.002,.00249),(.0028,.003)] if t[-1]>=hi]
    else:result['rail_screen_passed']=False
except Exception as e:result['error']=repr(e)
finally:
    result['wall_s']=time.monotonic()-start
    (HERE/(tag+'.log')).write_text('\n'.join(s.lines))
    (HERE/(tag+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2),flush=True)
