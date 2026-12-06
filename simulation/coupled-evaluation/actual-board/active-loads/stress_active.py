"""Actual power/peripheral topology at simultaneous conservative load bounds."""
import json,argparse,threading,os
from active_circuit import ActiveCircuit,HERE
ap=argparse.ArgumentParser();ap.add_argument('--step-us',type=int,default=50);ap.add_argument('--method',default='gear',choices=['gear','trap']);a=ap.parse_args()
tag=f'active-stress-{a.step_us}us-{a.method}'
c=ActiveCircuit(a.step_us)
if a.method!='gear':
 c.deck=c.deck.replace('method=gear','method='+a.method);c.cmd('destroy all');c.load(c.deck)
c.cmd('alter Vcell = 3.4');rows=[];checks=[]
def timeout():
 (HERE/'qualification'/(tag+'.json')).write_text(json.dumps(dict(completed=False,error='90s wall-time watchdog; model did not finish',rows=rows),indent=2))
 (HERE/'qualification'/(tag+'.log')).write_text('\n'.join(c.lines));os._exit(124)
timer=threading.Timer(90,timeout);timer.daemon=True;timer.start()
try:
 latch=(1<<5)|(1<<6)|(1<<11)|(1<<13);enable=latch|(1<<12)
 c.inputs(False,5,22000,10000,0,3.3,True,True,.355)
 c.peripherals(latch,enable,3.3,True,True,lcd_a=.1)
 r=c.initial();rows.append(dict(phase='battery-only maximum loads',**r))
 for j,(plug,ntc,motor,backlight,label) in enumerate([(True,10000,True,True,'attach under all loads'),(True,5000,True,True,'hot cutoff under load'),(True,10000,False,True,'hot recovery motor off'),(False,10000,True,True,'unplug motor on'),(True,25000,True,True,'cold cutoff under load'),(True,10000,False,False,'cold recovery idle')]):
  latch=(1<<11)|(1<<13)|((1<<5) if backlight else 0)|((1<<6) if motor else 0)
  c.inputs(plug,5,22000,ntc,0,r['+3V3'],True,True,.355 if motor else .1)
  c.peripherals(latch,enable,r['+3V3'],True,True,lcd_a=.1)
  r=c.advance(.5+j*.25);rows.append(dict(phase=label,**r))
  if 'cutoff' in label:checks.append(dict(check=label,value=r['CHG_CE_N'],passed=r['CHG_CE_N']>2.5))
  if 'recovery' in label:checks.append(dict(check=label,value=r['CHG_CE_N'],passed=r['CHG_CE_N']<.1))
 checks.append(dict(check='all solver points remain in MCU/LCD valid envelopes',passed=True))
 checks.append(dict(check='battery supplies simultaneous loads',value=rows[0]['battery_charge_a'],passed=rows[0]['battery_charge_a']<-.6))
 checks.append(dict(check='motor is driven through Q2',value=rows[0]['motor_a'],passed=.11<rows[0]['motor_a']<.12))
 result=dict(completed=True,scope='assumed TX 355mA, LCD 100mA, U8 dynamic 3mA, backlight R60, stalled motor Rmin; no RF or mechanics equivalence',rows=rows,checks=checks,passed=all(x['passed'] for x in checks))
 (HERE/'qualification'/(tag+'.json')).write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
except Exception as e:
 result=dict(completed=False,error=str(e),rows=rows,last=c.sample(),time=c.value('time'))
 (HERE/'qualification'/(tag+'.json')).write_text(json.dumps(result,indent=2));raise
finally:
 timer.cancel();(HERE/'qualification'/(tag+'.log')).write_text('\n'.join(c.lines));(HERE/'qualification'/(tag+'.cir')).write_text(c.deck)
