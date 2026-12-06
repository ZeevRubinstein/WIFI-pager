"""Actual application, WPA2/TLS backend, SPI pixels and physical power nets.

The radio's current envelope is explicitly assumed, triggered by packet events.
No firmware functions are replaced; no GPIO/ADC fixture rewires the PCB.
"""
import pathlib,subprocess,sys,json,time,ssl,urllib.request,sqlite3,base64,math,hashlib,argparse,shutil,signal
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
from active_circuit import ActiveCircuit,HERE
STUDY=pathlib.Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--case',choices=['idle-wake'],default='idle-wake');ap.add_argument('--quantum-us',type=int,default=5000);ap.add_argument('--spice-step-us',type=int,default=50);ap.add_argument('--method',choices=['gear','trap'],default='trap');a=ap.parse_args()
tag=f'fifo-{a.case}-{a.quantum_us}us-{a.spice_step_us}us'+('-trap' if a.method=='trap' else '');out=HERE/'runs'/tag;P=HERE/'private'
if out.exists():raise FileExistsError('Preserve existing evidence; choose a new run configuration')
out.mkdir(parents=True);db=P/(tag+'.sqlite')
if db.exists():db.rename(P/(tag+'-previous-'+str(time.time_ns())+'.sqlite'))
s=json.loads((P/'secrets.json').read_text());ctx=ssl.create_default_context(cafile=str(P/'ca.pem'))
original=(HERE.parent/'build/pager.bin').read_bytes();image=(P/'pager.bin').read_bytes()
assert hashlib.sha256(original).hexdigest()=='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
assert image[:0x7e0000]==original[:0x7e0000] and image[0x7f0000:]==original[0x7f0000:]
def req(path,body=None):
 r=urllib.request.Request('https://127.0.0.1:18443'+path,data=json.dumps(body).encode() if body else None,headers={'Authorization':'Bearer '+s['caller'],'Content-Type':'application/json'})
 return json.loads(urllib.request.urlopen(r,context=ctx,timeout=20).read())
backend=None;p=None;c=None;rows=[];events=[];pages=[];checks=[];start=time.monotonic();serial=(out/'serial.log').open('w');bl=(out/'backend-process.log').open('w');tf=(out/'trace.jsonl').open('w')
def event(kind,**kw):
 v=dict(kind=kind,t=t,**kw);events.append(v);print(json.dumps(v),flush=True)
def cmd(x):
 p.stdin.write(x+'\n');p.stdin.flush();v=p.stdout.readline().strip()
 if not v:raise RuntimeError('MCU stopped: '+x)
 return v
def signals(r):
 for pin,n in [(1,'BAT_ADC'),(2,'VBUS_ADC')]:
  assert -.001<=r[n]<=3.3,(n,r[n]);cmd(f'adc {pin} {max(0,r[n])}')
 for pin,n in [(7,'CHARGING_N'),(8,'POWER_GOOD_N'),(37,'CC_OUT1'),(38,'CC_OUT2')]:
  assert not .25*r['+3V3']<r[n]<.75*r['+3V3'],(n,r[n]);cmd(f'gpio {pin} {int(r[n]>.75*r["+3V3"])}')
 for pin,n in c.keys.items():
  # Read the actual pull-up/capacitor/switch node; never inject key GPIOs.
  cmd(f'gpio {pin} {int(r[n]>.5*r["+3V3"])}')
 assert r['EN']>.75*r['+3V3'],'reset rail invalid'
 assert 2.5<r['LCD_2V8']<3.0,('LCD supply invalid',r['LCD_2V8'])
 assert r['VSYS']>=2.4,('outside qualified U3 envelope',r['VSYS'])
 cmd(f'power {r["LCD_2V8"]}')
def newpage():
 page=req('/pages',{'deviceId':'pager-active','title':f'Power test {len(pages)+1}','body':'Real firmware through Wi-Fi\nUSB and battery transition\nבדיקת שילוב','choices':['Received','Help']})
 page['created_s']=t;page['attached_at_create']=attached;pages.append(page);event('page-created',id=page['id'],attached=attached)
 return page
def database():
 with sqlite3.connect(db) as d:return d.execute('SELECT id,screens,answer FROM pages ORDER BY seq').fetchall()
def frame_match(pid,index):
 records={r[0]:r for r in database()};frames=json.loads(records[pid][1]);expected=base64.b64decode(frames[index]);path=out/f'{pid}-{index}.rgb565';cmd('frame '+str(path));raw=path.read_bytes()
 # Firmware overlays a footer only for choices. Compare the untouched content.
 n=320*(209 if index else 240);match=sum(raw[2*i:2*i+2]==(b'\0\0' if expected[i//8]&(128>>(i%8)) else b'\xff\xff') for i in range(n))
 return match==n,match,n
t=0.;attached=False;lat=enable=0;tx_until=rx_until=0.;awake=True;spi_busy=False;last_pixels=0;motor_seen=False;motor_at=None;switched=False;stage='idle';key_until=None;next_action=0.;page=None;done_at=None;sleep_at=None;idle_poll_baseline=None;idle_verified=False
def interrupted(signum,frame):raise InterruptedError('simulation interrupted; partial run is not accepted')
signal.signal(signal.SIGTERM,interrupted)
try:
 backend=subprocess.Popen(['node',str(HERE/'backend.mjs'),tag],stdout=bl,stderr=bl)
 for _ in range(100):
  if backend.poll() is not None:raise RuntimeError('backend startup failed')
  try:req('/devices');break
  except OSError:time.sleep(.05)
 else:raise RuntimeError('backend did not listen')
 c=ActiveCircuit(a.spice_step_us,method=a.method);c.cmd(f'alter Vcell = {3.4}')
 c.inputs(attached,5,22000,10000,0,0,False,False,.1);c.peripherals(0,0,3.3)
 snap=out/'model-snapshot';snap.mkdir()
 model_hashes={}
 for source in [HERE/'models/active.lib',HERE/'models/TLV75728P_TRANS-port.lib',HERE.parent/'usb-removal/TLV7041-ngspice.lib']:
  data=source.read_bytes();(snap/source.name).write_bytes(data);model_hashes[source.name]=hashlib.sha256(data).hexdigest()
 (out/'model-manifest.json').write_text(json.dumps(model_hashes,indent=2))
 (out/'actual-power.cir').write_text(c.deck);held=c.initial();offset=held['time_s']
 p=subprocess.Popen([str(STUDY/'bridge/target/release/pager-fifo-bridge'),str(HERE.parents[1]/'roms/esp32s3_rev0_rom.elf'),str(P/'pager.bin'),str(HERE.parent/'build/firmware.elf'),str(STUDY/'private')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=serial,text=True,bufsize=1)
 assert p.stdout.readline().strip()=='ready'
 for pin in [15,16,17,18]:cmd(f'gpio {pin} 1')
 signals(held)
 while t<90:
  if time.monotonic()-start>1500:raise TimeoutError('local watchdog 1500 seconds')
  if motor_at is not None and not switched and t>motor_at+.02:
   if a.case=='idle-wake':
    attached=not attached;event('usb-attach' if attached else 'usb-remove',page=len(pages),motor_high=bool(lat&enable&(1<<6)))
   switched=True
  if key_until is not None and t>=key_until:c.key(16,False);key_until=None
  if stage in ['advance','confirm','send'] and t>=next_action and key_until is None:
   c.key(16,True);key_until=t+.10;event('key-OK',stage=stage)
   stage={'advance':'wait-choice','confirm':'send','send':'wait-reply'}[stage];next_action=t+.55
  load=.355 if t<tx_until else .145 if t<rx_until else .1
  c.inputs(attached,5,22000,10000,held['+3V3'] if lat&(1<<12) else 0,held['+3V3'] if lat&(1<<13) else 0,bool(enable&(1<<12)),bool(enable&(1<<13)),load)
  c.peripherals(lat,enable,held['+3V3'],awake,spi_busy)
  r=c.advance(offset+t+a.quantum_us/1e6);target=math.ceil((r['time_s']-offset)*1e6)
  st=cmd(f'run {target}').split();cyc,lat,enable,br,bn,vr,vn,ins,c0,c1=map(int,st[1:]);t=cyc/240e6
  ac=cmd('activity').split();pixels,spi,sleeping,on,bad,tx,rx,resets=map(int,ac[1:9]);assert bad==0,'wrong SPI pins'
  edges=ac[9] if len(ac)>9 else ''
  if tx:tx_until=t+.02
  if rx:rx_until=t+.02
  spi_busy=pixels>last_pixels;last_pixels=pixels;awake=not sleeping
  if lat&enable&(1<<6) and not motor_seen:motor_seen=True;motor_at=t;event('motor-on',page=len(pages))
  tm=[int(x,16) for x in cmd('telemetry').split()[1:]]
  row=dict(mcu_s=t,attached=attached,load=load,backlight=bool(lat&enable&(1<<5)),panel_sleeping=bool(sleeping),motor=bool(lat&enable&(1<<6)),gpio12=bool(lat&enable&(1<<12)),gpio13=bool(lat&enable&(1<<13)),pixels=pixels,spi_bytes=spi,tx=tx,rx=rx,resets=resets,edges=edges,telemetry=tm,battery_conversions=bn,vbus_conversions=vn,core0=c0,core1=c1,**r)
  rows.append(row);tf.write(json.dumps(row)+'\n');signals(r);held=r
  if len(rows)==1 or int(t*5)>int(rows[-2]['mcu_s']*5):
   logs=[json.loads(x) for x in (out/'backend.jsonl').read_text().splitlines()]
   if sleep_at is None and t>10 and sleeping and not row['backlight']:
    sleep_at=t;idle_poll_baseline=sum(x['path']=='/device/next' and x['status']==200 for x in logs)
    event('idle-display-slept',poll_count=idle_poll_baseline,backlight=row['backlight'])
   if stage=='idle' and t>=35:
    assert sleep_at is not None and sleep_at<=33,('display did not sleep by 33s',sleep_at)
    assert sleeping and not row['backlight'] and not row['motor'],'idle outputs are active'
    polls=sum(x['path']=='/device/next' and x['status']==200 for x in logs)
    assert polls>idle_poll_baseline,('no successful poll after display sleep',polls,idle_poll_baseline)
    idle_verified=True;checks.append(dict(check='display asleep with backlight/motor off while authenticated polling continues',pass_=True,sleep_s=sleep_at,polls_after_sleep=polls-idle_poll_baseline))
    event('idle-polling-verified',polls_after_sleep=polls-idle_poll_baseline)
    page=newpage();stage='page'
   if stage in ['page','wait-choice']:
    idx=0 if stage=='page' else 1
    if any(x['path']==f'/device/pages/{page["id"]}/screens/{idx}' and x['status']==200 for x in logs):
     ok,match,total=frame_match(page['id'],idx)
     if ok:
      if idx==0:
       latency=t-page['created_s'];checks.append(dict(check='message-to-complete-SPI-frame within five simulated seconds',page=page['id'],seconds=latency,pass_=latency<=5));assert latency<=5,('message latency',latency)
      checks.append(dict(check='SPI bitmap equals real backend frame',page=page['id'],index=idx,pixels=total,pass_=True));event('bitmap-verified',index=idx,pixels=total)
      stage='advance' if idx==0 else 'confirm';next_action=t+.4
   if stage=='wait-reply' and t>=next_action:
    answer=req('/pages/'+page['id'])
    if answer['status']=='answered':
     page.update(answered_s=t,reply=answer['reply']);event('reply-stored',id=page['id'],reply=answer['reply'],attached=attached)
     checks.append(dict(check='actual firmware reply saved by actual backend',pass_=answer['index']==0,page=page['id']))
     if len(pages)<3:
      page=newpage();stage='page';motor_seen=False;motor_at=None;switched=False
     else:stage='done';done_at=t
  if done_at is not None and t>done_at+2:break
  if len(rows)==1 or int(t)>int(rows[-2]['mcu_s']):print(json.dumps(dict(t=t,stage=stage,attached=attached,rail=r['+3V3'],lcd=r['LCD_2V8'],load=load,motor_a=r['motor_a'],pixels=pixels)),flush=True)
 assert stage=='done',('not all actual firmware transactions completed',stage,t)
 network=cmd('network');(out/'network.txt').write_text(network)
 p.stdin.write('quit\n');p.stdin.flush();p.wait(timeout=5)
 result=dict(completed=True,case=a.case,wall_s=time.monotonic()-start,simulated_s=t,pages=pages,checks=checks,scope='idle/wake functional integration only; unchanged bounded IC/load models, U3/U8/U10 qualification and physical runtime unresolved',idle_sleep_s=sleep_at,idle_polling_verified=idle_verified,quantum_us=a.quantum_us,spice_step_us=a.spice_step_us,method=a.method)
 (out/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
except Exception as e:
 (out/'failure.json').write_text(json.dumps(dict(error=str(e),simulated_s=t,rows=len(rows)),indent=2));raise
finally:
 for proc in [p,backend]:
  if proc and proc.poll() is None:proc.terminate();proc.wait(timeout=10)
 serial.close();bl.close();tf.close();(out/'events.json').write_text(json.dumps(events,indent=2))
 if c:(out/'ngspice.log').write_text('\n'.join(c.lines))
