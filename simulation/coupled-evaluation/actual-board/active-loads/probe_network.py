"""Bridge/network bring-up only. This is NOT the circuit acceptance run."""
import pathlib,subprocess,json,ssl,urllib.request,time
HERE=pathlib.Path(__file__).resolve().parent;P=HERE/'private';out=HERE/'runs/network-bringup';out.mkdir(parents=True,exist_ok=True)
s=json.loads((P/'secrets.json').read_text());ctx=ssl.create_default_context(cafile=str(P/'ca.pem'))
def req(path,body=None):
 r=urllib.request.Request('https://127.0.0.1:18443'+path,data=json.dumps(body).encode() if body else None,headers={'Authorization':'Bearer '+s['caller'],'Content-Type':'application/json'})
 return json.loads(urllib.request.urlopen(r,context=ctx,timeout=20).read())
page=req('/pages',{'deviceId':'pager-active','title':'Power transition validation','body':'Wi-Fi and actual firmware\nבדיקת שילוב','choices':['Received','Help']});(out/'page.json').write_text(json.dumps(page))
ser=(out/'serial.log').open('w');p=subprocess.Popen([str(HERE/'bridge/target/release/pager-active-bridge'),str(HERE.parents[1]/'roms/esp32s3_rev0_rom.elf'),str(P/'pager.bin'),str(HERE.parent/'build/firmware.elf'),str(P)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=ser,text=True,bufsize=1)
def cmd(x):
 p.stdin.write(x+'\n');p.stdin.flush();r=p.stdout.readline().strip()
 if not r:raise RuntimeError('bridge stopped: '+x)
 return r
try:
 assert p.stdout.readline().strip()=='ready'
 for pin in [15,16,17,18,7,37]:cmd(f'gpio {pin} 1')
 for pin in [8,38]:cmd(f'gpio {pin} 0')
 cmd('adc 1 .94');cmd('adc 2 1.24');cmd('power 2.8')
 for i in range(1,4001):
  cmd(f'run {i*5000}');activity=cmd('activity')
  if i%200==0:print(i/200,activity,cmd('network'),flush=True)
  if i in [1000,2000,4000]:cmd('frame '+str(out/f'frame-{i}.rgb565'))
 p.stdin.write('quit\n');p.stdin.flush();p.wait(timeout=5)
finally:
 if p.poll() is None:p.terminate();p.wait(timeout=5)
 ser.close()
