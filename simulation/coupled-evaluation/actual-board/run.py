"""Run the actual production image on both S3 cores against the board netlist.
No function stubs, binary patching, diagnostic firmware, or added signal wires.
"""
import argparse,subprocess,time,json,math,hashlib
from circuit import Circuit,HERE,PROJECT
ap=argparse.ArgumentParser();ap.add_argument('--mutation',choices=['none','u4a-open','u4b-open'],default='none');ap.add_argument('--quantum-us',type=int,default=5000);ap.add_argument('--duration',type=float,default=8.);ap.add_argument('--profile',choices=['control','supply-sweep'],default='control');args=ap.parse_args()
tag=f'{args.mutation}-{args.quantum_us}us'+('' if args.profile=='control' else '-'+args.profile)
out=HERE/'runs'/tag;out.mkdir(exist_ok=True)
image=HERE/'build/pager.bin';elf=PROJECT/'firmware/.pio/build/pager/firmware.elf'
serial=(out/'serial.log').open('w');p=None;c=None;rows=[];started=time.monotonic()
def command(s):
    p.stdin.write(s+'\n');p.stdin.flush();answer=p.stdout.readline().strip()
    if not answer:raise RuntimeError(f'Emulator exited on {s}; see serial.log')
    return answer
def phase(t):
    if t<1:return 'default',5,56000,10000,.02
    if t<2:return 'typec-1.5A',5,22000,10000,.02
    if t<3:return 'hot-ntc',5,22000,5000,.02
    if t<4:return 'normal-return',5,22000,10000,.02
    if t<5:return 'cold-ntc',5,22000,25000,.02
    if t<6:return 'normal-return-2',5,22000,10000,.02
    if t<7:return 'active-load',5,22000,10000,.08
    if t<8:return 'idle-load',5,22000,10000,.02
    if t<9:return 'usb-detached',0,56000,10000,.02
    return 'usb-reattached',5,56000,10000,.02
def signals(v):
    for pin,net in [(1,'BAT_ADC'),(2,'VBUS_ADC')]:
        value=v[net]
        if not -.001<=value<=3.3:raise RuntimeError(('ADC voltage out of range',pin,value))
        assert command(f'adc {pin} {max(0,value):.12g}')=='ok'
    for pin,net in [(7,'CHARGING_N'),(8,'POWER_GOOD_N'),(37,'CC_OUT1'),(38,'CC_OUT2')]:
        value=v[net];rail=v['+3V3']
        if .25*rail<value<.75*rail:raise RuntimeError(('indeterminate digital input',net,value))
        assert command(f'gpio {pin} {int(value>.75*rail)}')=='ok'
try:
    c=Circuit(args.mutation);(out/'actual-power.cir').write_text(c.deck)
    c.inputs(5,56000,10000,0,0,.02);held=c.initial();offset=held['time_s']
    p=subprocess.Popen([str(HERE/'bridge/target/release/pager-cosim-bridge'),str(HERE.parent/'roms/esp32s3_rev0_rom.elf'),str(image),str(elf)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=serial,text=True,bufsize=1)
    assert p.stdout.readline().strip()=='ready'
    for pin in (15,16,17,18):assert command(f'gpio {pin} 1')=='ok'
    signals(held);t=0.;lat=0;enable=0
    while t<args.duration:
        if time.monotonic()-started>300:raise TimeoutError('Local 300s test watchdog')
        label,usb,rp,ntc,load=phase(t)
        cell=3.8
        if args.profile=='supply-sweep':
            label='supply-sweep';rp=22000;ntc=10000;load=.02
            if 1<=t<2:cell=4.1;usb=5.25
            elif 2<=t<3:cell=3.4;usb=4.75
            else:usb=5
        c.cmd(f'alter Vcell = {cell}')
        en1=held['+3V3'] if lat & enable & (1<<12) else 0
        en2=held['+3V3'] if lat & enable & (1<<13) else 0
        c.inputs(usb,rp,ntc,en1,en2,load)
        solved=c.advance(offset+t+args.quantum_us/1e6)
        target=math.ceil((solved['time_s']-offset)*1e6)
        state=command(f'run {target}').split();assert state[0]=='state',state
        cycles,lat,enable,br,bn,vr,vn,ins,c0,c1=map(int,state[1:]);t=cycles/240e6
        telemetry=command('telemetry').split();assert telemetry[0]=='telemetry'
        seq,stamp,braw,vraw,bmv,vmv,cal,valid=[int(x,16) for x in telemetry[1:]]
        rows.append(dict(mcu_s=t,phase=label,cell_ocv=cell,ntc_ohm=ntc,load_a=load,gpio12=int(bool(lat&enable&(1<<12))),gpio13=int(bool(lat&enable&(1<<13))),gpio5=int(bool(lat&enable&(1<<5))),
            gpio_latch=lat,gpio_enable=enable,battery_conversions=bn,vbus_conversions=vn,battery_last_raw=br,vbus_last_raw=vr,sequence=seq,sampled_ms=stamp,battery_mv=bmv,vbus_mv=vmv,battery_raw=braw,vbus_raw=vraw,calibrated=cal,valid=valid,instructions=ins,core0=c0,core1=c1,held_bat_adc=held['BAT_ADC'],held_vbus_adc=held['VBUS_ADC'],**solved))
        signals(solved);held=solved
        if len(rows)==1 or int(t)>int(rows[-2]['mcu_s']):
            print(json.dumps({'time_s':t,'phase':label,'battery_mv':bmv,'vbus_mv':vmv,'ce':solved['CHG_CE_N'],'charge_a':solved['battery_charge_a']}),flush=True)
    p.stdin.write('quit\n');p.stdin.flush();p.wait(timeout=5)
    result={'completed':True,'mutation':args.mutation,'profile':args.profile,'quantum_us':args.quantum_us,'wall_s':time.monotonic()-started,'simulated_s':t,'circuit_settle_s':offset,'firmware_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'last':rows[-1],
            'scope':'Production firmware; actual power/ADC topology; TI U4 family model plus bounded functional power ICs; not full-device electrical validation.'}
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='last'},indent=2))
except Exception as e:
    (out/'failure.json').write_text(json.dumps({'error':str(e),'rows_completed':len(rows)},indent=2));raise
finally:
    if p and p.poll() is None:p.terminate();p.wait(timeout=5)
    serial.close();(out/'trace.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
    if c:(out/'ngspice.log').write_text('\n'.join(c.lines))
