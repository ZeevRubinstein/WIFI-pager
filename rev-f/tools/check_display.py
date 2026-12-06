#!/usr/bin/env python3
"""Independently audit exported panel, translation, backlight and haptic nets."""
import argparse,copy,datetime,hashlib,json,math,os,subprocess
from pathlib import Path
import xml.etree.ElementTree as ET
from component_values import resistor_bounds
from check_power import connectivity,number,swap_connections
from check_usb import copper
from sexpr import parse,children,child
ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
# Independent transcription: EastRising panel pp9-11, TI device pin tables,
# and KOTL-B-417 pp3/4/8. No expected data loaded from the generator manifest.
PINS={
 # Physical Hirose pads, independently transcribed after folding panel behind
 # the glass. Panel pin 1 (LEDA) is at pad 50; panel pin 50 (GND) at pad 1.
 'J4':{**{str(i):'GND' for i in [1,2,3,8,*range(19,41),45]},
       '50':'LCD_LEDA','49':'LCD_K1','48':'LCD_K2','47':'LCD_K3','46':'LCD_K4',
       **{str(i):'LCD_2V8' for i in [9,10,11,16,42,43,44]},'41':'PANEL_RST',
       '18':None,'17':'PANEL_MOSI','15':'PANEL_DC','14':'PANEL_SCK','13':'PANEL_CS','12':None,
       '7':None,'6':None,'5':None,'4':None,'MP':'GND'},
 'U7':{'1':'+3V3','2':'GND','3':'+3V3','4':None,'5':'LCD_2V8'},
 'U8':{'1':'GND','2':'LCD_SCK','3':None,'4':'LCD_MOSI','5':None,'6':'LCD_CS','7':None,'8':'LCD_DC','9':'PANEL_RST','10':'GND',
       '11':'LCD_RST','12':'PANEL_DC','13':'GND','14':'PANEL_CS','15':'GND','16':'PANEL_MOSI','17':'GND','18':'PANEL_SCK','19':'GND','20':'LCD_2V8'},
 'U9':{'1':'BL_ISET','2':None,'3':'LCD_K4','4':'LCD_K3','5':'LCD_K2','6':'LCD_K1','7':'GND','8':'LCD_LEDA',
       '9':'BL_C2P','10':'BL_C1P','11':'BL_C1N','12':'BL_C2N','13':'+3V3','14':'GND','15':'LCD_BL','16':'LCD_BL','17':'GND'},
 'Q2':{'1':'MOTOR_GATE','2':'GND','3':'MOTOR_N'},'D3':{'1':'+3V3','2':'MOTOR_N'},'M1':{'1':'+3V3','2':'MOTOR_N'}
}
PATHS={
 'R60':('BL_ISET','GND',10500),'R61':('LCD_BL','GND',100000),
 'R62':('LCD_SCK','GND',100000),'R63':('LCD_MOSI','GND',100000),'R64':('+3V3','LCD_CS',100000),
 'R65':('LCD_DC','GND',100000),'R66':('LCD_RST','GND',100000),
 'R70':('MOTOR_EN','MOTOR_GATE',100),'R71':('MOTOR_GATE','GND',100000),
 'C60':('+3V3','GND',1e-6),'C61':('LCD_2V8','GND',1e-6),'C62':('LCD_2V8','GND',100e-9),'C63':('LCD_2V8','GND',100e-9),
 'C64':('+3V3','GND',2.2e-6),'C65':('LCD_LEDA','GND',1e-6),'C66':('BL_C1P','BL_C1N',470e-9),'C67':('BL_C2P','BL_C2N',470e-9),
 'C70':('+3V3','MOTOR_N',100e-9),'C71':('+3V3','GND',10e-6)
}
def check(root):
    n=connectivity(root);comps={c.get('ref'):c for c in root.findall('./components/comp')}
    for ref,pins in PINS.items():
        assert {p for r,p in n if r==ref}==set(pins),(ref,'physical pin membership')
        for pin,wanted in pins.items():
            net,attrs=n[ref,pin]
            if wanted is None:assert attrs['pintype'].endswith('no_connect'),(ref,pin,'must remain NC')
            else:assert net==wanted,(ref,pin,'wrong display/motor net',net,wanted)
    for ref,(one,two,value) in PATHS.items():
        assert (n[ref,'1'][0],n[ref,'2'][0])==(one,two),(ref,'incorrect connection')
        assert math.isclose(number(comps[ref].findtext('value')),value,rel_tol=1e-12),(ref,'incorrect value')
    for ref,mpn in {'J4':'FH12-50S-0.5SH(55)','U7':'TLV75728PDBVR','U8':'SN74LVC244APWR','U9':'TPS60230RGTR','Q2':'AO3400A','M1':'Z4TH3B0791626'}.items():
        assert comps[ref].findtext('./fields/field[@name="MPN"]')==mpn,(ref,'exact part mismatch')
    assert comps['M1'].find('./property[@name="dnp"]') is not None,'Spring-contact motor must be DNP in PCBA'
    assert 'final case-retained' in comps['M1'].findtext('./fields/field[@name="Assembly"]',''),'Motor assembly instruction missing'
    # Verify MCU-to-buffer-to-panel continuity across the actual integrated netlist.
    for mcu,inp,out,panel in [('32','2','18','14'),('31','4','16','17'),('13','6','14','13'),('14','8','12','15'),('15','11','9','41')]:
        assert n['U1',mcu][0]==n['U8',inp][0]
        assert n['U8',out][0]==n['J4',panel][0]
        assert n['U8',inp][0]!=n['U8',out][0], 'Translation bypassed'
    assert n['U1','9'][0]==n['U9','15'][0]==n['U9','16'][0]=='LCD_BL'
    assert n['U1','10'][0]==n['R70','1'][0]=='MOTOR_EN'
    # Driver D1 is the regulation feedback channel; it must reach a real cathode.
    assert {k for k,v in n.items() if v[0]=='LCD_K1'}=={('J4','49'),('U9','6')}
    return comps

def footprint_checks(comps,stock):
    paths={}
    for ref in PINS:
        lib,name=comps[ref].findtext('footprint').split(':')
        path=(EDA/'footprints' if lib=='Pager' else stock)/(lib+'.pretty')/(name+'.kicad_mod')
        assert {r[0] for r in copper(path) if r[0]}==set(PINS[ref]),(ref,'footprint pin membership')
        paths[ref]=path
    # Hirose series p10: 50 contacts, pitch .5, total span24.5, lands .3x1.3;
    # mount outer span30.1, inner span26.5, length2.2, 1.5 gap to signal lands.
    expected={(str(i),-12.25+.5*(i-1),-1.85,.3,1.3) for i in range(1,51)}
    expected.update({('MP',-14.15,1.4,1.8,2.2),('MP',14.15,1.4,1.8,2.2)})
    assert set(copper(paths['J4']))==expected, 'FH12 reference land mismatch'
    assert not children(parse(paths['J4'].read_text()),'model'), 'Unqualified connector 3D model present'
    for pad in children(parse(paths['J4'].read_text()),'pad'):
        if str(pad[1]).isdigit():
            assert float(child(pad,'solder_paste_margin')[1])==-.025,'FH12 stencil aperture mismatch'
    # KOTL p8 working pads: x6.5..9.5 from standard line, 2.2 wide,
    # center spacing2.7. These are exposed spring-contact lands, NOT reflow pads.
    assert set(copper(paths['M1']))=={('1',8,-1.35,3,2.2),('2',8,1.35,3,2.2)}
    for pad in children(parse(paths['M1'].read_text()),'pad'):
        assert set(child(pad,'layers')[1:])=={'F.Cu','F.Mask'}, 'Motor spring lands must not have solder paste'
    return {ref:{'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'scope':'manufacturer copper dimensions checked; mating/retention envelope pending' if ref in {'J4','M1'} else 'pin membership only; exact copper/package drawing audit pending'} for ref,path in paths.items()}

def calculations(root):
    bounds=resistor_bounds(root)
    r=bounds['R60']['nominal']
    rail=[.495*(1+bounds['R31']['low']/bounds['R32']['high']),.505*(1+bounds['R31']['high']/bounds['R32']['low'])]
    nominal=4*.6*260/r
    upper=4*.62*280/bounds['R60']['low']*1.03*1.02
    assert nominal<.07 and upper<.08
    # Cold-copper estimate only; manufacturer stall specification is at rated
    # 3V and 20C, not a guaranteed full-temperature current model.
    motor_cold=rail[1]/(35*.8*(1+.00393*(-30-20)))
    assert motor_cold<.2 and 3.2<rail[0]<rail[1]<3.6
    return {'backlight_nominal_total_A':nominal,'backlight_conditional_upper_total_A':upper,
        'backlight_limit_A':.08,'backlight_conditions':['TI gain/line limits specified at ISET80uA; chosen setting is about57uA','matching specified at25C','main 3.3V rail must stay above3.2V','bench current/brightness and startup verification required'],
        'motor_cold_copper_estimate_A':motor_cold,'motor_conditions':['35ohm +/-20% at20C','copper coefficient0.00393/K assumed',f'{rail[1]:.6f}V upper PWM DC estimate','not a full-temperature motor guarantee'],
        'logic_supply_V':2.8,'logic_conditions':[f'TLV757 accuracy table uses VIN=VOUT+0.5V; minimum PWM setpoint gives{rail[0]-2.8:.6f}V headroom','low-load dropout is expected to be smaller but regulation/line/load/transients still require qualification','selected capacitor effective capacitance must exceed0.47uF'],
        'SPI_write_cycle_min_ns':66,'SPI_conditions':['ST7789V v1.0 p43','PagerDisplay overrides begin so real init command table also uses10MHz; verify/display_clock.py exercises actual pinned driver','buffer delay and real flex loading require scope measurement']}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kicad-cli',required=True,type=Path);p.add_argument('--config',required=True,type=Path);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
    command=[str(a.kicad_cli),'sch','export','netlist','--format','kicadxml','-o',str(EDA/'display-integrated.net.xml'),str(EDA/'Pager-F.kicad_sch')]
    env=dict(os.environ,KICAD_CONFIG_HOME=str(a.config))
    subprocess.run(command,env=env,capture_output=True,text=True,timeout=45,check=True)
    root=ET.parse(EDA/'display-integrated.net.xml').getroot();comps=check(root);fps=footprint_checks(comps,a.footprints);caught=[]
    for label,ref,one,two in [('panel clock/DC swapped','J4','14','15'),('serial mode bit wrong','J4','44','45'),
        ('buffer output bypass/mapping error','U8','12','14'),('backlight D1 feedback disconnected','U9','6','2'),
        ('motor flyback reversed','D3','1','2'),('motor MOSFET drain/source reversed','Q2','2','3')]:
        bad=copy.deepcopy(root);swap_connections(bad,ref,one,two)
        try:check(bad)
        except AssertionError:caught.append(label)
        else:raise AssertionError('Fault escaped: '+label)
    bad=copy.deepcopy(root);src=bad.find('./nets/net[@name="LCD_DC"]');dst=bad.find('./nets/net[@name="GND"]')
    dst.extend(list(src));bad.find('./nets').remove(src)
    try:check(bad)
    except AssertionError:caught.append('control line shorted to ground')
    else:raise AssertionError('Control short escaped')
    bad=copy.deepcopy(root);bad.find('./components/comp[@ref="R60"]/value').text='7.5k'
    try:check(bad)
    except AssertionError:caught.append('backlight setting changed to excessive current')
    else:raise AssertionError('Current setting mutation escaped')
    bad=copy.deepcopy(root);motor=bad.find('./components/comp[@ref="M1"]');motor.remove(motor.find('./property[@name="dnp"]'))
    try:check(bad)
    except AssertionError:caught.append('spring-contact motor incorrectly included in PCBA reflow')
    else:raise AssertionError('Motor assembly mutation escaped')
    bad=copy.deepcopy(root)
    for pin in range(1,26):
        if connectivity(bad)['J4',str(pin)][0]!=connectivity(bad)['J4',str(51-pin)][0]:
            swap_connections(bad,'J4',str(pin),str(51-pin))
    try:check(bad)
    except AssertionError:caught.append('panel numbers wrongly used as physical connector pad numbers')
    else:raise AssertionError('Folded panel reversal escaped')
    inputs=[Path(__file__),ROOT/'rev-f/tools/component_values.py',ROOT/'rev-f/tools/display_schematic.py',ROOT/'rev-f/tools/display_footprints.py',ROOT/'rev-f/tools/native_schematic.py',ROOT/'rev-f/tools/compose_schematic.py',ROOT/'rev-f/tools/check_power.py',ROOT/'rev-f/tools/check_usb.py',ROOT/'rev-f/tools/sexpr.py',EDA/'Pager-F.kicad_sch',EDA/'display-integrated.net.xml',*sorted((EDA/'sheets').glob('*.kicad_sch')),
        *[ROOT/'references/shortlist'/n for n in ['TPS60230.pdf','TLV757P.pdf','SN74LVC244A.pdf','KOTL-Z4TH3B0791626.pdf','FH12-bottom-engineering.pdf']],ROOT/'references/components/e-panel.pdf',ROOT/'references/components/FH12-seriesE.pdf']
    inputs.append(ROOT/'rev-f/assembly/passive-selections.json')
    report={'status':'display_and_motor_structural_checks_pass_release_blocked','release_ready':False,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'physical_pins_checked':sum(map(len,PINS.values())),'passive_paths_checked':len(PATHS),'command':command,
        'fault_injections_detected':caught,'footprints':fps,'calculations':calculations(root),
        'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        'controller_reference':'https://dl.espressif.com/dl/schematics/ST7789V_SPEC_V1.0.pdf pp32-34,43',
        'remaining':['exact diode and passives, package drawings and capacitor derating','display choice and both-factory sourcing','FPC pin-one/contact-side/mating/latch section','motor retention/contact force and rotating keepout; no reflow qualification','LCD sleep/wake implemented and host-tested; physical timing remains open','power budget, USB current policy, power sequence and real signal integrity','PCB and enclosure design','physical display/haptic/battery-life tests']}
    (EDA/'display-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','physical_pins_checked','passive_paths_checked','fault_injections_detected','release_ready']},indent=2))
if __name__=='__main__':main()
