"""Actual production firmware coupled to the unchanged power/ADC PCB topology."""
import argparse,sys,pathlib,subprocess,time,math,json,hashlib,shutil
from power_cycle import PowerCycleCircuit,HERE
BASE=HERE.parent;PROJECT=BASE.parents[2]
ap=argparse.ArgumentParser();ap.add_argument('--case',choices=['cycles','battery-only','battery-attach'],default='cycles');ap.add_argument('--quantum-us',type=int,default=5000);ap.add_argument('--spice-step-us',type=int,default=50);ap.add_argument('--original-model',action='store_true');args=ap.parse_args()
tag=f'{args.case}-{args.quantum_us}us-{args.spice_step_us}us'+('-original' if args.original_model else '')
out=HERE/'runs'/tag
if out.exists():
 history=HERE/'history';history.mkdir(exist_ok=True)
 shutil.move(str(out),str(history/(tag+'-'+str(time.time_ns()))))
out.mkdir(parents=True)
image=BASE/'build/pager.bin';elf=BASE/'build/firmware.elf'
assert hashlib.sha256(image.read_bytes()).hexdigest()=='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
rows=[];p=None;c=None;start=time.monotonic();serial=(out/'serial.log').open('w')
def command(line):
 p.stdin.write(line+'\n');p.stdin.flush();ans=p.stdout.readline().strip()
 if not ans:raise RuntimeError('MCU stopped on '+line)
 return ans
def stimulus(t):
 if args.case=='battery-only':return False,56000,10000,.08,3.4,'battery-only'
 if args.case=='battery-attach':
  if t<2:return False,56000,10000,.08,3.8,'battery-start'
  if t<3:return True,56000,10000,.08,3.8,'first-USB-default'
  if t<4:return True,22000,10000,.08,3.8,'first-USB-permitted'
  if t<7:return False,56000,10000,.08,3.8,'battery-return'
  return True,22000,10000,.08,3.8,'USB-return'
 if t<.8:return True,56000,10000,.02,3.8,'USB-default'
 if t<1.8:return True,22000,10000,.02,3.8,'USB-permitted'
 if t<4.8:return False,56000,10000,.02,3.8,'unplug-1'
 if t<5.6:return True,56000,10000,.02,3.8,'replug-default'
 if t<6.6:return True,22000,10000,.02,3.8,'replug-permitted'
 if t<7.3:return True,22000,5000,.02,3.8,'hot-cutoff'
 if t<8:return True,22000,10000,.02,3.8,'hot-recovery'
 if t<11:return False,56000,10000,.02,3.8,'unplug-2'
 if t<11.8:return True,22000,10000,.02,3.8,'replug-2'
 if t<12.5:return True,22000,25000,.02,3.8,'cold-cutoff'
 return True,22000,10000,.02,3.8,'cold-recovery'
def signals(r):
 for pin,net in [(1,'BAT_ADC'),(2,'VBUS_ADC')]:
  if not -.001<=r[net]<=3.3:raise RuntimeError(('invalid analog voltage',net,r[net]))
  assert command(f'adc {pin} {max(0,r[net]):.12g}')=='ok'
 for pin,net in [(7,'CHARGING_N'),(8,'POWER_GOOD_N'),(37,'CC_OUT1'),(38,'CC_OUT2')]:
  if .25*r['+3V3']<r[net]<.75*r['+3V3']:raise RuntimeError(('invalid digital voltage',net,r[net]))
  assert command(f'gpio {pin} {int(r[net]>.75*r["+3V3"])}')=='ok'
try:
 c=PowerCycleCircuit(args.original_model,args.spice_step_us);attached,rp,ntc,load,cell,label=stimulus(0)
 c.cmd(f'alter Vcell = {cell}');c.inputs(attached,5,rp,ntc,0,0,False,False,load)
 (out/'actual-power.cir').write_text(c.deck);held=c.initial();offset=held['time_s']
 p=subprocess.Popen([str(BASE/'bridge/target/release/pager-cosim-bridge'),str(BASE.parent/'roms/esp32s3_rev0_rom.elf'),str(image),str(elf)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=serial,text=True,bufsize=1)
 assert p.stdout.readline().strip()=='ready'
 for pin in [15,16,17,18]:assert command(f'gpio {pin} 1')=='ok'
 signals(held);t=0.;lat=0;enable=0;end=32.5 if args.case=='battery-only' else 9 if args.case=='battery-attach' else 13.3
 while t<end:
  if time.monotonic()-start>360:raise TimeoutError('360s local watchdog')
  attached,rp,ntc,load,cell,label=stimulus(t)
  d1=bool(enable&(1<<12));d2=bool(enable&(1<<13))
  e1=held['+3V3'] if lat&(1<<12) else 0;e2=held['+3V3'] if lat&(1<<13) else 0
  c.inputs(attached,5,rp,ntc,e1,e2,d1,d2,load)
  r=c.advance(offset+t+args.quantum_us/1e6);target=math.ceil((r['time_s']-offset)*1e6)
  assert command(f'gpio 15 {0 if args.case=="battery-only" and 31.5<t<31.65 else 1}')=='ok'
  state=command(f'run {target}').split();assert state[0]=='state'
  cyc,lat,enable,br,bn,vr,vn,ins,c0,c1=map(int,state[1:]);t=cyc/240e6
  tm=command('telemetry').split();assert tm[0]=='telemetry'
  seq,stamp,braw,vraw,bmv,vmv,cal,valid=[int(x,16) for x in tm[1:]]
  rows.append(dict(mcu_s=t,attached=attached,phase=label,ntc=ntc,load=load,cell=cell,gpio12=int(bool(lat&enable&(1<<12))),gpio13=int(bool(lat&enable&(1<<13))),backlight=int(bool(lat&enable&(1<<5))),gpio_enable=enable,sequence=seq,sampled_ms=stamp,battery_raw=braw,vbus_raw=vraw,battery_mv=bmv,vbus_mv=vmv,calibrated=cal,valid=valid,battery_conversions=bn,vbus_conversions=vn,instructions=ins,core0=c0,core1=c1,**r))
  signals(r);held=r
  if len(rows)==1 or int(t)>int(rows[-2]['mcu_s']):print(json.dumps({'t':t,'phase':label,'battery_mv':bmv,'vbus_mv':vmv,'rail':r['+3V3'],'ce':r['CHG_CE_N'],'charge_a':r['battery_charge_a']}),flush=True)
 p.stdin.write('quit\n');p.stdin.flush();p.wait(timeout=5)
 result={'completed':True,'case':args.case,'quantum_us':args.quantum_us,'spice_step_us':args.spice_step_us,'wall_s':time.monotonic()-start,'simulated_s':t,'circuit_settle_s':offset,'original_model':args.original_model,'firmware_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'u4_model_sha256':hashlib.sha256((BASE/'models/TLV7041.lib' if args.original_model else HERE/'TLV7041-ngspice.lib').read_bytes()).hexdigest(),'last':rows[-1]}
 (out/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='last'},indent=2))
except Exception as e:
 (out/'failure.json').write_text(json.dumps({'error':str(e),'rows_completed':len(rows)},indent=2));raise
finally:
 if p and p.poll() is None:p.terminate();p.wait(timeout=5)
 serial.close();(out/'trace.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
 if c:(out/'ngspice.log').write_text('\n'.join(c.lines))
