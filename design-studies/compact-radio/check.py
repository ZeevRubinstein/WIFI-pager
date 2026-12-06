#!/usr/bin/env python3
"""Independently check exported compact module nets and manufacturer land geometry."""
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from sexpr import parse,child,children
from check_component_footprints import dxf_entities,bounds,midpoint,pad_polygon

# Independent transcription of Espressif v1.8 Table 3-1, pp11-12.
FUNCTIONS=dict(enumerate(['GND','3V3','EN','IO4','IO5','IO6','IO7','IO15','IO16',
 'IO17','IO18','IO8','USB_D-','USB_D+','IO3','IO46','IO9','IO10','IO11','IO12',
 'IO13','IO14','IO21','IO47','IO48','IO45','IO0','IO35','IO36','IO37','IO38',
 'IO39','IO40','IO41','IO42','RXD0','TXD0','IO2','IO1','GND','GND'],1))
NETS={1:'GND',2:'+3V3',3:'EN',5:'LCD_BL',6:'MOTOR_EN',7:'CHARGING_N',8:'KEY_BACK',
 9:'KEY_OK',10:'KEY_NEXT',11:'KEY_PREV',12:'POWER_GOOD_N',13:'USB_DM_MCU',14:'USB_DP_MCU',
 16:'STRAP_IO46',17:'LCD_CS',18:'LCD_DC',19:'LCD_RST',20:'CHG_EN1',21:'CHG_EN2',
 26:'STRAP_IO45',27:'BOOT_N',28:'LCD_MOSI',29:'LCD_SCK',30:'CC_OUT1',31:'CC_OUT2',
 36:'UART_RX',37:'UART_TX',38:'VBUS_ADC',39:'BAT_ADC',40:'GND',41:'GND'}


def netmap(root):
    result={}
    for net in root.findall('./nets/net'):
        for n in net.findall('node'):
            k=(n.get('ref'),n.get('pin'))
            assert k not in result
            result[k]=(net.get('name'),dict(n.attrib))
    return result


def circuit_check(root):
    n=netmap(root)
    assert {int(p) for r,p in n if r=='U1'}==set(range(1,42))
    for pin,function in FUNCTIONS.items():
        net,attrs=n['U1',str(pin)]
        assert attrs['pinfunction']==function,('physical pin function',pin,function,attrs)
        if pin in NETS:assert net==NETS[pin],('wrong physical net',pin,net)
        else:assert attrs['pintype'].endswith('+no_connect'),('unused MCU pin',pin,net)
    old=netmap(ET.parse(ROOT/'rev-f/electronics/integrated.net.xml').getroot())
    assert {k for k in n if k[0]!='U1'}=={k for k in old if k[0]!='U1'}
    for k,(net,attrs) in old.items():
        if k[0]=='U1':continue
        assert n[k]==(net,attrs),('non-MCU connection changed',k,n[k],(net,attrs))
    return n


def footprint_check(r):
    pads=children(r,'pad');smd=[p for p in pads if p[2]=='smd']
    vias=[p for p in pads if p[2]=='thru_hole']
    assert len(smd)==49 and len(vias)==12
    assert {int(p[1]) for p in pads}==set(range(1,42))
    # Independent PDF pad-number geometry, not the generator's stock copy.
    expected={n:(-8.75,-8.41+1.27*(n-1)) for n in range(1,15)}
    expected.update({n:(-6.985+1.27*(n-15),9.35) for n in range(15,27)})
    expected.update({n:(8.75,8.1-1.27*(n-27)) for n in range(27,41)})
    for p in smd:
        pin=int(p[1]);xy=list(map(float,child(p,'at')[1:3]))
        if pin!=41:assert max(abs(a-b) for a,b in zip(xy,expected[pin]))<1e-6,('numbered pad location',pin)
    # Manufacturer DXF contains 49 copper polygons and a separate legend swatch.
    # The outline has a 0.00067 mm drawing discrepancy; compare within 0.01 mm.
    entities=dxf_entities(ROOT/'references/shortlist/ESP32-S3-WROOM-1U-footprint.dxf')
    outline=[];polygons=[];circles=[]
    for e in entities:
        a=dict(e);kind=e[0][1]
        if kind=='LINE' and a[8]=='Outline':
            outline += [(float(a[10]),float(a[20])),(float(a[11]),float(a[21]))]
    cx,cy=midpoint(outline);ox1,oy1,ox2,oy2=bounds(outline)
    for e in entities:
        a=dict(e);kind=e[0][1]
        if kind=='LWPOLYLINE':
            pts=[]
            for code,value in e:
                if code==10:pts.append([float(value)])
                elif code==20:pts[-1].append(float(value))
            x,y=midpoint(pts)
            if ox1-1<x<ox2+1 and oy1-1<y<oy2+1:
                polygons.append([(x-cx,cy-y) for x,y in pts])
        if kind=='CIRCLE' and ox1<float(a[10])<ox2 and oy1<float(a[20])<oy2:
            circles.append((float(a[10])-cx,cy-float(a[20]),2*float(a[40])))
    assert len(polygons)==49 and len(circles)==12
    errors=[];remaining=polygons[:]
    for p in smd:
        actual=bounds(pad_polygon(p))
        best=min(remaining,key=lambda q:max(abs(a-b) for a,b in zip(actual,bounds(q))))
        error=max(abs(a-b) for a,b in zip(actual,bounds(best)))
        assert error<.01,('DXF land mismatch',p[1],error)
        errors.append(error);remaining.remove(best)
        assert set(child(p,'layers')[1:])=={'F.Cu','F.Mask','F.Paste'}
    for p in vias:
        x,y=map(float,child(p,'at')[1:3]);d=float(child(p,'drill')[1])
        best=min(circles,key=lambda q:abs(x-q[0])+abs(y-q[1]))
        assert max(abs(x-best[0]),abs(y-best[1]),abs(d-best[2]))<.01
        assert child(p,'layers')[1:]==['*.Cu']
        assert abs((float(child(p,'size')[1])-d)/2-.15)<1e-9
        circles.remove(best)
    return {'copper_lands':49,'physical_pin_numbers':41,'thermal_holes':12,
            'max_DXF_land_bound_difference_mm':max(errors),'drawing_comparison_tolerance_mm':.01,
            'thermal_drill_mm':.25,'thermal_annular_ring_mm':.15,
            'scope':'Geometry/pin numbering only; tenting, mask webs, stencil and reflow remain unqualified.'}


def main():
    root=ET.parse(HERE/'electronics/integrated.net.xml').getroot();n=circuit_check(root)
    fp=HERE/'electronics/footprints/Compact.pretty/ESP32-S3-WROOM-1U_ManufacturerLand.kicad_mod'
    r=parse(fp.read_text());geometry=footprint_check(r)
    erc=json.loads((HERE/'electronics/erc.json').read_text())
    violations=[v for s in erc['sheets'] for v in s['violations']];assert not violations,violations
    # Check the existing compiled-target GPIO contract without rebuilding it.
    text=(ROOT/'firmware/src/board.h').read_text()
    fw={k:int(v) for k,v in re.findall(r'\b(\w+)\s*=\s*(\d+)',text)}
    api={'Clock':('LCD_SCK',36),'Mosi':('LCD_MOSI',35),'ChipSelect':('LCD_CS',9),
         'DataCommand':('LCD_DC',10),'Reset':('LCD_RST',11),'Backlight':('LCD_BL',5),
         'Motor':('MOTOR_EN',6),'ChargeEn1':('CHG_EN1',12),'ChargeEn2':('CHG_EN2',13),
         'Charging':('CHARGING_N',7),'PowerGood':('POWER_GOOD_N',8),'CcOut1':('CC_OUT1',37),
         'CcOut2':('CC_OUT2',38),'BatteryAdc':('BAT_ADC',1),'VbusAdc':('VBUS_ADC',2)}
    for name,(net,gpio) in api.items():
        assert fw[name]==gpio
        pin=next(p for p,fun in FUNCTIONS.items() if fun=='IO'+str(gpio));assert NETS[pin]==net
    assert [int(x) for x in re.search(r'Keys\[\]\s*=\s*\{([^}]+)\}',text)[1].split(',')]==[18,17,16,15]
    faults=[]
    for label,a,b in [('USB polarity swapped',13,14),('MINI supply pad reused',2,3),
                       ('GPIO48 grounded',25,40),('Back and Prev swapped',8,11)]:
        bad=copy.deepcopy(root);nodes={x.get('pin'):x for x in bad.findall('./nets/net/node') if x.get('ref')=='U1'}
        nodes[str(a)].set('pin',str(b));nodes[str(b)].set('pin',str(a))
        try:circuit_check(bad)
        except AssertionError:faults.append(label)
        else:raise AssertionError('Undetected circuit fault '+label)
    for label,mutate in [('shifted USB land',lambda b:child(next(p for p in children(b,'pad') if p[1]=='13'),'at').__setitem__(1,-8.0)),
                          ('solid stock center pad',lambda b:child(next(p for p in children(b,'pad') if p[1]=='41'),'size').__setitem__(1,3.9))]:
        bad=copy.deepcopy(r);mutate(bad)
        try:footprint_check(bad)
        except AssertionError:faults.append(label)
        else:raise AssertionError('Undetected footprint fault '+label)
    files=[Path(__file__),HERE/'build.py',fp,ROOT/'firmware/src/board.h',
           ROOT/'references/shortlist/ESP32-S3-WROOM.pdf',ROOT/'references/shortlist/ESP32-S3-WROOM-1U-footprint.dxf',
           ROOT/'rev-f/electronics/integrated.net.xml',*sorted((HERE/'electronics').glob('*.kicad_sch')),
           *sorted((HERE/'electronics/sheets').glob('*.kicad_sch')),HERE/'electronics/integrated.net.xml',HERE/'electronics/erc.json']
    report={'status':'native_schematic_pin_migration_and_footprint_checks_pass','release_ready':False,
            'ERC_errors':0,'ERC_warnings':0,'native_component_count':len(root.findall('./components/comp')),
            'non_MCU_physical_pin_assignments_preserved':len([k for k in n if k[0]!='U1']),
            'MCU_physical_pins_checked':41,'firmware_GPIO_contract_preserved':True,
            'footprint':geometry,'faults_detected':faults,
            'remaining':['Compact populated placement/routing and electrical layout checks','Module STEP datum and full 3D stack',
                         'Antenna gain discrepancy, cable routing, metal clearances and closed-case RF testing',
                         'Both supplier acceptance and final quotations','Physical first-article validation'],
            'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (HERE/'check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='input_hashes'},indent=2))

if __name__=='__main__':main()
