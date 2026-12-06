"""Acceptance checks on executed production-image/circuit traces, not fixtures."""
import hashlib,json,pathlib,statistics,sys
HERE=pathlib.Path(__file__).resolve().parent;BASE=HERE.parent
sys.path.insert(0,str(BASE))
from circuit import PROJECT,pins
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
checks={};measurements={};traces={}
image_hash=sha(BASE/'build/pager.bin');model_hash=sha(HERE/'TLV7041-ngspice.lib')
tags=['cycles-5000us-50us','cycles-2500us-25us','battery-only-5000us-50us','battery-attach-5000us-50us']
def mean(a,k):return statistics.mean(r[k] for r in a)
def phase(a,name):
 w=[r for r in a if r['phase']==name]
 assert len(w)>20,name
 return w[len(w)//2:]
for tag in tags:
 p=HERE/'runs'/tag;result=json.loads((p/'result.json').read_text())
 a=[json.loads(x) for x in (p/'trace.jsonl').read_text().splitlines()];traces[tag]=a
 checks[tag+': completed final model']=result['completed'] and not (p/'failure.json').exists() and result['u4_model_sha256']==model_hash
 checks[tag+': identical production image']=result['firmware_sha256']==image_hash=='47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
 checks[tag+': both real cores execute']=a[-1]['core0']>1000000 and a[-1]['core1']>1000000
 checks[tag+': ADC task remains live']=a[-1]['battery_conversions']>=int((a[-1]['mcu_s']-.75)*32) and a[-1]['vbus_conversions']==a[-1]['battery_conversions']
 valid=[r for r in a if r['mcu_s']>1]
 checks[tag+': fresh calibrated telemetry']=all(r['valid']==1 and r['calibrated']==1 and 0<=r['mcu_s']*1000-r['sampled_ms']<300 for r in valid)
 checks[tag+': monotonically running firmware']=all(a[i]['sequence']>=a[i-1]['sequence'] and a[i]['instructions']>a[i-1]['instructions'] for i in range(1,len(a)))
 checks[tag+': U4 actually loses supply']=all(abs(r['u4a_supply_v']-r['VBUS'])<1e-9 and abs(r['u4b_supply_v']-r['VBUS'])<1e-9 for r in a) and any(abs(r['u4a_supply_v'])<.001 for r in valid if not r['attached'])
 d=(p/'actual-power.cir').read_text()
 checks[tag+': both U4 channels retain actual PCB pins']=f'XU4A {pins("U4",[3,2,1,8,4])} TLV7041' in d and f'XU4B {pins("U4",[5,6,7,8,4])} TLV7041' in d and str(HERE/'TLV7041-ngspice.lib') in d
 checks[tag+': physically disconnected cable']=all(x in d for x in ['Susb usb_cable n_VBUS_RAW attached 0 CABLE','Scc host_rp n_USB_CC1 attached 0 CABLE','R81 n_USB_ILIM n_USB_ILIM_HIGH 1.21k']) and '.nodeset' not in d
 # The MCU receives the previous solved ADC-pad voltages. Compare new target
 # telemetry to those voltages, including the actual divider RC discharge.
 errs={}
 for reading,adc in [('battery_mv','BAT_ADC'),('vbus_mv','VBUS_ADC')]:
  e=[abs(r[reading]-a[i-1][adc]*133/33*1000) for i,r in enumerate(a) if i and r['sequence']>a[i-1]['sequence'] and r['valid']]
  errs[reading]=max(e)
  checks[tag+': '+reading+' follows solved ADC voltage']=max(e)<8
 serial=(p/'serial.log').read_text()
 checks[tag+': one boot without panic']=serial.count('ESP-ROM:')==1 and 'Guru Meditation' not in serial and 'Brownout detector' not in serial
 checks[tag+': no solver failure']='Timestep too small' not in (p/'ngspice.log').read_text()
 measurements[tag]={'seconds':a[-1]['mcu_s'],'wall_seconds':result['wall_s'],'ADC_conversions_each':a[-1]['battery_conversions'],'max_ADC_feedback_error_mV':errs,'sampled_3V3_min':min(r['+3V3'] for r in a),'sampled_3V3_max':max(r['+3V3'] for r in a)}
 if tag in ['cycles-5000us-50us','battery-attach-5000us-50us']:
  count=sum(r['rail_points'] for r in a);lo=min(r['rail_min_v'] for r in a);hi=max(r['rail_max_v'] for r in a)
  checks[tag+': every accepted analog rail point within MCU envelope']=count>len(a)*50 and 3<=lo<=hi<=3.6
  measurements[tag].update(analog_rail_points=count,analog_3V3_min=lo,analog_3V3_max=hi)

for tag in tags[:2]:
 a=traces[tag]
 for name in ['unplug-1','unplug-2']:
  w=phase(a,name)
  checks[tag+': '+name+' powers from battery']=all(r['battery_charge_a']<-.015 and r['POWER_GOOD_N']>3 and r['gpio12']==0 and r['gpio13']==0 and abs(r['VBUS'])<.001 for r in w)
  full=[r for r in a if r['phase']==name]
  checks[tag+': '+name+' fitted capacitors discharge']=full[0]['VBUS_RAW']>.5 and 0<full[-1]['VBUS_RAW']<.02 and full[-1]['vbus_mv']<30
  first_pg=next(r for r in full if r['POWER_GOOD_N']>3)
  first_safe=next(r for r in full if r['POWER_GOOD_N']>3 and r['gpio13']==0)
  checks[tag+': '+name+' firmware promptly drops charge permission']=first_safe['mcu_s']-first_pg['mcu_s']<.015
 for name in ['USB-default','replug-default']:
  w=phase(a,name)
  checks[tag+': '+name+' conservative current']=all(r['gpio13']==0 and .02<r['battery_charge_a']<.04 and r['USB_ILIM_HIGH']>.9 for r in w)
 for name in ['USB-permitted','replug-permitted','replug-2','hot-recovery','cold-recovery']:
  w=phase(a,name)
  checks[tag+': '+name+' restores actual Q3/R81 path']=all(r['gpio13']==1 and r['USB_ILIM_HIGH']<.001 and .23<r['battery_charge_a']<.25 for r in w)
 for name in ['hot-cutoff','cold-cutoff']:
  w=phase(a,name)
  checks[tag+': '+name+' U4 controls Q1/CE']=all(r['CHG_CE_N']>4.5 and abs(r['battery_charge_a'])<1e-5 and .3<r['BAT_TS']<2.1 for r in w)
  measurements[tag][name]={'CE_V':mean(w,'CHG_CE_N'),'battery_current_A':mean(w,'battery_charge_a'),'TS_V':mean(w,'BAT_TS')}
 w=[r for r in a if r['phase']=='replug-2']
 first=next(r for r in w if r['POWER_GOOD_N']<.1)
 enabled=next(r for r in w if r['gpio13']==1)
 checks[tag+': reconnect waits for stable CC permission']=.095<=enabled['mcu_s']-first['mcu_s']<.13
 measurements[tag]['reconnect_permission_delay_ms']=1000*(enabled['mcu_s']-first['mcu_s'])

a=traces[tags[0]];b=traces[tags[1]]
checks['halved coupling and analog step agree']=all(abs(mean(phase(a,n),k)-mean(phase(b,n),k))<tol for n in dict.fromkeys(r['phase'] for r in a) for k,tol in [('battery_mv',2),('vbus_mv',2),('battery_charge_a',.0001),('+3V3',.001)])
a=traces['battery-only-5000us-50us'];w=[r for r in a if r['mcu_s']>1]
checks['battery-only 3.4V cell at 80mA rail load']=a[-1]['mcu_s']>=32.5 and all(not r['attached'] and r['load']==.08 and r['cell']==3.4 and r['battery_charge_a']<-.08 and r['vbus_mv']==0 and r['gpio13']==0 for r in w)
checks['battery-only idle backlight off']=all(r['backlight']==0 for r in a if 30.8<r['mcu_s']<31.5)
checks['battery-only key wakes backlight']=all(r['backlight']==1 for r in a if 32<r['mcu_s']<32.5)
checks['battery-only ADC continues while display idle']=max(r['sequence'] for r in a if 30.8<r['mcu_s']<31.5)-min(r['sequence'] for r in a if 30.8<r['mcu_s']<31.5)>=2
measurements['battery-only-5000us-50us']['backlight_transitions']=[{'seconds':r['mcu_s'],'on':bool(r['backlight'])} for i,r in enumerate(a) if i and r['backlight']!=a[i-1]['backlight']]
a=traces['battery-attach-5000us-50us']
checks['battery-start then USB then battery then USB']=all(mean(phase(a,n),'battery_charge_a')<-.07 for n in ['battery-start','battery-return']) and all(mean(phase(a,n),'battery_charge_a')>.23 for n in ['first-USB-permitted','USB-return'])
# A real finding, not an assumed pass: at this 80mA load, the fitted default
# ~50mA U10 current limit requires battery supplementation even with USB.
measurements['battery-attach-5000us-50us']['default_USB_battery_current_A']=mean(phase(a,'first-USB-default'),'battery_charge_a')

for v in ['1.6001','3.3','5','6.5']:
 old=json.loads((HERE/f'qualification/original-hysteresis-{v}V-100us.json').read_text())
 new=json.loads((HERE/f'qualification/port-hysteresis-{v}V-100us.json').read_text())
 checks['U4 powered hysteresis '+v+'V']=old['pass'] and new['pass'] and new['model_sha256']==model_hash
 delta=max(abs(x['t']-y['t']) for x,y in zip(old['transitions'],new['transitions']))
 checks['U4 port timing within 20ns at '+v+'V']=delta<20e-9
 measurements['U4 timing difference '+v+'V ns']=delta*1e9
for ramp in [10,100,500]:
 r=json.loads((HERE/f'qualification/port-power-5V-{ramp}us.json').read_text())
 checks[f'U4 three power cycles with {ramp}us ramps']=r['completed'] and r['pass'] and r['model_sha256']==model_hash and r['off_supply_current_max_a']<1e-12
negative=json.loads((HERE/'runs/cycles-5000us-50us-original/failure.json').read_text())
checks['unmodified TI model failure retained']='Timestep too small' in negative['error'] and 'xu4a' in negative['error']
source_manifest=json.loads((BASE/'build/source-manifest.json').read_text())
checks['production sources untouched']=all(sha(PROJECT/f)==h for f,h in source_manifest.items())
old_manifest=json.loads((BASE/'evidence-manifest.json').read_text())
checks['original U4 other IC models and MCU bridge untouched']=all(sha(BASE/f)==old_manifest[f] for f in ['models/TLV7041.lib','models/functional.lib','bridge/src/main.rs','bridge/Cargo.toml','bridge/Cargo.lock','build/firmware.elf'])
top=json.loads((BASE/'runs/topology.json').read_text())
checks['both PCBs unchanged and actual nets match']=top['pass'] and all(not x['mismatches'] and not x['value_mismatches'] and x['checked_pads']==467 for x in top['boards'].values())
result={'power_integration_pass':all(checks.values()),'full_board_electrical_validation':False,'checks':checks,'measurements':measurements,'firmware_sha256':image_hash,'ported_U4_sha256':model_hash,'scope':'Production ESP32-S3 image coupled to actual power/ADC PCB topology; U4 is an audited TI-family ngspice port. Other power ICs retain prior bounded functional models. No diagnostic firmware or fixture. No PCB or firmware edits in this task.','limits':['Not a vendor-qualified U4 model; changes and equivalence tests are retained.','MCU released after 250ms analog settling; brownout/reset behavior is not emulated. Full analog rail samples are checked in the monitored transition runs.','MCU/network/display/motor represented electrically by fixed 20/80mA 3V3 load envelopes; display check is GPIO activity, not LCD electrical power.','No battery capacity/runtime, RF, Wi-Fi/backend, switching ripple, protection-pack, thermal, fault-survival, ESD or production-release validation.']}
(HERE/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'pass':result['power_integration_pass'],'passed':sum(checks.values()),'total':len(checks),'failed':[k for k,v in checks.items() if not v]},indent=2))
assert result['power_integration_pass']
