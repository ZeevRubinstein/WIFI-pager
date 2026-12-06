"""Audit the completed bounded accuracy experiment, without running simulations."""
from pathlib import Path
import gzip
import hashlib
import json
import math
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUT = HERE / 'u10-current-resolution-review'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    protected = json.loads((HERE/'u10-pin-law-review/verification.json').read_text())['protected_sha256']
    for p,h in protected.items():
        assert sha(ROOT/p)==h, p
    files = {Path(__file__), HERE/'u10-current-resolution-contract.json'}
    results=[]
    for case in sorted((HERE/'u10-current-resolution-trial').iterdir()):
        if not case.is_dir():
            continue
        r=json.loads((case/'result.json').read_text())
        for p,h in r['inputs'].items():
            assert sha(Path(p))==h, p
        assert r['phase']=='finished' and r['changed_cards']==[]
        assert r['unchanged_inputs'] and r['declared_initial_states_honored']
        assert (case/'model.patch').read_text()==''
        assert sha(case/'model.lib')==r['model_sha256']
        model=r['settings']['model']
        old=HERE/'u10-solver-comparison'/f'baseline47-{model}-startup/test.cir'
        oldtext=old.read_text()
        original=Path(re.findall(r'^\.include "([^"]+)"',oldtext,re.M)[0])
        assert (case/'model.lib').read_bytes()==original.read_bytes()
        expected=oldtext.replace(str(original),str(case/'model.lib')).replace(
            '.options method=gear reltol=.0005',
            f".options method=gear reltol=.0005 abstol={r['settings']['abstol']:.12g}").replace(
            '.save all','.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n.save all')
        assert (case/'test.cir').read_text()==expected
        trace=json.loads(gzip.decompress((case/'trace.json.gz').read_bytes()))
        t=trace['t']
        assert all(math.isfinite(x) for v in trace.values() for x in v)
        assert all(len(v)==len(t) for v in trace.values())
        assert all(y>=x for x,y in zip(t,t[1:]))
        assert t[-1]==r['end_s'] and len(t)==r['points']
        complete=abs(t[-1]-.014)<1e-12
        assert r['completed']==complete
        log=(case/'solver.log').read_text()
        if not complete:
            assert 'Timestep too small' in log and 'simulation(s) aborted' in log
        results.append(dict(case=case.name,completed=complete,end_s=t[-1],points=len(t)))
        files.update(p for p in case.rglob('*') if p.is_file())
    assert len(results)==6 and sum(r['completed'] for r in results)==1
    observers=[]
    for case in sorted((HERE/'u10-roundoff-full-trace').iterdir()):
        d=json.loads((case/'retries.json').read_text())
        assert d['all_prior_trace_samples_identical']
        for p,h in d['inputs'].items():
            assert sha(Path(p))==h,p
        matching=0; c5_differences=0; witnesses=[]
        for e in d['events']:
            if e['attempted_step_s']>=1e-12:
                continue
            ag=e['integration_coefficients']
            # Attempted order can differ from the already-reduced retry order.
            valid=[]
            for order in (1,2):
                currents=[]
                for cap in e['capacitors']:
                    value=0.
                    for i in range(order,-1,-1):
                        value+=ag[i]*cap['charge'][i]
                    currents.append(value==cap['current'][0])
                if all(currents):
                    valid.append(order)
            assert valid, (case.name,e['time_s'],valid)
            matching+=1
            cap=next(c for c in e['capacitors'] if c['name']=='c.xu10.c_u1_c5')
            ceq=cap['current'][0]-ag[0]*cap['charge'][0]
            for order in valid:
                hist=0.
                for i in range(order,0,-1):
                    hist+=ag[i]*cap['charge'][i]
                c5_differences+=int(ceq!=hist)
            row=next(r for r in e['rows'] if r['name']=='e.xu10.e_u1_abm13#branch')
            delta=abs(row['rhs']-row['rhs_old'])
            if delta>row['tolerance']:
                term=ag[0]*cap['charge'][0]
                witnesses.append(dict(time_s=e['time_s'],step_s=e['attempted_step_s'],
                    consistent_attempted_orders=valid,intermediate_term_a=term,ulp_a=math.ulp(term),
                    branch_difference_a=delta,tolerance_a=row['tolerance'],
                    difference_in_ulps=delta/math.ulp(term)))
        assert c5_differences==0
        observers.append(dict(case=case.name,rejected_steps=d['rejected_steps_observed'],
            late_events_reconstructed=matching,c5_history_rewrite_differences=c5_differences,
            first_branch_failure=witnesses[0],last_branch_failure=witnesses[-1]))
        files.update(p for p in case.rglob('*') if p.is_file())
    for name in ['u10-roundoff-trace']:
        files.update(p for p in (HERE/name).rglob('*') if p.is_file())
    for name in ['u10_current_resolution_trial.py','u10_roundoff_trace.py','u10_roundoff_full_trace.py']:
        files.add(HERE/name)
    report=dict(status='REJECTED; NO MODEL OR NUMERICAL SETTING PROMOTED',results=results,
        roundoff_observers=observers,protected_files_checked=len(protected),
        protected_sha256=protected,pcb_or_production_firmware_changes=False,
        limitations=[
            'One completion in six does not satisfy the predeclared all-case screen.',
            'No refinement justified and no widening beyond the 100 pA ceiling.',
            'The large companion term is numerical arithmetic, not physical current.',
            'ULP correlation is consistent with roundoff, not a complete cause proof.',
            'The direct-history rewrite gives identical C5 ceq and is not an evidenced cure.',
            'ABSTOL changes both Newton and truncation tests; no mechanism isolated.',
            'This is the component bench, not full firmware/U4/battery-only validation.'])
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    lines=['U10 bounded current-accuracy review — 6 December 2026','',report['status'],'']
    for r in results:
        lines.append(f"{r['case']}: {'completed' if r['completed'] else 'aborted'} at {r['end_s']:.12g} s")
    lines+=['','No further tolerance sweep is authorized by this experiment contract.','']+report['limitations']
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    files.update([OUT/'verification.json',OUT/'report.txt'])
    manifest={str(p.relative_to(ROOT)):sha(p) for p in sorted(files)}
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(dict(status=report['status'],runs=len(results),completed=1,
        protected=len(protected),evidence_files=len(manifest),observers=observers),indent=2))


if __name__=='__main__':
    main()
