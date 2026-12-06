"""Assert target-executed feedback, fault sensitivity and measured voltages."""
import json,pathlib,statistics,hashlib
from circuit import HERE,PROJECT
def rows(tag):return [json.loads(x) for x in (HERE/'runs'/tag/'trace.jsonl').read_text().splitlines()]
def window(a,second):return [r for r in a if second+.65<r['mcu_s']<second+.95]
def mean(a,key):return statistics.mean(r[key] for r in a)
checks={};summary={}
nominal=rows('none-5000us');fine=rows('none-2500us')
mut_a=rows('u4a-open-5000us');mut_b=rows('u4b-open-5000us')
for tag,a in [('nominal',nominal),('finer-step',fine)]:
    stable=[r for i in range(8) for r in window(a,i)]
    checks[tag+'-both-ADC-channels-converted']=a[-1]['battery_conversions']>=248 and a[-1]['vbus_conversions']>=248
    checks[tag+'-both-cores-executed']=a[-1]['core0']>1000000 and a[-1]['core1']>1000000
    checks[tag+'-calibrated-fresh-valid']=all(r['calibrated']==1 and r['valid']==1 and 0<=r['mcu_s']*1000-r['sampled_ms']<=300 for r in stable)
    checks[tag+'-GPIO13-physical-output']=all(r['gpio_enable']&(1<<13) for r in stable)
    checks[tag+'-TypeC-delay']=all(r['gpio13']==0 for r in a if .8<r['mcu_s']<1.09) and all(r['gpio13']==1 for r in a if 1.15<r['mcu_s']<7.99)
    checks[tag+'-actual-switched-ILIM-branch']=mean(window(a,0),'USB_ILIM_HIGH')>.9 and mean(window(a,1),'USB_ILIM_HIGH')<.001
    checks[tag+'-GPIO-to-charging-to-ADC']=mean(window(a,1),'battery_charge_a')>.23 and mean(window(a,0),'battery_charge_a')<.04 and mean(window(a,1),'battery_mv')-mean(window(a,0),'battery_mv')>40
    for label,second in [('hot',2),('cold',4)]:
        w=window(a,second)
        checks[tag+'-'+label+'-U4-cutoff']=mean(w,'CHG_CE_N')>4.5 and abs(mean(w,'battery_charge_a'))<.00001 and mean(w,'battery_mv')<3810
        # Both fault stimuli remain INSIDE U2's native TS window. Therefore
        # its native 0.3/2.1V protection cannot explain these cutoff results.
        checks[tag+'-'+label+'-outside-U4-only']=.3<mean(w,'BAT_TS')<2.1
    checks[tag+'-normal-recovery']=all(mean(window(a,i),'battery_charge_a')>.23 for i in [3,5,7])
    checks[tag+'-divider-battery-voltage']=max(abs(r['battery_mv']-1000*r['VBAT']) for r in stable)<8
    checks[tag+'-divider-VBUS-voltage']=max(abs(r['vbus_mv']-1000*r['VBUS_RAW']) for r in stable)<8
    summary[tag]={'battery_ADC_conversions':a[-1]['battery_conversions'],'VBUS_ADC_conversions':a[-1]['vbus_conversions'],
       'max_battery_error_mV':max(abs(r['battery_mv']-1000*r['VBAT']) for r in stable),
       'max_VBUS_error_mV':max(abs(r['vbus_mv']-1000*r['VBUS_RAW']) for r in stable),
       'modeled_default_charge_mA':mean(window(a,0),'battery_charge_a')*1000,
       'modeled_permitted_charge_mA':mean(window(a,1),'battery_charge_a')*1000}
checks['missing-U4A-detected']=mean(window(mut_a,2),'battery_charge_a')>.23 and mean(window(mut_a,2),'CHG_CE_N')<.01
checks['missing-U4B-detected']=mean(window(mut_b,4),'battery_charge_a')>.23 and mean(window(mut_b,4),'CHG_CE_N')<.01
checks['remaining-U4-channels-still-protect']=abs(mean(window(mut_a,4),'battery_charge_a'))<.00001 and abs(mean(window(mut_b,2),'battery_charge_a'))<.00001
checks['half-step-consistent']=all(abs(mean(window(nominal,i),'battery_mv')-mean(window(fine,i),'battery_mv'))<2 for i in range(8))
sweep=rows('none-5000us-supply-sweep');w=[r for i in range(4) for r in window(sweep,i)]
checks['supply-sweep-both-channels-track']=max(abs(r['battery_mv']-1000*r['VBAT']) for r in w)<8 and max(abs(r['vbus_mv']-1000*r['VBUS_RAW']) for r in w)<8
checks['supply-sweep-nonconstant']=max(r['battery_mv'] for r in w)-min(r['battery_mv'] for r in w)>650 and max(r['vbus_mv'] for r in w)-min(r['vbus_mv'] for r in w)>450
summary['supply_sweep']={'battery_readings_mV':sorted(set(r['battery_mv'] for r in w)), 'VBUS_readings_mV':sorted(set(r['vbus_mv'] for r in w))}
old=rows('before-spi-fix-1000us')
checks['regression-catches-original-SPI-pin-bug']=all(r['gpio13']==0 for r in window(old,1)) and mean(window(old,1),'battery_charge_a')<.04
for tag in ['none-5000us','none-2500us','u4a-open-5000us','u4b-open-5000us','none-5000us-supply-sweep']:
    r=json.loads((HERE/'runs'/tag/'result.json').read_text())
    checks[tag+'-same-production-image']=r['completed'] and r['firmware_sha256']==hashlib.sha256((HERE/'build/pager.bin').read_bytes()).hexdigest()
topology=json.loads((HERE/'runs/topology.json').read_text());checks['unchanged-PCBs-and-netlist']=topology['pass']
manifest=json.loads((HERE/'build/source-manifest.json').read_text())
checks['tested-sources-still-current']=all(hashlib.sha256((PROJECT/f).read_bytes()).hexdigest()==h for f,h in manifest.items())
result={'functional_power_integration_pass':all(checks.values()),'full_circuit_validated':False,'checks':checks,'measurements':summary,
 'limitations':['U4 uses two TI TLV7041 family channels, not a dual-die model.',
 'BQ24074, TPS63000, LM4040, TUSB320, AO3400A and TPS22950 are authored bounded functional models, not qualified manufacturer transistor models.',
 'TI TPS22950 PSpice model failed ngspice qualification; its pin-complete external resistor branch is retained in the functional model.',
 'U4 TI model failed convergence during VBUS removal; coupled detach/brownout remains unverified.',
 'LCD, backlight, motor, RF and backend are not electrically simulated here; a 3V3 load envelope is used.',
 'No hardware accuracy, battery runtime, safety timer, thermal protection, ESD, EMI or production release sign-off.'],
 'firmware_sha256':hashlib.sha256((HERE/'build/pager.bin').read_bytes()).hexdigest()}
(HERE/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'passed':sum(checks.values()),'total':len(checks),'functional_power_integration_pass':result['functional_power_integration_pass'],'failed':[k for k,v in checks.items() if not v]},indent=2))
assert result['functional_power_integration_pass']
