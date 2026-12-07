"""Actual unchanged firmware/circuit: ten saved profiles and a wrong-PSK control.

Private test NVS/AP only. The observer reads firmware RAM without replacing
functions. Existing limited IC models stay explicit; no real RF/runtime claim.
"""
from pathlib import Path
import argparse, base64, hashlib, json, math, os, select, shutil, signal
import sqlite3, ssl, subprocess, sys, time, urllib.request

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = ACTIVE.parents[3]
PRIVATE = ACTIVE/'private'
sys.path.insert(0, str(ACTIVE))
from active_circuit import ActiveCircuit


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def main(case):
    tag = 'wifi-profiles-'+case
    out = ACTIVE/'runs'/tag
    private = PRIVATE/tag
    out.mkdir();private.mkdir(mode=0o700)
    secret = json.loads((PRIVATE/'secrets.json').read_text())
    ctx = ssl.create_default_context(cafile=str(PRIVATE/'ca.pem'))
    config = json.loads((PRIVATE/'config.json').read_text().rstrip('\0'))
    target = 'pager-local-validation'
    missing = [{'ssid':f'pager-unavailable-{i:02d}', 'password':secret['psk']} for i in range(1,10)]
    config['networks'] = missing + [{'ssid':target,'password':secret['psk']}]
    if case == 'wrong-psk':
        wrong = hashlib.sha256(b'intentional-negative-control').hexdigest()[:32]
        assert wrong != secret['psk']
        config['networks'] = [{'ssid':target,'password':wrong}] + missing
    assert len(config['networks'])==10 and len({r['ssid'] for r in config['networks']})==10
    (private/'config.json').write_text(json.dumps(config)+'\0')
    (private/'nvs.csv').write_text('key,type,encoding,value\npager,namespace,,\ncfg_e,file,binary,'+str(private/'config.json')+'\n')
    with (out/'provisioning.log').open('w') as log:
        subprocess.run([sys.executable,str(ROOT/'simulation/esp32/tools/nvs_partition_gen.py'),
                        'generate',str(private/'nvs.csv'),str(private/'nvs.bin'),'0x10000'],
                       stdout=log,stderr=log,check=True)
    original = ACTIVE.parent/'build/pager.bin'
    assert digest(original)=='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
    raw=original.read_bytes();image=bytearray(raw)
    image[0x7e0000:0x7f0000]=(private/'nvs.bin').read_bytes()
    assert image[:0x7e0000]==raw[:0x7e0000] and image[0x7f0000:]==raw[0x7f0000:]
    (private/'pager.bin').write_bytes(image)
    (private/'ap.txt').write_text(f'ssid={target},chan=6,psk='+secret['psk']+',epoch='+str(int(time.time())))
    for path in private.iterdir():path.chmod(0o600)
    pins = json.loads((ROOT/'simulation/coupled-evaluation/interactive/inputs.json').read_text())['files']
    assert all(digest(ROOT/p)==h for p,h in pins.items())
    own = [Path(__file__), HERE/'bridge/src/main.rs', HERE/'bridge/src/environment.rs',
           HERE/'bridge/target/release/pager-fifo-bridge',private/'pager.bin',private/'nvs.bin',private/'ap.txt']
    inputs = {**pins,**{str(p.relative_to(ROOT)):digest(p) for p in own}}
    contract = dict(case=case, profile_count=10, input_hashes=inputs,
                    changed_flash_range='0x7e0000..0x7effff only',
                    end_simulated_s=13 if case=='wrong-psk' else 95,
                    wall_timeout_s=1800, coupling_us=5000, spice_step_us=50,
                    expected='Wrong PSK never Ready/Installed/API; visits indices 0 then 1' if case=='wrong-psk'
                    else 'Indices 0..9 in order; Ready only on 9; installed WPA2; real TLS message/SPI bitmap/reply',
                    full_electrical_or_RF_qualification=False, physical_battery_runtime_proven=False)
    (out/'contract.json').write_text(json.dumps(contract,indent=2)+'\n')
    backend=bridge=circuit=None
    streams=[];t=0.;rows=[];events=[];observations=[];checks=[]
    started=time.monotonic();completed=False;page=None;stage='joining'
    db=PRIVATE/(tag+'.sqlite')
    assert not db.exists()

    def request(path,body=None):
        req=urllib.request.Request('https://127.0.0.1:18443'+path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization':'Bearer '+secret['caller'],'Content-Type':'application/json'})
        with urllib.request.urlopen(req,context=ctx,timeout=10) as response:return json.load(response)

    def event(kind,**data):
        row=dict(kind=kind,t=t,**data);events.append(row);print(json.dumps(row),flush=True)

    def cmd(command):
        bridge.stdin.write(command+'\n');bridge.stdin.flush()
        if not select.select([bridge.stdout],[],[],20)[0]:raise TimeoutError('MCU response: '+command.split()[0])
        value=bridge.stdout.readline().strip()
        if not value:raise RuntimeError('MCU exited: '+command.split()[0])
        return value

    def signals(r):
        for pin,node in [(1,'BAT_ADC'),(2,'VBUS_ADC')]:
            assert -.001<=r[node]<=3.3;cmd(f'adc {pin} {max(0,r[node])}')
        for pin,node in [(7,'CHARGING_N'),(8,'POWER_GOOD_N'),(37,'CC_OUT1'),(38,'CC_OUT2')]:
            assert not .25*r['+3V3']<r[node]<.75*r['+3V3'];cmd(f'gpio {pin} {int(r[node]>.75*r["+3V3"])}')
        for pin,node in circuit.keys.items():cmd(f'gpio {pin} {int(r[node]>.5*r["+3V3"])}')
        assert r['EN']>.75*r['+3V3'] and 2.5<r['LCD_2V8']<3 and r['VSYS']>=2.4
        cmd(f'power {r["LCD_2V8"]}')

    def check(name,ok,**data):
        checks.append(dict(check=name,passed=bool(ok),**data))
        assert ok,name

    def frame_matches(index):
        with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as database:
            screens=database.execute('SELECT screens FROM pages WHERE id=?',(page['id'],)).fetchone()[0]
        bits=base64.b64decode(json.loads(screens)[index])
        path=out/f'frame-{index}.rgb565';cmd('frame '+str(path));actual=path.read_bytes()
        n=320*(240 if index==0 else 209)
        expected=b''.join(b'\0\0' if bits[i//8]&(128>>(i%8)) else b'\xff\xff' for i in range(n))
        return actual[:2*n]==expected

    def interrupted(signum,frame):raise InterruptedError('Explicit interrupt; incomplete run retained')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    try:
        log=(out/'backend-process.log').open('w');streams.append(log)
        backend=subprocess.Popen(['node',str(ACTIVE/'backend.mjs'),tag],stdout=log,stderr=log)
        for _ in range(100):
            if backend.poll() is not None:raise RuntimeError('Own backend failed to bind')
            if 'listening on 127.0.0.1:18443' in (out/'backend-process.log').read_text():
                request('/devices');break
            time.sleep(.05)
        else:raise TimeoutError('Backend startup')
        circuit=ActiveCircuit(50,method='trap');circuit.cmd('alter Vcell = 3.4')
        circuit.inputs(False,5,22000,10000,0,0,False,False,.1);circuit.peripherals(0,0,3.3)
        (out/'actual-power.cir').write_text(circuit.deck)
        held=circuit.initial();offset=held['time_s']
        serial=(out/'serial.log').open('w');trace=(out/'trace.jsonl').open('w');streams += [serial,trace]
        bridge=subprocess.Popen([str(HERE/'bridge/target/release/pager-fifo-bridge'),
            str(ACTIVE.parents[1]/'roms/esp32s3_rev0_rom.elf'),str(private/'pager.bin'),
            str(ACTIVE.parent/'build/firmware.elf'),str(private)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=serial,text=True,bufsize=1)
        assert select.select([bridge.stdout],[],[],20)[0] and bridge.stdout.readline().strip()=='ready'
        signals(held)
        lat=enabled=0;tx_until=rx_until=0.;awake=True;spi_busy=False;last_pixels=0
        last_observe=-1.;last_progress=-1.;release_at=None;action_at=0.;done_at=None
        while t<contract['end_simulated_s']:
            if time.monotonic()-started>contract['wall_timeout_s']:raise TimeoutError('1800s wall deadline')
            if backend.poll() is not None:raise RuntimeError('Own backend stopped')
            if release_at is not None and t>=release_at:circuit.key(16,False);release_at=None
            if stage in ['choose','confirm','send'] and t>=action_at and release_at is None:
                circuit.key(16,True);release_at=t+.1;event('physical-key-OK',stage=stage)
                stage={'choose':'choice-frame','confirm':'send','send':'reply'}[stage];action_at=t+.55
            load=.355 if t<tx_until else .145 if t<rx_until else .1
            circuit.inputs(False,5,22000,10000,held['+3V3'] if lat&(1<<12) else 0,
                held['+3V3'] if lat&(1<<13) else 0,bool(enabled&(1<<12)),bool(enabled&(1<<13)),load)
            circuit.peripherals(lat,enabled,held['+3V3'],awake,spi_busy)
            r=circuit.advance(offset+t+.005)
            fields=cmd('run '+str(math.ceil((r['time_s']-offset)*1e6))).split()
            cyc,lat,enabled,br,bn,vr,vn,ins,c0,c1=map(int,fields[1:]);t=cyc/240e6
            ac=cmd('activity').split();pixels,spi,sleeping,on,bad,tx,rx,resets=map(int,ac[1:9]);assert bad==0
            if tx:tx_until=t+.02
            if rx:rx_until=t+.02
            spi_busy=pixels>last_pixels;last_pixels=pixels;awake=not sleeping
            row=dict(mcu_s=t,load_a=load,backlight=bool(lat&enabled&(1<<5)),motor=bool(lat&enabled&(1<<6)),
                     pixels=pixels,tx=tx,rx=rx,battery_conversions=bn,vbus_conversions=vn,**r)
            rows.append(row);trace.write(json.dumps(row)+'\n');signals(r);held=r
            if t-last_observe>=.2:
                last_observe=t;trace.flush()
                value=cmd('link').split();state=int(value[1],16);profile=int(value[2],16)
                if profile>=2**31:profile-=2**32
                obs=dict(t=t,state=state,profile=profile,wpa=value[3]);observations.append(obs)
                if len(observations)==1 or any(obs[k]!=observations[-2][k] for k in ['state','profile','wpa']):event('link',**{k:v for k,v in obs.items() if k!='t'})
                logs=[json.loads(x) for x in (out/'backend.jsonl').read_text().splitlines()]
                device=[r for r in logs if r['path'].startswith('/device/')]
                if case=='slot-ten' and stage=='joining' and state==4 and any(r['status']==200 for r in device):
                    check('Ready uses tenth profile',profile==9)
                    page=request('/pages',{'deviceId':'pager-active','title':'Tenth Wi-Fi profile',
                        'body':'Nine unavailable networks, then encrypted paging.\nבדיקת עשר רשתות','choices':['Received','Help']})
                    page['created_s']=t;stage='message';event('page-created',id=page['id'])
                if stage in ['message','choice-frame']:
                    index=0 if stage=='message' else 1
                    if any(r['path']==f'/device/pages/{page["id"]}/screens/{index}' and r['status']==200 for r in device) and frame_matches(index):
                        check('Actual SPI pixels equal backend frame',True,index=index,pixels=320*(240 if index==0 else 209))
                        event('frame-matched',index=index)
                        if index==0:check('Connected message within five simulated seconds',0<t-page['created_s']<=5,seconds=t-page['created_s'])
                        stage='choose' if index==0 else 'confirm';action_at=t+.4
                if stage=='reply' and t>=action_at:
                    answer=request('/pages/'+page['id'])
                    if answer['status']=='answered':
                        check('Actual firmware reply stored',answer['index']==0 and answer['reply']=='Received')
                        event('reply-stored',id=page['id']);stage='done';done_at=t
                if case=='wrong-psk':
                    check('Wrong key has no ready state or installed key',state!=4 and obs['wpa']!='Installed')
                    check('Wrong key cannot reach device API',not device)
            if t-last_progress>=1:
                last_progress=t;print(json.dumps(dict(t=t,stage=stage,wall_s=time.monotonic()-started)),flush=True)
            if done_at is not None and t>=done_at+1:break
        # The ROM precedes C/C++ initialization; these RAM addresses have no
        # firmware meaning until the network worker first reports Joining.
        first_join=next(i for i,o in enumerate(observations) if o['state']==2)
        running=observations[first_join:]
        order=[]
        for o in running:
            if not order or o['profile']!=order[-1]:order.append(o['profile'])
        check('Firmware worker uses only admitted saved-profile indices',all(0<=o['profile']<10 for o in running))
        if case=='wrong-psk':
            check('Wrong-password attempt exercised actual handshake',any(o['wpa']=='AwaitingMessage4' for o in observations))
            check('Firmware advances after rejected first profile',order[:2]==[0,1],order=order)
        else:
            check('All ten profiles visited in saved order',order==list(range(10)),order=order)
            check('Real message and reply completed',stage=='done')
            check('Virtual WPA2 four-way handshake installed',any(o['wpa']=='Installed' for o in observations))
            with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as database:
                answer=database.execute('SELECT answer FROM pages WHERE id=?',(page['id'],)).fetchone()
            check('Independent SQLite reply check',answer==(0,))
        check('Actual ADC channels sampled',rows[-1]['battery_conversions']>100 and rows[-1]['vbus_conversions']>100)
        check('U4 supply remains native VBUS',all(abs(r['u4a_supply_v']-r['VBUS'])<1e-6 and abs(r['u4b_supply_v']-r['VBUS'])<1e-6 for r in rows))
        (out/'network.txt').write_text(cmd('network')+'\n')
        completed=True
    except Exception as error:
        (out/'failure.json').write_text(json.dumps(dict(error=str(error),t=t),indent=2)+'\n');raise
    finally:
        cleanup=[]
        for name,proc in [('bridge',bridge),('backend',backend)]:
            if proc is None:continue
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            cleanup.append(dict(name=name,pid=proc.pid,returncode=proc.returncode))
        for stream in streams:stream.close()
        if circuit:(out/'ngspice.log').write_text('\n'.join(circuit.lines))
        for name,data in [('observations',observations),('events',events),('checks',checks)]:
            (out/(name+'.json')).write_text(json.dumps(data,indent=2)+'\n')
        unchanged=all(digest(ROOT/p)==h for p,h in inputs.items())
        result=dict(completed=completed,case=case,simulated_s=t,wall_s=time.monotonic()-started,
                    inputs_unchanged=unchanged,cleanup=cleanup,checks=len(checks),
                    full_electrical_RF_runtime_or_restart_validation=False)
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result),flush=True)
        assert unchanged,'Input changed during execution'


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('case',choices=['wrong-psk','slot-ten'])
    main(parser.parse_args().case)
