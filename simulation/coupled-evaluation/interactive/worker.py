"""Interactive host for the previously tested actual-firmware/circuit bridge.

Commands change external USB attachment or physical key switches, never MCU
key GPIOs directly. Existing models, firmware, bridge and backend are reused.
One worker process owns one ngspice instance and its two child processes.
"""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import select
import shutil
import signal
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import urllib.request

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ACTIVE = HERE.parent/'actual-board/active-loads'
STUDY = ACTIVE/'spi-fifo-review'
PRIVATE = ACTIVE/'private'
sys.path.insert(0, str(ACTIVE))
from active_circuit import ActiveCircuit

KEYS = {'prev':18, 'next':17, 'ok':16, 'back':15}
commands = queue.Queue()


def emit(kind, **data):
    print(json.dumps(dict(type=kind, **data),allow_nan=False),flush=True)


def incoming():
    try:
        for line in sys.stdin:
            try: commands.put(json.loads(line))
            except Exception as e: emit('protocol-error',error=str(e))
    finally: commands.put({'action':'stop'})


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def run(tag):
    if not tag.startswith('interactive-') or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in tag):
        raise ValueError('invalid session name')
    folder = PRIVATE/tag
    folder.mkdir(mode=0o700)
    out = ACTIVE/'runs'/tag
    out.mkdir()
    backend = bridge = circuit = None
    streams = []
    pending_key = None
    started = time.monotonic()
    t = 0.
    stopping = False
    completed = False
    def interrupt(signum,frame):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM,interrupt)
    signal.signal(signal.SIGINT,interrupt)
    def cmd(command):
        bridge.stdin.write(command+'\n');bridge.stdin.flush()
        if not select.select([bridge.stdout],[],[],20)[0]:
            raise TimeoutError('MCU command timed out: '+command.split()[0])
        value = bridge.stdout.readline().strip()
        if not value:raise RuntimeError('MCU exited during '+command.split()[0])
        return value
    try:
        emit('phase',label='Verifying the tested firmware, circuit and bridge')
        original=ACTIVE.parent/'build/pager.bin'
        configured=PRIVATE/'pager.bin'
        raw=original.read_bytes(); image=configured.read_bytes()
        if digest(original)!='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b':
            raise RuntimeError('Production image changed')
        if raw[:0x7e0000]!=image[:0x7e0000] or raw[0x7f0000:]!=image[0x7f0000:]:
            raise RuntimeError('Configured image changed outside test NVS')
        # A separate local receipt pins the tested native bridge and input files.
        expected=json.loads((HERE/'inputs.json').read_text())
        for name, value in expected['files'].items():
            if digest(ROOT/name)!=value:raise RuntimeError('Interactive simulator input changed: '+name)
        (folder/'inputs.json').write_text(json.dumps(expected,indent=2)+'\n')
        shutil.copy2(STUDY/'private/ap.txt',folder/'ap.txt')
        (folder/'ap.txt').chmod(0o600)
        ctx=ssl.create_default_context(cafile=str(PRIVATE/'ca.pem'))
        secrets=json.loads((PRIVATE/'secrets.json').read_text())
        def ready():
            request=urllib.request.Request('https://127.0.0.1:18443/devices',headers={'Authorization':'Bearer '+secrets['caller']})
            with urllib.request.urlopen(request,context=ctx,timeout=1) as r:return r.status==200
        log=(folder/'backend-process.log').open('w');streams.append(log)
        backend=subprocess.Popen(['node',str(ACTIVE/'backend.mjs'),tag],stdout=log,stderr=log)
        for _ in range(100):
            if stopping:raise InterruptedError('stopped during startup')
            if backend.poll() is not None:raise RuntimeError('Backend startup failed; port may already be occupied')
            try:
                if 'listening on 127.0.0.1:18443' in (folder/'backend-process.log').read_text() and ready():break
            except OSError:pass
            time.sleep(.05)
        else:raise RuntimeError('Backend startup timeout')
        if backend.poll() is not None:raise RuntimeError('Backend failed after binding')
        emit('phase',label='Initializing actual power/key nets, including U4',backendReady=True)
        circuit=ActiveCircuit(50,method='trap')
        circuit.cmd('alter Vcell = 3.4')
        attached=False;lat=enabled=0;awake=True;spi_busy=False;last_pixels=0
        tx_until=rx_until=0.;last_snapshot=-1.
        circuit.inputs(False,5,22000,10000,0,0,False,False,.1)
        circuit.peripherals(0,0,3.3)
        (folder/'actual-power.cir').write_text(circuit.deck)
        held=circuit.initial();offset=held['time_s']
        serial=(folder/'serial.log').open('w');streams.append(serial)
        trace=(folder/'trace.jsonl').open('w');streams.append(trace)
        events=(folder/'controls.jsonl').open('w');streams.append(events)
        bridge=subprocess.Popen([str(STUDY/'bridge/target/release/pager-fifo-bridge'),
            str(ACTIVE.parents[1]/'roms/esp32s3_rev0_rom.elf'),str(configured),str(ACTIVE.parent/'build/firmware.elf'),str(folder)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=serial,text=True,bufsize=1)
        if not select.select([bridge.stdout],[],[],20)[0] or bridge.stdout.readline().strip()!='ready':
            raise RuntimeError('MCU startup failed')
        def signals(r):
            for pin,n in [(1,'BAT_ADC'),(2,'VBUS_ADC')]:
                if not -.001<=r[n]<=3.3:raise RuntimeError('ADC rail outside model envelope: '+n)
                cmd(f'adc {pin} {max(0,r[n])}')
            for pin,n in [(7,'CHARGING_N'),(8,'POWER_GOOD_N'),(37,'CC_OUT1'),(38,'CC_OUT2')]:
                if .25*r['+3V3']<r[n]<.75*r['+3V3']:raise RuntimeError('Ambiguous digital rail: '+n)
                cmd(f'gpio {pin} {int(r[n]>.75*r["+3V3"])}')
            for pin,n in circuit.keys.items():cmd(f'gpio {pin} {int(r[n]>.5*r["+3V3"])}')
            if r['EN']<=.75*r['+3V3'] or not 2.5<r['LCD_2V8']<3.0 or r['VSYS']<2.4:
                raise RuntimeError('Supply outside the qualified functional execution envelope')
            cmd(f'power {r["LCD_2V8"]}')
        signals(held)
        threading.Thread(target=incoming,daemon=True).start()
        emit('ready',session=tag,folder=str(folder),pids={'backend':backend.pid,'bridge':bridge.pid},backendReady=True)
        while not stopping and t<110 and time.monotonic()-started<1500:
            if backend.poll() is not None:raise RuntimeError('Backend stopped unexpectedly')
            while not commands.empty():
                item=commands.get_nowait();action=item.get('action');ident=item.get('id')
                events.write(json.dumps(dict(simulated_s=t,**item))+'\n');events.flush()
                if action=='stop':stopping=True;break
                if action=='usb' and type(item.get('attached')) is bool:
                    attached=item['attached'];emit('ack',id=ident,attached=attached,simulated_s=t)
                elif action=='key' and item.get('key') in KEYS and type(item.get('hold',False)) is bool:
                    if pending_key:emit('ack',id=ident,error='A key press is already active')
                    else:
                        pin=KEYS[item['key']];circuit.key(pin,True)
                        pending_key={'pin':pin,'release_at':t+(1.1 if item.get('hold') else .1),'id':ident,'released':False}
                        emit('control',key=item['key'],pressed=True,simulated_s=t)
                else:emit('ack',id=ident,error='Invalid control')
            if stopping:break
            if pending_key:
                if not pending_key['released'] and t>=pending_key['release_at']:
                    circuit.key(pending_key['pin'],False)
                    pending_key.update(released=True,acknowledge_at=t+.05)
                    emit('control',pin=pending_key['pin'],pressed=False,simulated_s=t)
                elif pending_key['released'] and t>=pending_key['acknowledge_at']:
                    emit('ack',id=pending_key['id'],simulated_s=t)
                    pending_key=None
            load=.355 if t<tx_until else .145 if t<rx_until else .1
            circuit.inputs(attached,5,22000,10000,held['+3V3'] if lat&(1<<12) else 0,
                held['+3V3'] if lat&(1<<13) else 0,bool(enabled&(1<<12)),bool(enabled&(1<<13)),load)
            circuit.peripherals(lat,enabled,held['+3V3'],awake,spi_busy)
            r=circuit.advance(offset+t+.005)
            result=cmd('run '+str(math.ceil((r['time_s']-offset)*1e6))).split()
            cyc,lat,enabled,br,bn,vr,vn,ins,c0,c1=map(int,result[1:]);t=cyc/240e6
            ac=cmd('activity').split()
            pixels,spi,sleeping,on,bad,tx,rx,resets=map(int,ac[1:9])
            if bad:raise RuntimeError('SPI pin mapping violation')
            if tx:tx_until=t+.02
            if rx:rx_until=t+.02
            spi_busy=pixels>last_pixels;last_pixels=pixels;awake=not sleeping
            row=dict(simulated_s=t,attached=attached,load_a=load,backlight=bool(lat&enabled&(1<<5)),
                motor=bool(lat&enabled&(1<<6)),sleeping=bool(sleeping),panel_on=bool(on),pixels=pixels,spi_bytes=spi,
                tx=tx,rx=rx,panel_resets=resets,battery_conversions=bn,vbus_conversions=vn,**r)
            trace.write(json.dumps(row)+'\n');signals(r);held=r
            if t-last_snapshot>=.1:
                last_snapshot=t;trace.flush()
                frame=folder/'latest.rgb565';cmd('frame '+str(frame));raw=frame.read_bytes()
                if len(raw)!=153600:raise RuntimeError('Invalid LCD frame length')
                rgb=bytearray(320*240*3)
                for i in range(76800):
                    px=raw[2*i]|raw[2*i+1]<<8
                    rgb[3*i]=((px>>11)&31)*255//31;rgb[3*i+1]=((px>>5)&63)*255//63;rgb[3*i+2]=(px&31)*255//31
                temp=folder/'latest.tmp.png';Image.frombytes('RGB',(320,240),bytes(rgb)).save(temp);temp.replace(folder/'latest.png')
                matched=[]
                with sqlite3.connect(f'file:{PRIVATE/(tag+".sqlite")}?mode=ro',uri=True) as database:
                    pages=database.execute('SELECT id,screens FROM pages ORDER BY seq DESC LIMIT 3').fetchall()
                for pageid,screens in pages:
                    for index,b64 in enumerate(json.loads(screens)):
                        bits=base64.b64decode(b64);count=320*(240 if index==0 else 209)
                        if all(raw[2*i:2*i+2]==(b'\0\0' if bits[i//8]&(128>>(i%8)) else b'\xff\xff') for i in range(count)):
                            matched.append({'pageId':pageid,'index':index,'pixels':count})
                emit('sample',**row,wall_s=time.monotonic()-started,frame_sha256=hashlib.sha256(raw).hexdigest(),frame_matches=matched)
        completed=True
        emit('ending',reason='Stopped by user' if stopping else 'Session limit reached')
    except Exception as error:
        (folder/'failure.json').write_text(json.dumps({'error':str(error),'simulated_s':t},indent=2)+'\n')
        emit('failure',error=str(error),simulated_s=t)
    finally:
        cleanup=[]
        for name,p in [('bridge',bridge),('backend',backend)]:
            if p is None:continue
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
            cleanup.append({'name':name,'pid':p.pid,'returncode':p.returncode})
        if circuit:(folder/'ngspice.log').write_text('\n'.join(circuit.lines))
        for stream in streams:stream.close()
        after={n:digest(ROOT/n)==h for n,h in json.loads((HERE/'inputs.json').read_text())['files'].items()}
        receipt={'ended':True,'normal_stop':completed,'simulated_s':t,'wall_s':time.monotonic()-started,'children':cleanup,
                 'inputs_unchanged':all(after.values()),'changed_inputs':[n for n,ok in after.items() if not ok]}
        (folder/'cleanup.json').write_text(json.dumps(receipt,indent=2)+'\n')
        emit('ended',**receipt)


if __name__=='__main__':run(sys.argv[1])
