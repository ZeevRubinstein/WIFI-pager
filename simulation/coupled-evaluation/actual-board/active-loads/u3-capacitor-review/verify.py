"""Audit retained waveforms, declared limits, net bindings and unchanged files."""
from pathlib import Path
import hashlib
import json
import sys
import numpy as np

BASE=Path(__file__).resolve().parent
HERE=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else BASE
ROOT=BASE.parents[4]
c=json.loads((HERE/'contract.json').read_text())
checks=[];runs=[]

def check(label,ok,**evidence):
    checks.append({'check':label,'passed':bool(ok),**evidence})

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

for case in c['cases']:
    deck=(HERE/(case['name']+'.cir')).read_text()
    cards={line.split()[0]:line.split()[1:] for line in deck.splitlines() if line and not line.startswith('.')}
    for ref,meta in c['native_regulator_passives'].items():
        if ref=='U3':continue
        def node(n):return '0' if n=='GND' else 'n_'+n.replace('+','P')
        if ref=='L1':
            check(case['name']+' L1 native endpoints via documented DCR',cards['L1'][:2]==[node(meta['pins']['1']),'l_dcr'] and cards['RL1'][:2]==['l_dcr',node(meta['pins']['2'])])
        else:
            check(case['name']+' '+ref+' native endpoints',cards[ref][:2]==[node(meta['pins']['1']),node(meta['pins']['2'])])
    m=c['native_regulator_passives']['U3']['pins']
    check(case['name']+' U3 ten native pins',cards['XU3'][:-1]==[node(m[str(n)]) for n in range(1,11)])
    for step in ['20ns','10ns']:
        tag=case['name']+'-'+step;path=HERE/(tag+'.json')
        if not path.exists():continue
        r=json.loads(path.read_text());runs.append(r)
        check(tag+' completed declared duration',r.get('completed',False),end_s=r.get('end_s'),error=r.get('error'))
        if not r.get('completed'):continue
        with np.load(HERE/(tag+'.npz')) as d:
            t=d['time_s'];v=d['output_v'];mask=t>=c['limits']['post_startup_from_s']
            check(tag+' finite full trace and monotonic time',np.all(np.isfinite(v)) and np.all(np.diff(t)>=0))
            lo=float(v[mask].min());hi=float(v[mask].max())
            check(tag+' reported extrema match complete retained trace',lo==r['post_startup_min_v'] and hi==r['post_startup_max_v'])
            check(tag+' post-startup 3.0–3.6 V screen',lo>=3.0 and hi<=3.6,min_v=lo,max_v=hi)
            check(tag+' saved input waveform follows declared boundary',np.max(np.abs(d['input_v']-np.interp(t,[0,10e-6,.001,.00101,.003],[0,case['input_low_v'],case['input_low_v'],case['input_high_v'],case['input_high_v']])))<1e-7)

reference=json.loads((BASE.parent/'reference-review/U3-original-trap-dcr0.02135-wall240-actual-passives.json').read_text())
replay=next((r for r in runs if r['tag']=='nominal-reference-20ns'),None)
if replay:
    check('Nominal replay agrees with retained original-model peak',replay.get('completed') and abs(replay.get('output_peak_v',0)-reference['max_v'])<=c['limits']['replay_peak_tolerance_v'],
          previous_peak_v=reference['max_v'],new_peak_v=replay.get('output_peak_v'))
base=[r for r in runs if r['tag'].endswith('20ns') and r['completed']]
refinement={}
if base:
    worst=min(base,key=lambda r:min(r['post_startup_min_v']-3,3.6-r['post_startup_max_v']))
    refined=next((r for r in runs if r['name']==worst['name'] and r['tag'].endswith('10ns')),None)
    check('Declared worst-margin refinement exists and completes',refined and refined['completed'])
    if refined and refined['completed']:
        differences={k:abs(worst[k]-refined[k]) for k in ['post_startup_min_v','post_startup_max_v']}
        refinement={'case':worst['name'],'differences_v':differences,'limit_v':c['limits']['refined_envelope_tolerance_v'],
                    'scope':'Envelope comparison, not pointwise phase convergence'}
        check('Worst-margin 20/10 ns envelope agrees within declared 10 mV',max(differences.values())<=c['limits']['refined_envelope_tolerance_v'],**refinement)
check('TI equations unchanged apart from duplicate PARAMS syntax',
      (BASE.parent/'models/TPS63000_TRANS.lib').read_text().replace('PARAMS: PARAMS:','PARAMS:')==(HERE/'TPS63000-syntax-only.lib').read_text())
before=json.loads((ROOT/c['protected_manifest']).read_text())
changed=[p for p,h in before.items() if sha(ROOT/p)!=h]
check('All protected boards, firmware, models and prior evidence unchanged',not changed,count=len(before),changed=changed)
check('Capacitor source captures unchanged',all(sha(ROOT/p)==h for p,h in c['sources'].items()))
review={'scope':c['scope'],'model_promoted':False,'full_board_or_firmware_test':False,
        'all_declared_unit_checks_passed':all(x['passed'] for x in checks),'failed_checks':[x for x in checks if not x['passed']],
        'runs':runs,'refinement':refinement,'checks':checks,'limitations':c['limits_of_inference']}
(HERE/'review.json').write_text(json.dumps(review,indent=2)+'\n')
print(json.dumps({'unit_checks':len(checks),'failed_checks':review['failed_checks'],'model_promoted':False,
                  'runs':[{k:r.get(k) for k in ['tag','completed','post_startup_min_v','post_startup_max_v','wall_s']} for r in runs]},indent=2))
