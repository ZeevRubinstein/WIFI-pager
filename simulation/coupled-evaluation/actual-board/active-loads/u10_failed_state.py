"""Read engine internals AFTER a comparison run; never change circuit state."""
import argparse
import ctypes as C
import gzip
import hashlib
import json
import math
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


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--engine',choices=['baseline47','retry47'],required=True)
    ap.add_argument('--case',choices=['pin-startup','smooth-startup','parent-startup','parent-control'],required=True)
    a=ap.parse_args()
    old=HERE/'u10-solver-comparison'/(a.engine+'-'+a.case)
    out=HERE/'u10-failed-state'/(a.engine+'-'+a.case)
    out.mkdir(parents=True,exist_ok=False)
    prior=json.loads((old/'result.json').read_text())
    with gzip.open(old/'trace.json.gz','rt') as f: prior_trace=json.load(f)
    variant='baseline' if a.engine=='baseline47' else 'retry'
    spice.LIB=TOOLS/f'install-{variant}/lib/libngspice.0.dylib'
    helper=TOOLS/f'read-state-{variant}.dylib'
    inputs={**prior['inputs'],**prior['engine_inputs'],str(helper):sha(helper),
            str(TOOLS/'read_state.c'):sha(TOOLS/'read_state.c'),
            str(old/'test.cir'):sha(old/'test.cir'),str(old/'result.json'):sha(old/'result.json'),
            str(old/'trace.json.gz'):sha(old/'trace.json.gz'),str(Path(__file__)):sha(Path(__file__))}
    (out/'scripts').mkdir()
    (out/'scripts/spinit').write_text('* empty comparison startup\n')
    (out/'.spiceinit').write_text('* empty comparison user startup\n')
    os.environ['SPICE_LIB_DIR']=str(out)
    os.environ['SPICE_USERINIT_DIR']=str(out)
    os.chdir(out)
    timer=threading.Timer(20,lambda:os._exit(124));timer.daemon=True;timer.start()
    s=spice.Spice();s.load((old/'test.cir').read_text());s.cmd(prior['command'])
    # Verify complete time vector and selected traces before loading the helper.
    names={'t':'time','vin':'v(n_vbus_raw)','out':'v(n_vbus)','ilim':'v(n_usb_ilim)',
           'q3_drain':'v(n_usb_ilim_high)','gate':'v(n_chg_en2)',
           'isense_a':'v(xu10.u1_i_sense)','input_a':'i(vsource)',
           'startup_cap':'v(xu10.u2_cap)','startup_on':'v(xu10.on_int)','clamp':'v(xu10.u1_clamp)'}
    for label,name in names.items():
        v=s.lib.ngGet_Vec_Info(name.encode()).contents
        assert np.array_equal([v.real[i] for i in range(v.length)],prior_trace[label]),label
    h=C.CDLL(str(helper))
    h.pager_diag_count.restype=C.c_int
    h.pager_diag_name.argtypes=[C.c_int];h.pager_diag_name.restype=C.c_char_p
    h.pager_diag_type.argtypes=[C.c_int];h.pager_diag_type.restype=C.c_int
    h.pager_diag_value.argtypes=[C.c_int,C.c_int];h.pager_diag_value.restype=C.c_double
    h.pager_diag_scalar.argtypes=[C.c_int];h.pager_diag_scalar.restype=C.c_double
    h.pager_diag_trouble.restype=C.c_char_p
    scalars=dict(zip(['time','delta','delmin','reltol','vntol','abstol','trouble_node','noncon'],
                     [h.pager_diag_scalar(i) for i in range(8)]))
    count=h.pager_diag_count();assert 0<count<10000
    rows=[]
    for i in range(count):
        name=h.pager_diag_name(i)
        if name is None:continue
        new,prev=[h.pager_diag_value(i,k) for k in [0,1]]
        assert math.isfinite(new) and math.isfinite(prev)
        typ=h.pager_diag_type(i)
        tol=scalars['reltol']*max(abs(new),abs(prev))+(scalars['vntol'] if typ==3 else scalars['abstol'])
        rows.append(dict(number=i,name=name.decode(),type=typ,rhs=new,rhs_old=prev,
                         difference=new-prev,comparison_tolerance=tol,ratio=abs(new-prev)/tol))
    trouble=h.pager_diag_trouble()
    r=dict(engine=a.engine,case=a.case,scope='Read-only post-run state. Not a complete Newton-iteration history.',
           inputs=inputs,scalars=scalars,trouble_element=trouble.decode() if trouble else None,
           rows=rows,all_prior_trace_samples_identical=True,
           note='Stored trouble node may precede the final attempted iteration; ratio is a post-run comparison, not proof of root cause.')
    r['unchanged_inputs']=all(sha(Path(p))==v for p,v in inputs.items())
    assert r['unchanged_inputs']
    (out/'state.json').write_text(json.dumps(r,indent=2)+'\n')
    (out/'solver.log').write_text('\n'.join(s.lines)+'\n')
    timer.cancel()
    top=sorted(rows,key=lambda r:r['ratio'],reverse=True)[:8]
    print(json.dumps({'engine':a.engine,'case':a.case,'scalars':scalars,
                      'top_residuals':[{k:v for k,v in r.items() if k!='type'} for r in top]},indent=2))


if __name__=='__main__':main()
