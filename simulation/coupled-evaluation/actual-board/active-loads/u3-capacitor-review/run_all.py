"""Bounded declared cases with explicit terminal receipts; no tolerance sweep."""
from pathlib import Path
import json
import os
import signal
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
c=json.loads((HERE/'contract.json').read_text());results=[]

def execute(case,refine=False):
    tag=case['name']+('-10ns' if refine else '-20ns');path=HERE/(tag+'.json')
    assert not path.exists(),f'{tag} already has a receipt; inspect it instead of rerunning'
    with (HERE/(tag+'-process.log')).open('w') as out:
        p=subprocess.Popen([sys.executable,'-u',str(HERE/'run_case.py'),case['name']]+(['--refine'] if refine else []),
                           stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        start=time.monotonic();print('START',tag,'pid',p.pid,flush=True)
        while p.poll() is None and time.monotonic()-start<c['limits']['wall_seconds_per_run']:
            time.sleep(10)
            if p.poll() is None:print('RUNNING',tag,'wall_s',round(time.monotonic()-start),flush=True)
        timed_out=p.poll() is None
        if timed_out:
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(5)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
        if not path.exists():path.write_text(json.dumps({'tag':tag,'name':case['name'],'completed':False,'error':'watchdog timeout' if timed_out else 'process failed','returncode':p.returncode,'wall_s':time.monotonic()-start},indent=2)+'\n')
        r=json.loads(path.read_text());print('RESULT',tag,json.dumps(r),flush=True)
        return r

for case in c['cases']:results.append(execute(case))
complete=[r for r in results if r['completed']]
if complete:
    worst=min(complete,key=lambda r:min(r['post_startup_min_v']-3.0,3.6-r['post_startup_max_v']))
    selected=next(x for x in c['cases'] if x['name']==worst['name'])
    execute(selected,True)
print('ALL DECLARED RUNS TERMINAL',flush=True)
