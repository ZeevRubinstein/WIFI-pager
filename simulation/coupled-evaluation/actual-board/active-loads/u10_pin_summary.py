"""Report bounded successes AND numerical failures; never promote this candidate.

Use --rerun to repeat the final matrix. With no flag, reads existing raw solver
results and checks immutable inputs. A full run is not a silicon qualification.
"""
import argparse
import bisect
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

H=Path(__file__).resolve().parent
P=H/'u10-pin-feedback'
ROOT=H.parents[3]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
CASES=[[],['--step','5e-7'],['--load','10'],['--load','250'],
       ['--gain','1'],['--gain','20'],['--initial-rlim','1000'],
       ['--q3','mos'],['--q3','mos','--gain','1'],['--q3','mos','--gain','20']]
ap=argparse.ArgumentParser();ap.add_argument('--rerun',action='store_true');a=ap.parse_args()
if a.rerun:
    for args in CASES:
        done=subprocess.run([sys.executable,str(H/'qualify_u10_pin.py'),*args],timeout=70)
        print('Case',args,'exit',done.returncode,flush=True)

rows=[]
for f in sorted(P.glob('pin-voltage-*/result.json')):
    row=json.loads(f.read_text());row['directory']=str(f.parent.relative_to(P))
    assert row['model_sha256']==sha(f.parent/'model.lib')
    row['saved_deck_sha256']=sha(f.parent/'test.cir')
    row['q3_model_sha256']=sha(f.parent/'q3.lib')
    rows.append(row)
assert len(rows)==len(CASES),(len(rows),len(CASES))
nom=next(r for r in rows if r['feedback_gain']==5 and r['step_s']==1e-6 and r['initial_rlim_ohm']==19100 and r['load_ohm']==1 and r.get('q3_model','switch')=='switch')
fine=next(r for r in rows if r['step_s']==5e-7)
windows={w['label']:w for w in nom['windows']}
low=1.18*19.1**-1.072
high_r=1/(1/19100+1/(1210+.048))
high=1.18*(high_r/1000)**-1.072
checks=[]
def check(name,ok,**evidence):checks.append(dict(name=name,passed=bool(ok),**evidence))
for row in rows:
    check('completes:'+row['directory'],row['completed'],end_s=row.get('end_s'),error=row.get('error'))
for label,target in [('low',low),('high',high),('low-again',low),('replug-low',low),('replug-high',high)]:
    measured=windows[label]['out']['mean']
    check('nominal current:'+label,abs(measured-target)<.005*target,measured_a=measured,target_a=target,relative_error=(measured-target)/target)
check('unplugged output discharged',abs(windows['unplugged']['out']['mean'])<.001)
def trace(row):return json.loads((P/row['directory']/'trace.json').read_text())
tr=trace(nom);fr=trace(fine)
def at(rows,t,key):
    ts=[r['t'] for r in rows];i=bisect.bisect_left(ts,t)
    if i==0:return rows[0][key]
    if i==len(rows):return rows[-1][key]
    l,h=rows[i-1],rows[i];x=(t-l['t'])/(h['t']-l['t'])
    return l[key]+x*(h[key]-l[key])
grid=[i*10e-6 for i in range(1400)]
delta=max(abs(at(tr,t,'out')-at(fr,t,'out')) for t in grid)
steady_delta=max(abs(w['out']['mean']-next(x for x in fine['windows'] if x['label']==w['label'])['out']['mean']) for w in nom['windows'])
check('step refinement steady windows',steady_delta<.0001,max_difference_v=steady_delta,criterion_v=.0001)
# The full-waveform difference is reported, not hidden by steady-state checks.
report={'qualified_for_board_integration':False,'new_models_used_in_firmware_run':False,
        'scope':'Component bench with actual U10/R80/R81/Q3/C80/C20 pin connections and values; external source, cable and resistor load. No firmware or whole-board run.',
        'nominal_low_a':windows['low']['out']['mean'], 'nominal_high_a':windows['high']['out']['mean'],
        'datasheet_nominal_low_a':low,'datasheet_nominal_high_a':high,
        'refinement_max_difference_on_10us_grid_v':delta,'refinement_steady_mean_difference_v':steady_delta,
        'checks':checks,'final_matrix_completed':sum(r['completed'] for r in rows),'final_matrix_total':len(rows),
        'cases':rows,
        'limits':['Feedback gain and initialization sensitivity still cause solver failures; candidate rejected for integration.',
                  'Continuous Q3 experiment does not remove the failures and is not promoted.',
                  'Voltage-feedback current limiter is an authored extension of TI model, not a vendor-approved port.',
                  'No thermal/auto-retry qualification, no comprehensive reverse blocking/short-circuit qualification.',
                  'ILIM resistance clamped to 624..20500 ohm; open/short resistor faults unsupported.',
                  '1uA squared weight regularizes inference at zero current; thermal/tolerance/current-limit accuracy not established.']}
immutable={n:sha(ROOT/n)==v for n,v in json.loads((H.parent/'build/source-manifest.json').read_text()).items()}
for n,v in {
    'design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb':'c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379',
    'design-studies/compact-radio/electronics/Pager-Compact-direct-pcbway.kicad_pcb':'7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d',
    'simulation/coupled-evaluation/actual-board/build/pager.bin':'47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
}.items():immutable[n]=sha(ROOT/n)==v
assert all(immutable.values()),immutable
prior=[]
for manifest,base in [(H/'evidence-manifest.json',ROOT),(H/'reference-review/evidence-manifest.json',H/'reference-review')]:
    data=json.loads(manifest.read_text())
    assert all(sha(base/n)==v for n,v in data.items()),str(manifest)+' changed'
    prior.append({'manifest':str(manifest.relative_to(ROOT)),'unchanged_files':len(data)})
report.update(immutable=immutable,prior_evidence=prior)
(P/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
lines=['U10 pin-feedback experiment — NOT QUALIFIED FOR INTEGRATION','',report['scope'],'',
       'The candidate retains the TI current mirror, PMOS, gate/reverse-block circuitry and current-limit bypass switch. It replaces fixed RLIM with resistance inferred from solved ILIM voltage/current; uses the current datasheet equation; and changes the limiting source to ILIM voltage feedback. This is an authored extension, not vendor certification.',
       '',f'Nominal actual resistor network: Q3 off {report["nominal_low_a"]*1000:.6f} mA; Q3 on {report["nominal_high_a"]:.8f} A.',
       f'Expected from TI equation: {low*1000:.6f} mA and {high:.8f} A.',
       f'Completed final scenarios: {report["final_matrix_completed"]}/{len(rows)}. Failed scenarios remain failures.',
       f'1us -> 0.5us nominal refinement: steady window difference {steady_delta:.9g} V; full-waveform 10us-grid difference {delta:.9g} V.',
       '', 'Final matrix:']
lines += [f'{"COMPLETE" if r["completed"] else "FAILED"}: {r["directory"]}; ended {r.get("end_s", "watchdog")}s' for r in rows]
lines += ['', 'Remaining limits:']+report['limits']
lines += ['', 'Earlier zero-division, algebraic-transition, hard-threshold/filtered and weighted-ratio attempts are preserved, including watchdog failures. A source time limit is not labeled a solver convergence failure.',
          'Both PCBs, all reviewed production sources, production flash, 249 prior integration artifacts and 97 prior component-review artifacts verified unchanged. No U4 model or accepted active-load circuit/model modified.',
          '', 'Recreate final matrix and report:', 'python3 simulation/coupled-evaluation/actual-board/active-loads/u10_pin_summary.py --rerun',
          '', 'Sources: https://www.ti.com/lit/ds/symlink/tps22950.pdf ; https://www.aosmd.com/products/mosfets/low-voltage-mosfets-12v-30v/ao3400a']
(P/'report.txt').write_text('\n'.join(lines)+'\n')
sys.path.insert(0,str(H.parents[1]/'proof/plot-libs'));os.environ['MPLCONFIGDIR']=str(P/'mplconfig')
import matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
fig,axs=plt.subplots(2,1,figsize=(11,6.4),sharex=True,constrained_layout=True)
axs[0].plot([x['t']*1000 for x in tr],[x['out'] for x in tr],label='Nominal, 1us maximum step',lw=1.5)
axs[0].plot([x['t']*1000 for x in fr],[x['out'] for x in fr],label='0.5us maximum step',lw=.8,ls='--')
axs[0].set_ylabel('Load current (A), 1 ohm load');axs[0].legend(loc='upper right')
axs[1].plot([x['t']*1000 for x in tr],[x['gate'] for x in tr],label='Actual Q3 gate node',color='#8c564b')
axs[1].plot([x['t']*1000 for x in tr],[x['vin'] for x in tr],label='U10 input after cable switch',color='#777777')
axs[1].set_xlabel('Time (ms)');axs[1].set_ylabel('Voltage (V)');axs[1].legend(loc='upper right')
for ax in axs:
    ax.grid(alpha=.2);ax.axvspan(8,10,color='#777777',alpha=.12);ax.set_xlim(0,14)
fig.suptitle('U10 resistor feedback: nominal run completes\nSensitivity failures remain — component experiment only',fontsize=14)
fig.savefig(P/'nominal-response.png',dpi=160);plt.close(fig)
(P/'generator-hashes.json').write_text(json.dumps({str((H/n).relative_to(ROOT)):sha(H/n) for n in ['u10_pin_feedback.py','qualify_u10_pin.py','u10_pin_summary.py']},indent=2)+'\n')
(P/'evidence-manifest.json').write_text(json.dumps({str(f.relative_to(P)):sha(f) for f in P.rglob('*') if f.is_file() and f.name!='evidence-manifest.json' and 'mplconfig' not in f.parts},indent=2)+'\n')
print('\n'.join(lines[:10]))
