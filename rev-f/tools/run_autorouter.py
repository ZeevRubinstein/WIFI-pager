#!/usr/bin/env python3
"""Run the pinned local router and retain its exact command, log and exit state."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'rev-f/electronics/routing-work'

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--name',required=True)
    p.add_argument('--passes',type=int,default=20)
    p.add_argument('--optimize',action='store_true')
    p.add_argument('--dsn-only',action='store_true',help='Avoid KiCad sidecar translation; original native rules still govern import acceptance')
    p.add_argument('--fallbacks',default='none',choices=['none','direct-first','fanout-retry','short-escape','open-escape','no-fanout'])
    a=p.parse_args()
    assert a.name.replace('-','').isalnum() and 1<=a.passes<=100
    output=WORK/(a.name+'.ses'); log_path=WORK/(a.name+'.log'); state=WORK/(a.name+'-run.json')
    assert not any(f.exists() for f in [output,log_path,state]),'Use a new run name to preserve previous evidence'
    proof=json.loads((WORK/'input-check.json').read_text())
    for name,h in proof['input_hashes'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,('Stale routing input',name)
    assert hashlib.sha256((WORK/'Pager-F-routing.dsn').read_bytes()).hexdigest()==proof['dsn_sha256']
    inputs=[WORK/'Pager-F-routing.dsn']
    if not a.dsn_only:
        inputs += [ROOT/'rev-f/electronics/Pager-F-routed.kicad_pro',ROOT/'rev-f/electronics/Pager-F-routed.kicad_pcb']
    assert all(p.is_file() for p in inputs)
    cmd=[str(ROOT/'.tools/freerouting/freerouting-cli'),'-de','+'.join(map(str,inputs)),
         '-do',str(output),
         '--user_data_path='+str(ROOT/'.tools/freerouting'/('settings-'+a.name)),
         '--usage_and_diagnostic_data.disable_analytics=true','--api_server.enabled=false',
         '--gui.enabled=false','--router.autorouter.ignore_net_classes=USB_Manual',
         '--router.layers.routable=true,false,true,true',
         '--router.autorouter.max_passes='+str(a.passes),'--router.max_threads=2',
         '--router.autorouter.fallback_strategies='+a.fallbacks,
         '--router.optimizer.enabled='+str(a.optimize).lower(),'--router.neck_width_um=150',
         '--router.copper_to_edge_clearance_um=300']
    # Freerouting 2.6.0's hole_clearance_um override also inflated fixed SMD
    # clearance checks here: isolated disabled-routing runs found 1 warning
    # without it and 64 with it (clearance-diagnostics.json). Native KiCad's
    # 0.30 mm drill-to-copper constraint remains mandatory after import.
    info={'command':cmd,'status':'starting','started_at':datetime.now(timezone.utc).isoformat(),
          'input_mode':'dsn_only' if a.dsn_only else 'dsn_and_KiCad_sidecars',
          'input_proof':proof,'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    with log_path.open('w') as log:
        process=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
        info.update(status='running',pid=process.pid)
        state.write_text(json.dumps(info,indent=2)+'\n')
        print('Routing PID '+str(process.pid)+'; log '+str(log_path.relative_to(ROOT)),flush=True)
        rc=process.wait()
    info.update(status='completed' if rc==0 else 'failed',exit_code=rc,
                finished_at=datetime.now(timezone.utc).isoformat(),session_written=output.is_file())
    state.write_text(json.dumps(info,indent=2)+'\n')
    print(log_path.read_text()[-3500:],flush=True)
    raise SystemExit(rc)
