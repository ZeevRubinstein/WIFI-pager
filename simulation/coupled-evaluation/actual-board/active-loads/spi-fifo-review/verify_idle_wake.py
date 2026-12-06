"""Verify saved runtime evidence without changing the running experiment."""
from pathlib import Path
import base64
import hashlib
import json
import sqlite3

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = ACTIVE.parents[3]
TAG = 'fifo-idle-wake-5000us-50us-trap'
RUN = ACTIVE/'runs'/TAG
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    result = json.loads((RUN/'result.json').read_text())
    assert result['completed'] and not (RUN/'failure.json').exists()
    rows = [json.loads(x) for x in (RUN/'trace.jsonl').read_text().splitlines()]
    events = json.loads((RUN/'events.json').read_text())
    logs = [json.loads(x) for x in (RUN/'backend.jsonl').read_text().splitlines()]
    checks = []
    def check(name, ok, **details):
        checks.append(dict(check=name, passed=bool(ok), **details))
    protected = json.loads((HERE/'protected-before.json').read_text())
    check('All protected source/board/firmware/prior evidence bytes preserved',
          all(sha(ROOT/p)==h for p,h in protected.items()), files=len(protected))
    contract = json.loads((HERE/'contract.json').read_text())
    check('Predeclared driver unchanged during execution', sha(HERE/'run_idle_wake.py')==contract['driver_sha256'])
    models = json.loads((RUN/'model-manifest.json').read_text())
    baseline = json.loads((ACTIVE/'runs/battery-only-5000us-50us-trap/model-manifest.json').read_text())
    check('Same limited model versions as previous integrated battery run', models==baseline)
    check('Saved model copies intact', all(sha(RUN/'model-snapshot'/p)==h for p,h in models.items()))
    coverage=json.loads((ACTIVE/'passive-coverage.json').read_text())['included']
    deck=(RUN/'actual-power.cir').read_text().splitlines()
    def node(name):
        return '0' if name=='GND' else 'n_'+name.replace('+','P').replace('-','_').replace('~','_').replace('{','').replace('}','').replace('(','_').replace(')','_')
    expected=[[ref,node(p['pins']['1']),node(p['pins']['2']),p['value'].replace('M','meg').replace('H','')] for ref,p in coverage.items()]
    check('All 77 board power/key passives retain both nets and values',len(expected)==77 and all(e in [l.split() for l in deck] for e in expected))
    sleep=next(e for e in events if e['kind']=='idle-display-slept')
    idle=next(e for e in events if e['kind']=='idle-polling-verified')
    created=[e for e in events if e['kind']=='page-created']
    check('Display sleeps after 30-second idle timer and before 33s',30<=sleep['t']<=33)
    sleep_rows=[r for r in rows if sleep['t']<=r['mcu_s']<created[0]['t']]
    check('Screen remains asleep with backlight/motor off before new message',len(sleep_rows)>100 and all(r['panel_sleeping'] and not r['backlight'] and not r['motor'] for r in sleep_rows))
    check('Authenticated polling continues after screen sleeps',idle['polls_after_sleep']>=1)
    check('No USB source powers initial 35-second idle phase',all(not r['attached'] and abs(r['VBUS'])<.001 and abs(r['usb_current_a'])<1e-8 and r['battery_charge_a']<0 for r in rows if r['mcu_s']<created[0]['t']))
    transitions=[r for a,r in zip(rows,rows[1:]) if a['attached']!=r['attached']]
    check('USB attach/remove/replug all occur during actual motor drive',len(transitions)==3 and [r['attached'] for r in transitions]==[True,False,True] and all(r['motor'] and r['motor_a']>.1 for r in transitions),times_s=[r['mcu_s'] for r in transitions])
    # environment.rs report() exports s.panel.resets, not an MCU reset counter.
    check('No further LCD resets after its initialization',len({r['resets'] for r in rows if r['mcu_s']>1})==1)
    check('Only the initial MCU boot banner is present in captured serial output',(RUN/'serial.log').read_text().count('ESP-ROM:esp32s3-')==1)
    check('Every monitored MCU supply point remains within 3.0..3.6V',all(3<=r['rail_min_v']<=r['rail_max_v']<=3.6 for r in rows))
    check('Every monitored LCD supply point remains within 2.5..3.3V',all(2.5<=r['lcd_min_v']<=r['lcd_max_v']<=3.3 for r in rows))
    check('Both U4 channels stay connected to actual VBUS',all(abs(r['u4a_supply_v']-r['VBUS'])<1e-6 and abs(r['u4b_supply_v']-r['VBUS'])<1e-6 for r in rows))
    check('Production ADC telemetry remains calibrated and fresh',all(r['telemetry'][6:]==[1,1] and 0<=1000*r['mcu_s']-r['telemetry'][1]<350 for r in rows if r['mcu_s']>1))
    check('Both ADC channels continue sampling',rows[-1]['battery_conversions']>1000 and rows[-1]['vbus_conversions']>1000)
    check('All device API responses succeed for the authenticated test identity',all(x['status']==200 and x['actor']=='pager-active' for x in logs if x['path'].startswith('/device/')))
    with sqlite3.connect(f'file:{ACTIVE/"private"/(TAG+".sqlite")}?mode=ro',uri=True) as db:
        records={r[0]:r for r in db.execute('SELECT id,screens,answer,payload FROM pages')}
    check('Three pages have persisted first-choice answers',len(records)==3 and all(r[2]==0 and json.loads(r[3])['choices'][r[2]]=='Received' for r in records.values()))
    check('Device PUT acknowledged once per page',sum(x['method']=='PUT' and x['path'].startswith('/device/') for x in logs)==3)
    for ident,record in records.items():
        frames=json.loads(record[1])
        for index in [0,1]:
            bits=base64.b64decode(frames[index]);raw=(RUN/f'{ident}-{index}.rgb565').read_bytes()
            n=320*(240 if index==0 else 209)
            expected=b''.join(b'\0\0' if bits[i//8]&(128>>(i%8)) else b'\xff\xff' for i in range(n))
            check('Saved SPI pixels exactly match backend bitmap',raw[:n*2]==expected,page=ident,index=index,pixels=n)
    first_frames=[e for e in events if e['kind']=='bitmap-verified' and e['index']==0]
    latency=[frame['t']-page['t'] for page,frame in zip(created,first_frames)]
    check('All three complete message frames arrive within five simulated seconds',len(latency)==3 and all(0<t<=5 for t in latency),seconds=latency)
    check('WPA2 association retained','state Associated' in (RUN/'network.txt').read_text())
    check('No simulated TCP connection failures','(0 failed)' in (RUN/'network.txt').read_text())
    report=dict(status='LIMITED_FUNCTIONAL_INTEGRATION_PASS' if all(c['passed'] for c in checks) else 'FAILED',
                full_electrical_qualification=False,physical_latency_proven=False,battery_runtime_proven=False,
                reset_observation_scope='Trace resets is the LCD panel count; serial has one initial MCU boot banner. This is not MCU brownout/reset qualification.',
                simulated_s=result['simulated_s'],wall_s=result['wall_s'],sleep_s=sleep['t'],
                message_latency_simulated_s=latency,
                rail_range_v=[min(r['rail_min_v'] for r in rows),max(r['rail_max_v'] for r in rows)],
                lcd_range_v=[min(r['lcd_min_v'] for r in rows),max(r['lcd_max_v'] for r in rows)],
                passed=sum(c['passed'] for c in checks),total=len(checks),checks=checks,
                protected_sha256=protected)
    (HERE/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['checks','protected_sha256']},indent=2))
    for c in checks:
        if not c['passed']:print('FAIL',c)
    assert report['status']=='LIMITED_FUNCTIONAL_INTEGRATION_PASS'


if __name__=='__main__':main()
