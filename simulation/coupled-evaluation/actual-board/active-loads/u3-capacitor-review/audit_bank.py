"""Independently audit native-bank attempts, including partial/failed traces.

Missing or aborted runs never pass. No trace extrapolation or promotion of
the candidate model into the actual-firmware co-simulation is performed.
"""
from pathlib import Path
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
import numpy as np

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[4]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(folder):
    contract = json.loads((folder/'contract.json').read_text())
    preflight = json.loads((folder/'input-preflight.json').read_text())
    checks, attempts = [], []

    def check(label, passed, **detail):
        checks.append({'check': label, 'passed': bool(passed), **detail})

    changed = [p for p,h in preflight['input_hashes'].items()
               if not (ROOT/p).is_file() or sha(ROOT/p) != h]
    check('Prepared inputs unchanged during execution', not changed, changed=changed)
    protected = json.loads((ROOT/contract['protected_manifest']).read_text())
    changed = [p for p,h in protected.items() if not (ROOT/p).is_file() or sha(ROOT/p) != h]
    check('Protected PCB, firmware and previous evidence preserved', not changed,
          count=len(protected), changed=changed)
    check('Captured capacitor data preserved', all(sha(ROOT/p)==h for p,h in contract['sources'].items()))

    tree = ET.parse(ROOT/'design-studies/compact-radio/electronics/integrated.net.xml').getroot()
    pins = {}
    for net in tree.findall('./nets/net'):
        for pin in net.findall('node'):
            pins.setdefault(pin.get('ref'), {})[pin.get('pin')] = net.get('name')
    refs = sorted(r for r, p in pins.items() if r.startswith('C') and set(p.values())=={'+3V3','GND'})
    check('All native direct rail capacitors represented', refs==sorted(contract['direct_rail_capacitors']), references=refs)
    check('Recorded native pins match current netlist', all(pins[r]==v['pins'] for r,v in contract['native_regulator_passives'].items()))
    node = lambda n: '0' if n=='GND' else 'n_'+n.replace('+','P')
    for case in contract['cases']:
        cards = {x.split()[0]:x.split()[1:] for x in (folder/(case['name']+'.cir')).read_text().splitlines()
                 if x and not x.startswith('.')}
        for ref in refs:
            check(case['name']+' '+ref+' actual pins and declared capacitance',
                  cards[ref][:2]==[node(pins[ref]['1']),node(pins[ref]['2'])]
                  and abs(float(cards[ref][2])/case['caps_f'][ref]-1)<1e-12)
        check(case['name']+' U3 ten model pins; grounded exposed pad',
              cards['XU3'][:-1]==[node(pins['U3'][str(i)]) for i in range(1,11)]
              and pins['U3']['11']=='GND')

        for suffix in ['20ns','10ns']:
            tag=case['name']+'-'+suffix
            path=folder/(tag+'.json')
            if not path.exists():
                if suffix=='20ns':check(tag+' receipt present', False)
                continue
            receipt=json.loads(path.read_text())
            record={'tag':tag,'wall_s':receipt.get('wall_s'),'completed':False}
            trace=folder/(tag+'.npz')
            if trace.exists():
                with np.load(trace) as z:
                    t=z['time_s'];v=z['output_v']
                    finite=all(np.all(np.isfinite(z[k])) for k in z.files)
                    monotonic=bool(len(t)>1 and np.all(np.diff(t)>=0))
                    complete=finite and monotonic and abs(t[-1]-contract['limits']['end_s'])<=receipt['step_s']
                    record.update(completed=bool(complete),end_s=float(t[-1]),points=len(t))
                    check(tag+' finite arrays and monotonic time',finite and monotonic)
                    check(tag+' receipt agrees with retained waveform duration',
                          bool(receipt['completed'])==bool(complete) and receipt.get('end_s')==float(t[-1]))
                    expected=np.interp(t,[0,10e-6,.001,.00101,.003],
                                       [0,case['input_low_v'],case['input_low_v'],case['input_high_v'],case['input_high_v']])
                    check(tag+' retained source follows declared VSYS stimulus',np.max(np.abs(z['input_v']-expected))<1e-7)
                    mask=t>=contract['limits']['post_startup_from_s']
                    if mask.any():
                        lo,hi=float(v[mask].min()),float(v[mask].max())
                        record.update(observed_post_startup_min_v=lo,observed_post_startup_max_v=hi)
                        check(tag+' retained extrema agree with receipt',lo==receipt['post_startup_min_v'] and hi==receipt['post_startup_max_v'])
                        record['rail_screen_passed']=bool(complete and lo>=3 and hi<=3.6)
                    else:record['rail_screen_passed']=False
            log=folder/(tag+'.log')
            record['solver_errors']=[s for s in log.read_text().splitlines() if 'Timestep too small' in s or 'aborted' in s] if log.exists() else []
            check(tag+' full declared transient completed',record['completed'],end_s=record.get('end_s'),solver_errors=record['solver_errors'])
            check(tag+' complete post-startup rail within 3.0–3.6 V',record.get('rail_screen_passed',False))
            attempts.append(record)

    complete=[r for r in attempts if r['completed'] and r['tag'].endswith('20ns')]
    refinement={'required':bool(complete),'reason':'No completed base case to select' if not complete else 'Worst rail margin'}
    if complete:
        worst=min(complete,key=lambda r:min(r['observed_post_startup_min_v']-3,3.6-r['observed_post_startup_max_v']))
        refined=next((r for r in attempts if r['tag']==worst['tag'].replace('20ns','10ns')),None)
        check('Declared worst-margin refinement completed',refined and refined['completed'])
        if refined and refined['completed']:
            delta=max(abs(worst[k]-refined[k]) for k in ['observed_post_startup_min_v','observed_post_startup_max_v'])
            check('Refined extrema agree within declared 10 mV',delta<=contract['limits']['refined_envelope_tolerance_v'])
            refinement.update(case=worst['tag'],maximum_extrema_difference_v=delta)

    model=folder/contract.get('model_filename','TPS63000-syntax-only.lib')
    check('Model bytes match declaration',sha(model)==contract['model_sha256'])
    if (folder/'table-semantics.json').exists():
        semantics=json.loads((folder/'table-semantics.json').read_text())
        # Tighten the retrospective audit near zero; global full-scale tolerance
        # alone can hide errors in nanoampere-scale sections of large tables.
        errors=[r for r in semantics['checks'] if abs(r['measured']-r['expected'])>1e-13+abs(r['expected'])*1e-9]
        check('Exact TABLE checks also meet point-relative tolerance',not errors,
              checks=len(semantics['checks']),failure_count=len(errors))
        check('TABLE measurements belong to candidate model',semantics['model_sha256']==sha(model)
              and sha(folder/'table-semantics.json')==contract['semantic_qualification_sha256'])
    else:
        raw=(BASE.parent/'models/TPS63000_TRANS.lib').read_text()
        check('Original model text only has duplicate PARAMS syntax repair',raw.replace('PARAMS: PARAMS:','PARAMS:')==model.read_text())
    result={'scope':contract['scope'],'model_promoted':False,'full_board_or_firmware_test':False,
            'all_declared_unit_checks_passed':all(c['passed'] for c in checks),
            'attempts':attempts,'refinement':refinement,'checks':checks,
            'failed_checks':[x for x in checks if not x['passed']],
            'limitations':contract['limits_of_inference'],
            'auditor_sha256':sha(Path(__file__))}
    (folder/'independent-audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['all_declared_unit_checks_passed','attempts','refinement','failed_checks']},indent=2))
    return result


if __name__=='__main__':
    result=audit(Path(sys.argv[1]).resolve())
    raise SystemExit(0 if result['all_declared_unit_checks_passed'] else 1)
