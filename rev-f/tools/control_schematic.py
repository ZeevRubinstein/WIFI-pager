#!/usr/bin/env python3
"""Generate native ESP32, boot, key and service circuits for the single PCB."""
import argparse,copy
from pathlib import Path
from native_schematic import Schematic,effect,f,A,children
from component_footprints import write_component_footprints
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--symbols',required=True,type=Path);args=p.parse_args()
write_component_footprints(args.symbols.parent/'footprints',ROOT/'rev-f/electronics')
doc=Schematic(args.symbols,ROOT/'rev-f/electronics','Pager-F-control','Wi-Fi pager Rev F - ESP32 and controls')
add=doc.add
nets={str(i):None for i in range(1,66)}
for i in [1,2,42,43,*range(46,66)]:nets[str(i)]='GND'
nets.update({'3':'+3V3','4':'BOOT_N','5':'BAT_ADC','6':'VBUS_ADC',
 '9':'LCD_BL','10':'MOTOR_EN','11':'CHARGING_N','12':'POWER_GOOD_N','13':'LCD_CS','14':'LCD_DC','15':'LCD_RST',
 '16':'CHG_EN1','17':'CHG_EN2','19':'KEY_BACK','20':'KEY_OK','21':'KEY_NEXT','22':'KEY_PREV',
 '23':'USB_DM_MCU','24':'USB_DP_MCU','31':'LCD_MOSI','32':'LCD_SCK',
 '33':'CC_OUT1','34':'CC_OUT2','39':'UART_TX','40':'UART_RX','41':'STRAP_IO45','44':'STRAP_IO46','45':'EN'})
add('U1','RF_Module:ESP32-S3-MINI-1','ESP32-S3-MINI-1-N8',(85,85),nets,'ESP32-S3-MINI-1-N8','Pager:ESP32-S3-MINI-1_ManufacturerLand')
R='Device:R';C='Device:C';rfp='Resistor_SMD:R_0603_1608Metric';cfp='Capacitor_SMD:C_0603_1608Metric'
# Panasonic's land pattern has two case/ground lands in addition to A/A' and
# B/B'. KiCad calls the case lands pad 0; include them explicitly in the symbol.
key_symbol=copy.deepcopy(doc.symbol('Switch:SW_Push'));key_symbol[1]='EVQPLHA15'
for unit in children(key_symbol,'symbol'):unit[1]='EVQPLHA15'+unit[1][len('SW_Push'):]
children(key_symbol,'symbol')[-1].append(f('pin',A('passive'),A('line'),f('at',0,-7.62,90),f('length',2.54),f('name','CASE',effect(1)),f('number','0',effect(1))))
doc.register('Pager:EVQPLHA15',key_symbol)
for ref,value,xy,a,b in [
 ('R1','10k',(155,45),'+3V3','EN'),('R2','10k',(205,45),'+3V3','BOOT_N'),
 ('R3','100k',(255,45),'STRAP_IO45','GND'),('R4','100k',(305,45),'STRAP_IO46','GND'),
 ('R5','1M',(155,130),'VBAT','BAT_ADC'),('R6','330k',(205,130),'BAT_ADC','GND'),
 ('R7','1M',(255,130),'VBUS_RAW','VBUS_ADC'),('R8','330k',(305,130),'VBUS_ADC','GND'),
 ('R10','22',(255,90),'USB_DM','USB_DM_MCU'),('R11','22',(305,90),'USB_DP','USB_DP_MCU'),
 ]:add(ref,R,value,xy,{'1':a,'2':b},'PENDING: exact 1% MPN',rfp)
for ref,value,xy,a in [
 ('C1','1u',(155,90),'EN'),('C2','10u',(40,165),'+3V3'),('C3','100n',(85,165),'+3V3'),
 ('C4','100n',(155,175),'BAT_ADC'),('C5','100n',(255,175),'VBUS_ADC'),
 ]:add(ref,C,value,xy,{'1':a,'2':'GND'},'PENDING: exact X7R MPN', 'Capacitor_SMD:C_0805_2012Metric' if value=='10u' else cfp)
for ref,signal,xy,value in [('SW5','BOOT_N',(205,90),'BOOT'),('SW6','EN',(205,175),'RESET')]:
 add(ref,'Pager:EVQPLHA15',value,xy,{'1':signal,'2':'GND','0':'GND'},'EVQPLHA15','Button_Switch_SMD:SW_SPST_Panasonic_EVQPL_3PL_5PL_PT_A15')
for i,(name,x) in enumerate([('PREV',45),('NEXT',135),('OK',225),('BACK',315)],1):
 signal='KEY_'+name
 add('K'+str(i),'Pager:EVQPLHA15',name,(x,240),{'1':signal,'2':'GND','0':'GND'},'EVQPLHA15','Button_Switch_SMD:SW_SPST_Panasonic_EVQPL_3PL_5PL_PT_A15')
 add('RK'+str(i),R,'10k',(x,205),{'1':'+3V3','2':signal},'PENDING: 1% exact MPN',rfp)
 add('CK'+str(i),C,'10n',(x+35,240),{'1':signal,'2':'GND'},'PENDING: X7R exact MPN',cfp)
# Test points are physical pads, not extra user-visible connectors.
for ref,signal,xy in [('TP1','UART_TX',(355,35)),('TP2','UART_RX',(380,35)),('TP3','EN',(355,75)),('TP4','BOOT_N',(380,75)),('TP5','GND',(355,130)),('TP6','+3V3',(380,130))]:
 add(ref,'Connector:TestPoint',signal,xy,{'1':signal},'PCB copper test pad','TestPoint:TestPoint_Pad_D1.0mm')
doc.note('N8 module only: no PSRAM. GPIO35/36 are used for LCD MOSI/SCK; check exact module suffix.',20,17)
doc.note('Native USB: GPIO19 = D- and GPIO20 = D+. External ESD/connector/source detector are on USB sheet.',20,265)
doc.note('GPIO48 is pad 30 and is intentionally NC. Ground pads are 1,2,42,43,46-65.',20,272)
doc.note('Four RTC-capable keys, active low; external 10k pullups. Back/GPIO15 remains the deep-sleep wake key.',20,279)
doc.write('control-intent.json')
print(ROOT/'rev-f/electronics/Pager-F-control.kicad_sch')
