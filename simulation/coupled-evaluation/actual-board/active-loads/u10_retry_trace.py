"""Observe rejected timesteps through ngspice's documented sync callback.

The callback never changes delta and always returns zero. Exact equality to
the prior unobserved run is required, so this cannot make a failing case pass.
"""
import argparse
import ctypes as C
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
TOOLS=ROOT/'.tools/ngspice-retry-review'
sys.path.insert(0,str(HERE.parents[1]/'proof'))
import spice

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--case',choices=['pin-startup','parent-startup','smooth-startup'],required=True)
    a=ap.parse_args();old=HERE/'u10-solver-comparison'/('baseline47-'+a.case)
    out=HERE/'u10-retry-trace'/a.case;out.mkdir(parents=True,exist_ok=False)
    prior=json.loads((old/'result.json').read_text())
    with gzip.open(old/'trace.json.gz','rt') as f:trace=json.load(f)
    spice.LIB=TOOLS/'install-baseline/lib/libngspice.0.dylib'
    helper=TOOLS/'read-state-baseline.dylib'
    inputs={**prior['inputs'],**prior['engine_inputs'],str(helper):sha(helper),
            str(TOOLS/'read_state.c'):sha(TOOLS/'read_state.c'),str(Path(__file__)):sha(Path(__file__)),
            str(old/'test.cir'):sha(old/'test.cir'),str(old/'trace.json.gz'):sha(old/'trace.json.gz')}
    (out/'scripts').mkdir();(out/'scripts/spinit').write_text('* empty comparison startup\n')
    (out/'.spiceinit').write_text('* empty comparison user startup\n')
    os.environ['SPICE_LIB_DIR']=str(out);os.environ['SPICE_USERINIT_DIR']=str(out);os.chdir(out)
    timer=threading.Timer(25,lambda:os._exit(124));timer.daemon=True;timer.start()
    s=spice.Spice();h=C.CDLL(str(helper))
    h.pager_diag_count.restype=C.c_int
    h.pager_diag_name.argtypes=[C.c_int];h.pager_diag_name.restype=C.c_char_p
    h.pager_diag_type.argtypes=[C.c_int];h.pager_diag_type.restype=C.c_int
    h.pager_diag_value.argtypes=[C.c_int,C.c_int];h.pager_diag_value.restype=C.c_double
    h.pager_diag_scalar.argtypes=[C.c_int];h.pager_diag_scalar.restype=C.c_double
    events=[];errors=[];calls=0
    callback_type=C.CFUNCTYPE(C.c_int,C.c_double,C.POINTER(C.c_double),C.c_double,C.c_int,C.c_int,C.c_int,C.c_void_p)
    def observe(t,delta,old_delta,redo,ident,location,userdata):
        nonlocal calls
        calls+=1;before=delta[0]
        try:
            if redo:
                scalars=[h.pager_diag_scalar(i) for i in range(8)]
                rows=[]
                for i in range(h.pager_diag_count()):
                    name=h.pager_diag_name(i)
                    if not name:continue
                    new,prev=[h.pager_diag_value(i,k) for k in [0,1]]
                    typ=h.pager_diag_type(i)
                    tol=scalars[3]*max(abs(new),abs(prev))+(scalars[4] if typ==3 else scalars[5])
                    rows.append(dict(number=i,name=name.decode(),rhs=new,rhs_old=prev,
                                     type=typ,ratio=abs(new-prev)/tol,tolerance=tol))
                events.append(dict(time_s=t,attempted_step_s=old_delta,next_step_s=before,
                                   location=location,noncon=scalars[7],trouble_node=scalars[6],rows=rows))
            assert delta[0]==before
        except Exception as e:errors.append(repr(e))
        return 0
    callback=callback_type(observe)
    s.lib.ngSpice_Init_Sync.argtypes=[C.c_void_p,C.c_void_p,callback_type,C.c_void_p,C.c_void_p]
    assert s.lib.ngSpice_Init_Sync(None,None,callback,None,None)==0
    s.load((old/'test.cir').read_text());s.cmd(prior['command'])
    names={'t':'time','vin':'v(n_vbus_raw)','out':'v(n_vbus)','ilim':'v(n_usb_ilim)',
           'q3_drain':'v(n_usb_ilim_high)','gate':'v(n_chg_en2)','isense_a':'v(xu10.u1_i_sense)',
           'input_a':'i(vsource)','startup_cap':'v(xu10.u2_cap)','startup_on':'v(xu10.on_int)','clamp':'v(xu10.u1_clamp)'}
    for k,name in names.items():
        v=s.lib.ngGet_Vec_Info(name.encode()).contents
        assert np.array_equal([v.real[i] for i in range(v.length)],trace[k]),k
    assert not errors,errors
    assert all(sha(Path(p))==v for p,v in inputs.items())
    result=dict(case=a.case,inputs=inputs,all_prior_trace_samples_identical=True,callback_calls=calls,
                rejected_steps_observed=len(events),events=events,
                limitations=['Sync callback combines Newton and truncation-error rejections.',
                             'Final below-minimum-step abort occurs before this callback; see post-run state.',
                             'Observed residual is not by itself proof of the physical/model cause.'])
    (out/'retries.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    (out/'solver.log').write_text('\n'.join(s.lines)+'\n');timer.cancel()
    print(json.dumps({k:v for k,v in result.items() if k not in ['events','inputs']}))

if __name__=='__main__':main()
