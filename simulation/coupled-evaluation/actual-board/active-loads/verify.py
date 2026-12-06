"""Acceptance evidence, with incomplete model qualification kept separate."""
import pathlib,json,hashlib,sys
HERE=pathlib.Path(__file__).resolve().parent;PROJECT=HERE.parents[3]
checks=[];stats=[];qualification_failures=[]
def check(name,passed,**details):checks.append(dict(check=name,passed=bool(passed),**details))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for name,digest in [('jlc','c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379'),('pcbway','7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d')]:
 check(name+' PCB bytes unchanged',sha(PROJECT/f'design-studies/compact-radio/electronics/Pager-Compact-direct-{name}.kicad_pcb')==digest)
for name,digest in json.loads((HERE.parent/'build/source-manifest.json').read_text()).items():check('production source unchanged: '+name,sha(PROJECT/name)==digest)
check('production flash unchanged',sha(HERE.parent/'build/pager.bin')=='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b')
original=(HERE.parent/'build/pager.bin').read_bytes();configured=(HERE/'private/pager.bin').read_bytes()
check('synthetic provision changes NVS only',original[:0x7e0000]==configured[:0x7e0000] and original[0x7f0000:]==configured[0x7f0000:])
check('U4 qualified port unchanged',sha(HERE.parent/'usb-removal/TLV7041-ngspice.lib')=='9117f836c4b2a14191eb56c60eaf2a40902380943cccba66547bca51510667d9')
for f in sorted((HERE/'qualification').glob('*-envelope.json')):
 d=json.loads(f.read_text())
 for c in d['checks']:check(d['part']+' limited envelope: '+c['check'],c['passed'],value=c['value'])
old=json.loads((HERE/'qualification/U7-latch-original.json').read_text());new=json.loads((HERE/'qualification/U7-latch-port.json').read_text())
check('U7 numerical port retains all original latch truth cases',old['passed'] and new['passed'] and len(old['checks'])==len(new['checks'])==11)
check('U7 latch timing agrees within 1ns',len(old['edges_s'])==len(new['edges_s']) and all(abs(x-y)<1e-9 for x,y in zip(old['edges_s'],new['edges_s'])))
for f in ['motor.json','U2-hysteresis.json','active-stress-50us-trap.json','active-stress-25us-trap.json']:
 d=json.loads((HERE/'qualification'/f).read_text())
 for c in d['checks']:check(f+': '+c['check'],c['passed'])
stress=json.loads((HERE/'qualification/active-stress-25us-trap.json').read_text())
if not stress.get('completed') or not stress.get('passed'):
 qualification_failures.append(dict(check='Heavy-load 25us stress refinement',reason=stress.get('error','stress checks failed')))
gear=json.loads((HERE/'qualification/active-stress-50us-gear.json').read_text())
if not gear.get('completed') or not gear.get('passed'):
 qualification_failures.append(dict(check='Heavy-load Gear integration',reason=gear.get('error','stress checks failed')))
for name,reason in [('U3','Original syntax failure; syntax-only port still fails transient convergence'),('U8','Manufacturer 10MHz model has invalid output overshoot at 2.8V VCC'),('U10','Manufacturer model does not produce enabled output in qualification')]:
 qualification_failures.append(dict(check=name+' manufacturer model',reason=reason))
for tag in ['cycles-5000us-50us-trap','battery-only-5000us-50us-trap','cycles-2500us-25us-trap']:
 p=HERE/'runs'/tag;d=json.loads((p/'result.json').read_text());rows=[json.loads(x) for x in (p/'trace.jsonl').read_text().splitlines()];events=json.loads((p/'events.json').read_text());logs=[json.loads(x) for x in (p/'backend.jsonl').read_text().splitlines()]
 check(tag+': completed',d['completed'])
 models=json.loads((p/'model-manifest.json').read_text())
 check(tag+': recorded model snapshots intact',all(sha(p/'model-snapshot'/name)==digest for name,digest in models.items()))
 check(tag+': correct final model versions',models['active.lib']==sha(HERE/'models/active.lib') and models['TLV75728P_TRANS-port.lib']==sha(HERE/'models/TLV75728P_TRANS-port.lib'))
 deck=(p/'actual-power.cir').read_text()
 coverage=json.loads((HERE/'passive-coverage.json').read_text())
 check(tag+': all 77 actual power/key passives present',all(any(l.startswith(ref+' ') for l in deck.splitlines()) for ref in coverage['included']))
 def n(name):return '0' if name=='GND' else 'n_'+name.replace('+','P').replace('-','_').replace('~','_').replace('{','').replace('}','').replace('(','_').replace(')','_')
 def passive_match(lines):
  for ref,part in coverage['included'].items():
   expected=[ref,n(part['pins']['1']),n(part['pins']['2']),part['value'].replace('M','meg').replace('H','')]
   if not any(l.split()==expected for l in lines):return False
  return True
 check(tag+': passive values and both nets match PCB export',passive_match(deck.splitlines()))
 check(tag+': coverage checker rejects removed C2',not passive_match([l for l in deck.splitlines() if not l.startswith('C2 ')]))
 check(tag+': actual reset node stays released',all(r['EN']>.75*r['+3V3'] for r in rows))
 keyrows=[r for r in rows if r['KEY_OK']<.1]
 check(tag+': key gestures traverse physical switch and RC node',len(keyrows)>20)
 for c in d['checks']:check(tag+': '+c['check'],c['pass_'])
 check(tag+': no backend device errors',all(x['status']==200 for x in logs if x['path'].startswith('/device/')))
 check(tag+': actual device PUT per page',sum(x['method']=='PUT' and x['status']==200 and x['actor']=='pager-active' for x in logs)==len(d['pages']))
 frames=[e for e in events if e['kind']=='bitmap-verified' and e['index']==0]
 delays=[e['t']-page['created_s'] for e,page in zip(frames,d['pages'])]
 check(tag+': connected arrivals rendered within five simulated seconds',len(delays)==len(d['pages']) and all(0<x<5 for x in delays[1:]),seconds=delays,scope='initial Wi-Fi boot excluded; simulator timing, not RF latency guarantee')
 check(tag+': WPA2 association retained','state Associated' in (p/'network.txt').read_text())
 check(tag+': no TCP connection failures','(0 failed)' in (p/'network.txt').read_text())
 check(tag+': both MCU cores ran',rows[-1]['core0']>1e6 and rows[-1]['core1']>1e6)
 check(tag+': every monitored 3V3 analog point valid',all(3<=r['rail_min_v']<=r['rail_max_v']<=3.6 for r in rows))
 check(tag+': every monitored LCD analog point valid',all(2.5<=r['lcd_min_v']<=r['lcd_max_v']<=3.3 for r in rows))
 check(tag+': physical U4 supplies track VBUS',all(abs(r['u4a_supply_v']-r['VBUS'])<1e-6 and abs(r['u4b_supply_v']-r['VBUS'])<1e-6 for r in rows))
 check(tag+': real ADC conversions both channels',rows[-1]['battery_conversions']>300 and rows[-1]['vbus_conversions']>300)
 fresh=[r for r in rows if r['mcu_s']>1]
 check(tag+': calibrated valid production telemetry',all(r['telemetry'][6:]==[1,1] for r in fresh))
 check(tag+': telemetry refreshes',all(0<=r['mcu_s']*1000-r['telemetry'][1]<350 for r in fresh))
 edge=[]
 for r in rows:
  for x in r['edges'].split(','):
   if x:
    cycle,pin,on=map(int,x.split(':'))
    if pin==6:edge.append((cycle/240e6,on))
 widths=[edge[i+1][0]-edge[i][0] for i in range(0,len(edge)-1,2)]
 check(tag+': one firmware motor pulse per page',len(widths)==len(d['pages']))
 check(tag+': motor pulse timing',all(.115<=w<=.14 for w in widths),seconds=widths)
 check(tag+': motor power comes through real Q2 branch',max(r['motor_a'] for r in rows)>.11)
 changes=[r for prev,r in zip(rows,rows[1:]) if prev['attached']!=r['attached']]
 if d['case']=='cycles':
  check(tag+': two unplugs and one replug',len(changes)==3 and [r['attached'] for r in changes]==[False,True,False])
  check(tag+': transitions overlap motor/backlight/TX envelope',all(r['motor'] and r['backlight'] and r['load']==.355 and r['motor_a']>.1 for r in changes))
 else:
  check(tag+': no USB at any point',all(not r['attached'] and abs(r['usb_current_a'])<1e-8 and abs(r['VBUS'])<.001 for r in rows))
  check(tag+': battery supplies every active interval',all(r['battery_charge_a']<0 for r in rows))
 stat=dict(run=tag,simulated_s=d['simulated_s'],pages=len(d['pages']),rail_min_v=min(r['rail_min_v'] for r in rows),rail_max_v=max(r['rail_max_v'] for r in rows),lcd_min_v=min(r.get('lcd_min_v',r['LCD_2V8']) for r in rows),lcd_max_v=max(r.get('lcd_max_v',r['LCD_2V8']) for r in rows),peak_battery_discharge_a=-min(r['battery_charge_a'] for r in rows),peak_motor_a=max(r['motor_a'] for r in rows),tx_packets=sum(r['tx'] for r in rows),rx_packets=sum(r['rx'] for r in rows),pixels_written=rows[-1]['pixels'],motor_width_s=widths)
 stats.append(stat)
check('refinement maintains rail envelope',abs(stats[0]['rail_min_v']-stats[2]['rail_min_v'])<.01 and abs(stats[0]['rail_max_v']-stats[2]['rail_max_v'])<.01)
result=dict(scope='actual firmware integration within explicit limited IC and load models',full_electrical_qualification=False,passed=sum(c['passed'] for c in checks),total=len(checks),checks=checks,qualification_failures=qualification_failures,runs=stats)
(HERE/'verification.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='checks'},indent=2))
for c in checks:
 if not c['passed']:print('FAIL',c)
sys.exit(0 if all(c['passed'] for c in checks) else 1)
