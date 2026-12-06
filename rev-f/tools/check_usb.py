#!/usr/bin/env python3
"""Check exported USB physical-pad connectivity and manufacturer copper geometry."""
import argparse,copy,datetime,hashlib,json,math,os,subprocess
from pathlib import Path
import xml.etree.ElementTree as ET
from component_values import resistor_bounds
from check_power import connectivity,number,swap_connections
from sexpr import parse,children,child
ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
# Independent sources: GCT USB4105 drawing pin table; TI SLLSEQ8D p.3;
# TI SLLSEG9C p.3 DRL pin table. Do not read generator intent as expected data.
PINS={
 'J3':{'A1':'GND','A12':'GND','B1':'GND','B12':'GND','S1':'GND',
       'A4':'VBUS_RAW','A9':'VBUS_RAW','B4':'VBUS_RAW','B9':'VBUS_RAW','A5':'USB_CC1','B5':'USB_CC2',
       'A6':'USB_DP','B6':'USB_DP','A7':'USB_DM','B7':'USB_DM','A8':None,'B8':None},
 'U6':{'1':'USB_CC1','2':'USB_CC2','3':'GND','4':'CC_VBUS_DET','5':None,'6':None,
       '7':'CC_OUT1','8':'CC_OUT2','9':None,'10':'GND','11':'GND','12':'+3V3'},
 'D1':{'1':None,'2':None,'3':'USB_DM','4':'GND','5':'USB_DP'},
 'D2':{'1':None,'2':None,'3':'USB_CC1','4':'GND','5':'USB_CC2'},
 'U10':{'A1':'VBUS_RAW','A2':None,'B1':'VBUS_RAW','B2':'VBUS','C1':'GND','C2':'USB_ILIM'},
 'Q3':{'1':'CHG_EN2','2':'GND','3':'USB_ILIM_HIGH'},
}

def check(root):
    n=connectivity(root)
    for ref,pins in PINS.items():
        assert {p for r,p in n if r==ref}==set(pins),(ref,'pad membership')
        for pin,wanted in pins.items():
            net,attrs=n[ref,pin]
            if wanted is None:assert attrs['pintype'].endswith('+no_connect'),(ref,pin,'must be NC')
            else:assert net==wanted,(ref,pin,'wrong USB net',net,wanted)
    for ref,pins in {'R50':('VBUS_RAW','CC_VBUS_DET'),'R51':('+3V3','CC_OUT1'),'R52':('+3V3','CC_OUT2'),'C50':('+3V3','GND'),
                     'R80':('USB_ILIM','GND'),'R81':('USB_ILIM','USB_ILIM_HIGH'),'C80':('VBUS_RAW','GND')}.items():
        assert tuple(n[ref,str(i)][0] for i in [1,2])==pins,(ref,'wrong path')
    components={c.get('ref'):c for c in root.findall('./components/comp')}
    for ref,value in {'R50':887000,'R51':100000,'R52':100000,'C50':100e-9,'R80':19100,'R81':1210,'C80':1e-6}.items():
        assert math.isclose(number(components[ref].findtext('value')),value,rel_tol=1e-12),(ref,'wrong value')
    for ref,mpn in {'J3':'USB4105-GF-A','U6':'TUSB320LAIRWBR','D1':'TPD2E2U06DRLR','D2':'TPD2E2U06DRLR','U10':'TPS22950YBHR','Q3':'AO3400A'}.items():
        assert components[ref].findtext('./fields/field[@name="MPN"]')==mpn,(ref,'exact MPN changed')
    # The controller provides its own Rd. Extra 5.1k pull-downs would change CC detection.
    for net,wanted in {
        'USB_CC1':{('J3','A5'),('U6','1'),('D2','3')},
        'USB_CC2':{('J3','B5'),('U6','2'),('D2','5')},
        'USB_DP':{('J3','A6'),('J3','B6'),('D1','5'),('R11','1')},
        'USB_DM':{('J3','A7'),('J3','B7'),('D1','3'),('R10','1')},
        'CC_VBUS_DET':{('R50','2'),('U6','4')},
        'CC_OUT1':{('U6','7'),('R51','2'),('U1','33')},
        'CC_OUT2':{('U6','8'),('R52','2'),('U1','34')},
        'USB_ILIM':{('U10','C2'),('R80','1'),('R81','1')},
        'USB_ILIM_HIGH':{('R81','2'),('Q3','3')},
    }.items():assert {key for key,value in n.items() if value[0]==net}==wanted,(net,'unexpected connection/loading')
    assert n['R11','2'][0]==n['U1','24'][0]=='USB_DP_MCU'
    assert n['R10','2'][0]==n['U1','23'][0]=='USB_DM_MCU'
    assert n['J3','A4'][0]==n['U10','B1'][0]=='VBUS_RAW'
    assert n['U10','B2'][0]==n['U2','13'][0]=='VBUS'
    assert n['Q3','1'][0]==n['U1','17'][0]==n['U2','5'][0]=='CHG_EN2'
    return components

def copper(path):
    return [(p[1],*map(float,child(p,'at')[1:3]),*map(float,child(p,'size')[1:3])) for p in children(parse(path.read_text()),'pad')]

def footprints(components,stock):
    files={}
    for ref in PINS:
        name=components[ref].findtext('footprint');lib,part=name.split(':')
        path=(EDA/'footprints' if lib=='Pager' else stock)/(lib+'.pretty')/(part+'.kicad_mod')
        assert {p[0] for p in copper(path) if p[0]}==set(PINS[ref]),(ref,'footprint pad mismatch')
        files[ref]=path
    # TI RWB0012A board example (retained TUSB PDF p.36): outer long lands
    # 0.7 x 0.2 on 1.3 spacing; other lands 0.2 x 0.5 on 1.5 spacing.
    qfn={('1',-.65,-.2,.7,.2),('2',-.65,.2,.7,.2),('7',.65,.2,.7,.2),('8',.65,-.2,.7,.2)}
    for pin,x in [(3,-.6),(4,-.2),(5,.2),(6,.6)]:qfn.add((str(pin),x,.75,.2,.5))
    for pin,x in [(9,.6),(10,.2),(11,-.2),(12,-.6)]:qfn.add((str(pin),x,-.75,.2,.5))
    assert set(copper(files['U6']))==qfn,'TI RWB reference land mismatch'
    # TI DRL0005A board example (retained TPD PDF p.18).
    drl={('1',-.74,-.5,.67,.3),('2',-.74,0,.67,.3),('3',-.74,.5,.67,.3),('4',.74,.5,.67,.3),('5',.74,-.5,.67,.3)}
    for ref in ['D1','D2']:assert set(copper(files[ref]))==drl,'TI DRL reference land mismatch'
    # GCT component-side land pattern. Four VBUS/GND pairs share copper lands.
    xs={'A1':-3.2,'B12':-3.2,'A4':-2.4,'B9':-2.4,'B8':-1.75,'A5':-1.25,'B7':-.75,'A6':-.25,
        'A7':.25,'B6':.75,'A8':1.25,'B5':1.75,'B4':2.4,'A9':2.4,'B1':3.2,'A12':3.2}
    gct={(pin,x,-3.68,.6 if abs(x)>=2.4 else .3,1.15) for pin,x in xs.items()}
    for x in [-4.32,4.32]:gct.update({('S1',x,-3.105,1,2.1),('S1',x,1.075,1,1.8)})
    gct.update({('',-2.89,-2.605,.65,.65),('',2.89,-2.605,.65,.65)})
    assert set(copper(files['J3']))==gct,'GCT reference land mismatch'
    pads=children(parse(files['J3'].read_text()),'pad')
    for p in pads:
        if not p[1]:
            assert child(p,'drill')[1:]==['0.65'] and p[2]=='np_thru_hole'
            assert child(p,'layers')[1:]==['*.Cu','*.Mask'],'NPTH must clear every copper layer'
        if p[1]=='S1':assert child(p,'drill')[1:]==['oval','0.6','1.7' if float(child(p,'at')[2])<0 else '1.4']
    # TI SLVSFJ2B pp.4/22/23, independently transcribed component-side pattern.
    bga=children(parse(files['U10'].read_text()),'pad')
    wanted={(row+col,x,y,.2,.2) for row,y in [('A',-.4),('B',0),('C',.4)] for col,x in [('1',-.2),('2',.2)]}
    assert {p for p in copper(files['U10']) if p[0]}==wanted,'U10 copper/numbering differs from manufacturer'
    for pad in bga:
        if pad[1]:
            assert pad[3]=='circle' and child(pad,'layers')[1:]==['F.Cu','F.Mask']
            assert math.isclose(float(child(pad,'solder_mask_margin')[1]),.05)
        else:
            assert pad[3]=='roundrect' and child(pad,'layers')[1:]==['F.Paste']
            assert list(map(float,child(pad,'size')[1:3]))==[.21,.21]
            # The native file serializes the ratio to six decimal places.
            assert math.isclose(float(child(pad,'roundrect_rratio')[1])*.21,.05,abs_tol=1e-7)
    assert len(bga)==12,'Six copper and six separate paste apertures required'
    assert {tuple(map(float,child(pad,'at')[1:3])) for pad in bga if not pad[1]}=={p[1:3] for p in wanted}
    return {ref:{'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()} for ref,path in files.items()}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kicad-cli',required=True,type=Path);p.add_argument('--config',required=True,type=Path);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
    command=[str(a.kicad_cli),'sch','export','netlist','--format','kicadxml','-o',str(EDA/'usb-integrated.net.xml'),str(EDA/'Pager-F.kicad_sch')]
    env=dict(os.environ,KICAD_CONFIG_HOME=str(a.config))
    r=subprocess.run(command,env=env,capture_output=True,text=True,timeout=45)
    assert r.returncode==0,r.stdout+r.stderr
    root=ET.parse(EDA/'usb-integrated.net.xml').getroot();components=check(root);fps=footprints(components,a.footprints)
    caught=[]
    for label,ref,pin,other in [('reversed-plug D+/D- swap','J3','B6','B7'),('CC result bits swapped','U6','7','8'),
                               ('sink strap tied to supply','U6','3','12'),('ESD ground/signal swap','D1','4','5'),
                               ('limiter input/output reversed','U10','B1','B2'),('limit-select FET drain/source reversed','Q3','2','3')]:
        bad=copy.deepcopy(root);swap_connections(bad,ref,pin,other)
        try:check(bad)
        except AssertionError:caught.append(label)
        else:raise AssertionError('Fault escaped: '+label)
    for label,net1,net2 in [('VBUS_DET resistor bypassed','CC_VBUS_DET','VBUS_RAW'),('USB data short to ground','USB_DP','GND'),
                          ('input limiter bypassed','VBUS_RAW','VBUS')]:
        bad=copy.deepcopy(root);src=bad.find(f'./nets/net[@name="{net1}"]');dst=bad.find(f'./nets/net[@name="{net2}"]')
        dst.extend(list(src));bad.find('./nets').remove(src)
        try:check(bad)
        except AssertionError:caught.append(label)
        else:raise AssertionError('Fault escaped: '+label)
    bad=copy.deepcopy(root);net=bad.find('./nets/net[@name="USB_CC1"]');ET.SubElement(net,'node',{'ref':'UNWANTED_RD','pin':'1','pinfunction':'~','pintype':'passive'})
    try:check(bad)
    except AssertionError:caught.append('extra CC pull-down changes detection')
    else:raise AssertionError('Extra Rd escaped')
    for ref,field,value,label in [('U10','./fields/field[@name="MPN"]','TPS22950CDDCR','wrong minimum-current package variant'),
                                 ('R80','value','2.21k','default limit accidentally set to 500mA')]:
        bad=copy.deepcopy(root);bad.find(f'./components/comp[@ref="{ref}"]/{field}').text=value
        try:check(bad)
        except AssertionError:caught.append(label)
        else:raise AssertionError('Fault escaped: '+label)
    # Datasheet RVBUS accepted range 855..920 kohm, resistor assumed ±1%.
    bounds=resistor_bounds(root)['R50']
    assert 855e3 <= bounds['low'] and bounds['high'] <= 920e3
    inputs=[Path(__file__),ROOT/'rev-f/tools/component_values.py',ROOT/'rev-f/assembly/passive-selections.json',ROOT/'rev-f/tools/check_power.py',ROOT/'rev-f/tools/native_schematic.py',ROOT/'rev-f/tools/usb_schematic.py',ROOT/'rev-f/tools/usb_footprints.py',ROOT/'rev-f/tools/sexpr.py',
            EDA/'usb-integrated.net.xml',EDA/'Pager-F.kicad_sch',EDA/'sheets/usb.kicad_sch',EDA/'sheets/control.kicad_sch',EDA/'sheets/power.kicad_sch',
            ROOT/'references/shortlist/TUSB320LAI.pdf',ROOT/'references/shortlist/TPD2E2U06.pdf',ROOT/'references/shortlist/TPS22950.pdf',ROOT/'references/components/pager-GCT-E.pdf']
    inputs.append(ROOT/'rev-f/assembly/passive-selections.json')
    version=subprocess.run([str(a.kicad_cli),'version'],env=env,capture_output=True,text=True,timeout=10,check=True).stdout.strip()
    report={'status':'usb_structural_checks_pass_release_blocked','release_ready':False,'physical_pins_checked':sum(map(len,PINS.values())),
        'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'kicad_version':version,'command':command,
        'fault_injections_detected':caught,'footprints':fps,'VBUS_DET_resistance_ohm_bounds':[bounds['low'],bounds['high']],
        'integrated_paths':['both USB plug orientations to native MCU D+/D- through 22 ohm','CC1/CC2 to TUSB320 with no duplicate Rd','CC outputs to GPIO37/38','raw VBUS through TPS22950 to charger IN and auxiliary loads','GPIO13/CHG_EN2 selects charger mode and limiter range','common supply/ground'],
        'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        'remaining':['qualify Q3 leakage effect on low current range and physical whole-port current','limiter/charger interaction and low-battery/no-battery startup','board impedance, ESD return path and input transient/EMC testing','U10 0.075mm stencil reference and both-factory assembly process review','both-factory exact-part sourcing','physical enumeration and reversed-cable testing']}
    (EDA/'usb-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','physical_pins_checked','fault_injections_detected','release_ready']},indent=2))
if __name__=='__main__':main()
