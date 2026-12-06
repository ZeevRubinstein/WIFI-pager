#!/usr/bin/env python3
"""Generate the USB-C sink, native USB data and CC-detection circuit."""
import argparse,copy
from pathlib import Path
from native_schematic import Schematic,children
from usb_footprints import write_usb_footprints
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--symbols',required=True,type=Path);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
write_usb_footprints(a.footprints,ROOT/'rev-f/electronics')
doc=Schematic(a.symbols,ROOT/'rev-f/electronics','Pager-F-usb','Wi-Fi pager Rev F - USB-C sink and input limiter','A2')
add=doc.add
nets={p:'GND' for p in ['A1','A12','B1','B12','S1']}
nets.update({p:'VBUS_RAW' for p in ['A4','A9','B4','B9']})
nets.update({'A5':'USB_CC1','B5':'USB_CC2','A6':'USB_DP','B6':'USB_DP','A7':'USB_DM','B7':'USB_DM','A8':None,'B8':None})
add('J3','Connector:USB_C_Receptacle_USB2.0_16P','USB4105-GF-A',(55,70),nets,'USB4105-GF-A',
    'Pager:GCT_USB4105_GF_A',fields_at=(45,35))
# The LA part has the same physical pad assignment as this library symbol.
# Give it its own name and exact datasheet; do not substitute the HA active-high part.
symbol=copy.deepcopy(doc.symbol('Interface_USB:TUSB320I'));symbol[1]='TUSB320LAIRWBR'
for unit in children(symbol,'symbol'):unit[1]='TUSB320LAIRWBR'+unit[1][len('TUSB320I'):]
for prop in children(symbol,'property'):
    if prop[1]=='Value':prop[2]='TUSB320LAIRWBR'
    if prop[1]=='Datasheet':prop[2]='https://www.ti.com/lit/ds/symlink/tusb320lai.pdf'
doc.register('Pager:TUSB320LAIRWBR',symbol)
add('U6','Pager:TUSB320LAIRWBR','TUSB320LAIRWBR',(210,75),
    {'1':'USB_CC1','2':'USB_CC2','3':'GND','4':'CC_VBUS_DET','5':None,'6':None,
     '7':'CC_OUT1','8':'CC_OUT2','9':None,'10':'GND','11':'GND','12':'+3V3'},'TUSB320LAIRWBR','Pager:TI_RWB0012A')
for ref,channels,xy in [('D1',('USB_DM','USB_DP'),(70,160)),('D2',('USB_CC1','USB_CC2'),(210,160))]:
    add(ref,'Power_Protection:TPD2E2U06DRL','TPD2E2U06DRLR',xy,
        {'1':None,'2':None,'3':channels[0],'4':'GND','5':channels[1]},'TPD2E2U06DRLR','Pager:TI_DRL0005A',fields_at=(xy[0],140))
R='Device:R';C='Device:C'
for ref,value,xy,nets in [
    ('R50','887k',(320,45),{'1':'VBUS_RAW','2':'CC_VBUS_DET'}),
    ('R51','100k',(320,95),{'1':'+3V3','2':'CC_OUT1'}),
    ('R52','100k',(370,95),{'1':'+3V3','2':'CC_OUT2'}),
]:add(ref,R,value,xy,nets,'PENDING: exact 1% MPN','Resistor_SMD:R_0603_1608Metric')
add('C50',C,'100n',(320,160),{'1':'+3V3','2':'GND'},'PENDING: exact X7R MPN','Capacitor_SMD:C_0603_1608Metric')
doc.block('Pager:TPS22950YBHR',[
    ('A1','ON','input','left'),('B1','VIN','power_in','left'),('C1','GND','power_in','left'),
    ('A2','FLT_N','open_collector','right'),('B2','VOUT','passive','right'),('C2','ILIM','passive','right')],
    'Pager:TI_YBH0006-C02_NSMD')
add('U10','Pager:TPS22950YBHR','TPS22950YBHR',(475,70),
    {'A1':'VBUS_RAW','B1':'VBUS_RAW','C1':'GND','A2':None,'B2':'VBUS','C2':'USB_ILIM'},'TPS22950YBHR')
add('R80',R,'19.1k',(435,150),{'1':'USB_ILIM','2':'GND'},'PENDING: 0.1% exact MPN','Resistor_SMD:R_0603_1608Metric')
add('R81',R,'1.21k',(485,150),{'1':'USB_ILIM','2':'USB_ILIM_HIGH'},'PENDING: 1% exact MPN','Resistor_SMD:R_0603_1608Metric')
add('Q3','Transistor_FET:AO3400A','AO3400A',(540,150),{'1':'CHG_EN2','2':'GND','3':'USB_ILIM_HIGH'},'AO3400A')
add('C80',C,'1u',(435,225),{'1':'VBUS_RAW','2':'GND'},'PENDING: X7R exact MPN','Capacitor_SMD:C_0603_1608Metric')
add('#FLG4','power:PWR_FLAG','PWR_FLAG',(535,225),{'1':'VBUS_RAW'},on_board=False)
doc.note('U10 default ~50 mA; R80 is 0.1%. Do not fit TPS22950C: its 500 mA minimum cannot perform this function.',20,285)
doc.note('CHG_EN2 high adds R81 via Q3, raising U10 to ~1 A; BQ24074 still sets normal input current below 500 mA.',20,292)
doc.note('Suspend sets CHG_EN1/2 high: U10 high range, but BQ24074 input is suspended. Auxiliary loads remain budgeted.',20,299)
doc.note('U10 is six-ball 0.4mm pitch. NSMD option, 0.075mm manufacturer stencil reference; both-factory acceptance pending.',20,306)
doc.note('Verify Q3 leakage effect, limiter/charger interaction, depleted-cell boot and current transitions on the first article.',20,313)
doc.note('Sink only: PORT and EN_N grounded; ADDR floating selects GPIO mode. Internal Rd; no external 5.1k.',20,205)
doc.note('OUT1/OUT2: HH unattached, HL default USB, LH 1.5 A advertised, LL 3 A advertised.',20,212)
doc.note('Firmware must still limit input to the charger setting; CC advertisement is not a 3 A charging command.',20,219)
doc.note('USB data pairs join at J3, then ESD, then MCU-side 22 ohm resistors on the control sheet.',20,226)
doc.note('Place ESD directly at connector with short ground returns; route D+/D- as a 90 ohm pair.',20,233)
doc.note('No PD negotiation. C80 is raw USB bypass; C20 and the temperature circuit are downstream of U10.',20,240)
doc.note('3.3 V powers detector and output pullups together. Verify <=25 ms VDD ramp and depleted-cell startup.',20,247)
doc.note('Exact vendor sourcing, footprints, connector fit and physical USB compliance are not released.',20,254)
doc.write('usb-intent.json')
print(ROOT/'rev-f/electronics/Pager-F-usb.kicad_sch')
