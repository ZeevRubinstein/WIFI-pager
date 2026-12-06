#!/usr/bin/env python3
"""Independently check the exported KiCad power netlist and component limits.

The pin map below is transcribed from manufacturer physical-pin tables, not
power_schematic.py or power-intent.json. This is not a circuit simulation.
"""
import argparse
import copy
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from component_values import resistor_bounds

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'

# TI BQ24074 SLUS810N pp. 8-9; TPS63000 SLVS520C p. 3.
# KiCad represents the exposed pads as 17 and 11, respectively.
PINS = {
    'U2': {
        '1': ('TS','BAT_TS'), '2': ('BAT','VBAT'), '3': ('BAT','VBAT'),
        '4': ('~{CE}','CHG_CE_N'), '5': ('EN2','CHG_EN2'), '6': ('EN1','CHG_EN1'),
        '7': ('~{PGOOD}','POWER_GOOD_N'), '8': ('VSS','GND'),
        '9': ('~{CHG}','CHARGING_N'), '10': ('OUT','VSYS'), '11': ('OUT','VSYS'),
        '12': ('ILIM','CHG_ILIM'), '13': ('IN','VBUS'), '14': ('TMR','CHG_TIMER'),
        '15': ('ITERM',None), '16': ('ISET','CHG_ISET'), '17': ('VSS','GND'),
    },
    'U3': {
        '1': ('VOUT','+3V3'), '2': ('L2','SW2'), '3': ('PGND','GND'),
        '4': ('L1','SW1'), '5': ('VIN','VSYS'), '6': ('EN','VSYS'),
        '7': ('PS/SYNC','GND'), '8': ('VINA','VSYS_ANA'), '9': ('GND','GND'),
        '10': ('FB','REG_FB'), '11': ('PGND','GND'),
    },
    # TLV7042 SLVSE13J p.4; LM4040 SLOS456Q p.4; AO3400A G/S/D.
    'U4': {'1':('OUTA','TEMP_OK'),'2':('INA-','TEMP_HOT_REF'),'3':('INA+','BAT_TS'),
           '4':('VEE','GND'),'5':('INB+','TEMP_COLD_REF'),'6':('INB-','BAT_TS'),
           '7':('OUTB','TEMP_OK'),'8':('VCC','VBUS')},
    'U5': {'1':('K','TEMP_VREF2V5'),'2':('A','GND'),'3':('NC',None)},
    'Q1': {'1':('G','TEMP_OK'),'2':('S','GND'),'3':('D','CHG_CE_N')},
}

def connectivity(root):
    nodes={}
    for net in root.findall('./nets/net'):
        for node in net.findall('node'):
            key=(node.get('ref'),node.get('pin'))
            assert key not in nodes, ('duplicate pin in exported netlist',key)
            nodes[key]=(net.get('name').removeprefix('/'),node.attrib)
    return nodes

def structural_checks(root):
    nodes=connectivity(root)
    for ref,pins in PINS.items():
        assert {pin for r,pin in nodes if r==ref}==set(pins), (ref,'physical pad set')
        for pin,(function,net) in pins.items():
            actual,attrs=nodes[ref,pin]
            assert attrs['pinfunction']==function, (ref,pin,'physical pin function')
            if net is None:
                assert attrs['pintype']=='no_connect' or attrs['pintype'].endswith('+no_connect'), (ref,pin,'must be NC')
                assert sum(n==actual for n,_ in nodes.values())==1, (ref,pin,'NC has load')
            else:
                assert actual==net, (ref,pin,actual,'expected',net)
    # Peripheral paths are checked separately from IC labels. A correct pin label
    # alone does not establish that the programming resistor reaches ground.
    paths={
        'R20':('CHG_ISET','GND'), 'R21':('CHG_ILIM','GND'), 'R22':('CHG_TIMER','GND'),
        'R23':('+3V3','POWER_GOOD_N'), 'R24':('+3V3','CHARGING_N'),
        'R25':('CHG_EN1','GND'), 'R26':('CHG_EN2','GND'),
        'R30':('VSYS','VSYS_ANA'), 'R31':('+3V3','REG_FB'), 'R32':('REG_FB','GND'),
        'C20':('VBUS','GND'), 'C21':('VBAT','GND'), 'C22':('VSYS','GND'),
        'C30':('VSYS','GND'), 'C31':('VSYS_ANA','GND'),
        'C32':('+3V3','GND'), 'C33':('+3V3','GND'), 'C34':('+3V3','REG_FB'),
        'L1':('SW1','SW2'), 'J1':('VBAT','GND'), 'J2':('BAT_TS','GND'),
        'R40':('VBUS','TEMP_VREF2V5'), 'R41':('TEMP_VREF2V5','TEMP_HOT_REF'),
        'R42':('TEMP_HOT_REF','GND'), 'R43':('TEMP_VREF2V5','TEMP_COLD_REF'),
        'R44':('TEMP_COLD_REF','GND'), 'R47':('VBUS','TEMP_OK'),
        'R48':('VBUS','CHG_CE_N'), 'R49':('TEMP_OK','GND'),
        'C40':('VBUS','GND'), 'C41':('TEMP_VREF2V5','GND'), 'C42':('TEMP_OK','GND'),
    }
    for ref,(a,b) in paths.items():
        assert nodes[ref,'1'][0]==a and nodes[ref,'2'][0]==b, (ref,'path mismatch')
    for ref,mpn in [('J1','S2B-PH-SM4-TB(LF)(SN)'),('J2','SM02B-SRSS-TB(LF)(SN)')]:
        assert {pin for r,pin in nodes if r==ref}=={'1','2','MP'},(ref,'connector pad membership')
        assert nodes[ref,'MP'][0]=='GND',(ref,'unconnected metal hold-down')
        assert root.findtext('./components/comp[@ref="'+ref+'"]/fields/field[@name="MPN"]')==mpn
    assert root.findtext('./components/comp[@ref="L1"]/fields/field[@name="MPN"]')=='XFL4020-222MEC'
    assert {ref for (ref,pin),(net,_) in nodes.items() if net=='BAT_TS'}=={'U2','U4','J2'}, 'Unexpected TS bypass/load'
    # The draft sheet interfaces must never become billable PCB connectors.
    for ref in ('J90','J91'):
        c=root.find(f'./components/comp[@ref="{ref}"]')
        assert c.find('./property[@name="exclude_from_board"]') is not None
        assert c.find('./property[@name="exclude_from_bom"]') is not None

def number(value):
    m=re.fullmatch(r'(\d+(?:\.\d+)?)([Mkmunp]?)(?:H)?',value)
    assert m, ('unrecognized component value',value)
    return float(m[1])*{'':1,'M':1e6,'k':1e3,'m':1e-3,'u':1e-6,'n':1e-9,'p':1e-12}[m[2]]

def calculations(root):
    v={c.get('ref'):c.findtext('value') for c in root.findall('./components/comp')}
    r=lambda ref:number(v[ref])
    bounds=resistor_bounds(root)
    lo=lambda ref:bounds[ref]['low']
    hi=lambda ref:bounds[ref]['high']
    # Include the exact selected families' total engineering allowances.
    for ref,low,high in [('R20',590,8900),('R21',1100,8000),('R22',18000,72000)]:
        assert low <= lo(ref) and hi(ref)<=high, (ref,'programming range')
    charge=[797/hi('R20'),890/r('R20'),975/lo('R20')]
    input_limit=[1330/hi('R21'),1525/r('R21'),1720/lo('R21')]
    timer=[10*k*res/1000/3600 for k,res in [(36,lo('R22')),(48,r('R22')),(60,hi('R22'))]]
    feedback=[.495*(1+lo('R31')/hi('R32')),
              .5*(1+r('R31')/r('R32')),
              .505*(1+hi('R31')/lo('R32'))]
    assert 3.0<feedback[0] and feedback[2]<3.6, 'PWM DC setpoint outside MCU range'
    assert r('R32')<500e3 and abs(r('C34')-2.2e-6/r('R31'))/(2.2e-6/r('R31'))<.1
    assert r('C30')>=4.7e-6 and r('C32')+r('C33')>=15e-6
    # Explicit illustrative load; selected XFL4020-222MEC ratings are at 25 C.
    vin=2.9; output=3.3; load=.65; efficiency=.8; fmin=1.25e6; lmin=r('L1')*.8
    duty=(output-vin)/output
    peak=load/(efficiency*(1-duty))+vin*duty/(2*fmin*lmin)
    # Demonstrate why "10k NTC" alone is insufficient for a 0..45 C pack.
    # Beta approximation, NOT qualification of an actual thermistor.
    def trip(resistance,r25,beta):
        return 1/(1/298.15+math.log(resistance/r25)/beta)-273.15
    cold=[trip(vt/i,rt,b) for vt,i,rt,b in itertools.product([2,2.2],[72e-6,78e-6],[9900,10100],[3435*.99,3435*1.01])]
    hot=[trip(vt/i,rt,b) for vt,i,rt,b in itertools.product([.270,.330],[72e-6,78e-6],[9900,10100],[3435*.99,3435*1.01])]
    # Extra hardware window: conservative full-range reference bound (29mV
    # tolerance + 1mV line effect, rounded outward to 32mV), 1% divider values,
    # comparator 8mV offset plus FULL 25mV hysteresis as uncertainty.
    def threshold(top,bottom):
        return [2.468*lo(bottom)/(hi(top)+lo(bottom))-.033,
                2.5*r(bottom)/(r(top)+r(bottom)),
                2.532*hi(bottom)/(lo(top)+hi(bottom))+.033]
    hot_ref=threshold('R41','R42');cold_ref=threshold('R43','R44')
    reference_load=2.532/(lo('R41')+lo('R42'))+2.532/(lo('R43')+lo('R44'))
    cathode_min=(3.2-2.532)/hi('R40')-reference_load
    assert cathode_min>80e-6, 'Reference current below guaranteed regulation minimum'
    # Nominal R-T endpoints from SEMITEC's 103AT table. 2.5% is an analysis
    # envelope, not a new supplier guarantee; confirm the exact probe before release.
    ntc_0_min=27280*.975*72e-6
    ntc_45_max=4911*1.025*78.02e-6 # include 20nA assumed total loading allowance
    assert ntc_0_min>cold_ref[2], 'Cold cutoff can allow charge at 0 C'
    assert ntc_45_max<hot_ref[0], 'Hot cutoff can allow charge at 45 C'
    def window(ts):return hot_ref[1]<ts<cold_ref[1]
    assert not window(0) and not window(float('inf')) and window(.75)
    return {
        'charge_current_A_min_nom_max':charge,
        'programmed_input_limit_A_min_nom_max_if_EN2_high':input_limit,
        'reset_USB100_input_limit_A_min_typ_max':[.090,.095,.100],
        'fast_charge_timer_hours_min_nom_max':timer,
        'PWM_DC_output_V_min_nom_max':feedback,
        'resistor_engineering_envelopes':bounds,
        'feedback_divider_nominal_uA':feedback[1]/(r('R31')+r('R32'))*1e6,
        'PWM_DC_scope':'VFB guarantee is specified at PS/SYNC=VIN. Excludes line/load regulation, switching ripple and transients; draft uses power-save mode, requiring further validation.',
        'feedforward_cap_F_calculated':2.2e-6/r('R31'),
        'nominal_output_capacitance_F':r('C32')+r('C33'),
        'inductor_load_example':{'input_V':vin,'output_V':output,'output_A':load,'assumed_efficiency':efficiency,'frequency_Hz':fmin,'inductance_H_min_assuming_20pct_tolerance':lmin,'peak_A':peak,'minimum_Isat_A_with_20pct_margin':peak*1.2,
            'selected_MPN':'XFL4020-222MEC','manufacturer_Isat_10pct_drop_A_at_25C':3.1,'manufacturer_DCR_max_ohm_at_25C':.0235,
            'peak_squared_DCR_upper_loss_W_for_example_at_25C':peak**2*.0235,
            'rating_exceeds_example_margin_at_25C':3.1>peak*1.2,
            'scope':'Conditional planning calculation using Coilcraft document 745-3. Actual load, thermal derating, ripple and transient validation remain required.'},
        'illustrative_10k_3435K_NTC':{'cold_trip_C_min_max':[min(cold),max(cold)],'hot_trip_C_min_max':[min(hot),max(hot)],'safe_for_0_to_45C_pack':min(cold)>=0 and max(hot)<=45,'scope':'Reject this generic assumption; require exact resistance table and tolerances or a different temperature protection circuit.'},
        'added_temperature_window':{'hot_ref_V_min_nom_max':hot_ref,'cold_ref_V_min_nom_max':cold_ref,
          'reference_cathode_A_min_at_3p2V_input':cathode_min,'cold_0C_min_TS_V':ntc_0_min,'hot_45C_max_TS_V':ntc_45_max,
          'cold_voltage_margin_V':ntc_0_min-cold_ref[2],'hot_voltage_margin_V':hot_ref[0]-ntc_45_max,
          'open_short_sensor_cases':'Both disable charging; nominal 25 C enables charging',
          'scope':'Conditional DC calculation using archived SEMITEC 103AT nominal table, assumed +/-2.5% R-T envelope and 20nA loading allowance. Exact probe tolerances, thermal contact, startup/transients and physical trip measurements remain required.',
          'R_T_source':'https://s3.amazonaws.com/snapeda/datasheet/103AT-4-70374_Semitec.pdf, manufacturer table on PDF page 2',
          'current_family_source':'https://www.semitec-global.com/products/thermistor_at/'},
        'battery_budget_example':{'capacity_mAh':1200,'usable_fraction_assumption':.8,'hours_required':16,'maximum_average_battery_mA':1200*.8/16,'scope':'Budget only. Battery and operating profile not qualified; runtime not measured.'},
    }

def mutation_checks(root):
    tested=[]
    # These real mistakes remain detectable even when ERC accepts a circuit.
    for title,ref,pin,other in [('charger IN/BAT swapped','U2','13','2'),
                              ('regulator VIN/PS-SYNC swapped','U3','5','7'),
                              ('thermal pad on supply','U2','17','13'),
                              ('temperature-disable transistor reversed','Q1','1','3'),
                              ('feedback divider reversed','R32','1','2')]:
        broken=copy.deepcopy(root)
        swap_connections(broken,ref,pin,other)
        try: structural_checks(broken)
        except AssertionError: tested.append(title)
        else: raise AssertionError('Fault not detected: '+title)
    return tested

def swap_connections(root,ref,pin,other):
    """Move complete pin nodes between nets; keep physical-pin metadata intact."""
    a=root.find(f'./nets/net/node[@ref="{ref}"][@pin="{pin}"]')
    b=root.find(f'./nets/net/node[@ref="{ref}"][@pin="{other}"]')
    parent_a=next(net for net in root.findall('./nets/net') if a in list(net))
    parent_b=next(net for net in root.findall('./nets/net') if b in list(net))
    assert parent_a is not parent_b, 'This mutation would not change connectivity'
    parent_a.remove(a);parent_b.remove(b);parent_a.append(b);parent_b.append(a)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kicad-cli',required=True,type=Path)
    p.add_argument('--config',required=True,type=Path)
    args=p.parse_args()
    env=dict(os.environ,KICAD_CONFIG_HOME=str(args.config))
    commands=[['sch','export','netlist','--format','kicadxml','-o',str(EDA/'power.net.xml'),str(EDA/'Pager-F-power.kicad_sch')],
              ['sch','erc','--format','json','--severity-all','--exit-code-violations','-o',str(EDA/'power-erc.json'),str(EDA/'Pager-F-power.kicad_sch')]]
    for cmd in commands:
        result=subprocess.run([str(args.kicad_cli),*cmd],env=env,capture_output=True,text=True,timeout=45)
        if result.returncode: raise RuntimeError(result.stdout+'\n'+result.stderr[-2000:])
    erc=json.loads((EDA/'power-erc.json').read_text())
    assert not [v for sheet in erc['sheets'] for v in sheet['violations']]
    root=ET.parse(EDA/'power.net.xml').getroot()
    structural_checks(root)
    calc=calculations(root)
    faults=mutation_checks(root)
    inputs=[EDA/'Pager-F-power.kicad_sch',EDA/'Pager-F-power.kicad_pro',EDA/'power.net.xml',EDA/'power-erc.json',Path(__file__),ROOT/'rev-f/tools/power_schematic.py',ROOT/'references/shortlist/BQ24074.pdf',ROOT/'references/shortlist/TPS63000.pdf']
    inputs+=list((EDA/'symbols').glob('*.kicad_sym'))+[EDA/'sym-lib-table',ROOT/'rev-f/tools/native_schematic.py',ROOT/'references/shortlist/TLV7042.pdf',ROOT/'references/shortlist/LM4040.pdf',ROOT/'references/shortlist/SEMITEC-103AT-table.pdf',ROOT/'references/shortlist/XFL4020.pdf']
    inputs.append(ROOT/'rev-f/assembly/passive-selections.json')
    inputs.append(ROOT/'rev-f/tools/component_values.py')
    report={
        'status':'structural_checks_pass_release_blocked','release_ready':False,
        'scope':'Draft power sheet only; no PCB layout, SPICE result, battery qualification or hardware execution',
        'checked_at':erc['date'],'kicad_version':erc['kicad_version'],'erc_violations':0,
        'physical_semiconductor_pins_checked':sum(map(len,PINS.values())),
        'fault_injections_detected':faults,'calculations':calc,
        'release_blocks':[
            'Added temperature window passes conditional DC limits; exact protected cell, probe R-T tolerances/contact, connector polarity and physical trip/startup tests remain unqualified.',
            'Reset defaults to USB100; Type-C/source current detection and USB suspend behavior must be integrated before release.',
            'XFL4020-222MEC selected; actual thermal/current margin, ceramic capacitance under DC bias and both-factory sourcing still pending.',
            'Power-save voltage, transient behavior, thermal layout and charging under system load remain unverified.',
            'MCU, keys, USB, LCD and motor are connected on separate sheets of the single board; this check covers the power sheet only.',
        ],
        'source_documents':{'BQ24074':'TI SLUS810N pp. 8-14, 26-30, 33-35','TPS63000':'TI SLVS520C pp. 3-5, 9-12, 16','TLV7042':'TI SLVSE13J pp.4,9','LM4040':'TI SLOS456Q pp.4,10'},
        'inputs_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        'commands':[[str(args.kicad_cli),*c] for c in commands],
    }
    (EDA/'power-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','erc_violations','physical_semiconductor_pins_checked','fault_injections_detected','release_ready']},indent=2))

if __name__=='__main__': main()
