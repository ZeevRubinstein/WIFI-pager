#!/usr/bin/env python3
"""Generate the editable Rev F power circuit; draft until release gates pass."""
import argparse
from pathlib import Path
from native_schematic import Schematic
from component_footprints import write_component_footprints
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--symbols',required=True,type=Path);args=p.parse_args()
out=ROOT/'rev-f/electronics'
write_component_footprints(args.symbols.parent/'footprints',out)
doc=Schematic(args.symbols,out,'Pager-F-power','Wi-Fi pager Rev F - power and battery protection','A2')
add=doc.add
add('U2','Battery_Management:BQ24074RGT','BQ24074RGTR',(80,80),
    {'1':'BAT_TS','2':'VBAT','3':'VBAT','4':'CHG_CE_N','5':'CHG_EN2','6':'CHG_EN1','7':'POWER_GOOD_N','8':'GND',
     '9':'CHARGING_N','10':'VSYS','11':'VSYS','12':'CHG_ILIM','13':'VBUS','14':'CHG_TIMER','15':None,'16':'CHG_ISET','17':'GND'},'BQ24074RGTR')
add('U3','Regulator_Switching:TPS63000','TPS63000DRCR',(260,80),
    {'1':'+3V3','2':'SW2','3':'GND','4':'SW1','5':'VSYS','6':'VSYS','7':'GND','8':'VSYS_ANA','9':'GND','10':'REG_FB','11':'GND'},'TPS63000DRCR')
doc.block('Pager:JST_PH_2',[(1,'BAT_PLUS','passive','left'),(2,'BAT_MINUS','passive','left'),('MP','HOLD_DOWN','passive','right')], 'Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal')
doc.block('Pager:JST_SH_2',[(1,'THERMISTOR','passive','left'),(2,'RETURN','passive','left'),('MP','HOLD_DOWN','passive','right')], 'Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal')
add('J1','Pager:JST_PH_2','Protected 1S cell',(35,35),{'1':'VBAT','2':'GND','MP':'GND'},'S2B-PH-SM4-TB(LF)(SN)',fields_at=(25,25))
add('J2','Pager:JST_SH_2','Cell-contact 103AT NTC',(105,35),{'1':'BAT_TS','2':'GND','MP':'GND'},'SM02B-SRSS-TB(LF)(SN)',fields_at=(95,25))
add('J90','Connector_Generic:Conn_01x02','USB sheet interface',(155,35),{'1':'VBUS','2':'GND'},on_board=False)
add('J91','Connector_Generic:Conn_01x02','MCU/LCD interface',(225,35),{'1':'+3V3','2':'GND'},on_board=False)
R='Device:R'; C='Device:C'
rfp='Resistor_SMD:R_0603_1608Metric'; cfp='Capacitor_SMD:C_0805_2012Metric'
for ref,value,xy,nets in [
 ('R20','3.65k',(35,140),{'1':'CHG_ISET','2':'GND'}),
 ('R21','3.65k',(85,140),{'1':'CHG_ILIM','2':'GND'}),
 ('R22','68k',(135,140),{'1':'CHG_TIMER','2':'GND'}),
 ('R23','100k',(35,185),{'1':'+3V3','2':'POWER_GOOD_N'}),
 ('R24','100k',(85,185),{'1':'+3V3','2':'CHARGING_N'}),
 ('R25','100k',(135,185),{'1':'CHG_EN1','2':'GND'}),
 ('R26','100k',(175,185),{'1':'CHG_EN2','2':'GND'}),
 ('R30','100',(215,140),{'1':'VSYS','2':'VSYS_ANA'}),
 ('R31','56k',(265,140),{'1':'+3V3','2':'REG_FB'}),
 ('R32','10k',(315,140),{'1':'REG_FB','2':'GND'}),
 ]: add(ref,R,value,xy,nets,'PENDING: 1% exact MPN',rfp)
for ref,value,xy,nets in [
 ('C20','4.7u',(35,230),{'1':'VBUS','2':'GND'}),
 ('C21','22u',(85,230),{'1':'VBAT','2':'GND'}),
 ('C22','22u',(135,230),{'1':'VSYS','2':'GND'}),
 ('C30','22u',(215,185),{'1':'VSYS','2':'GND'}),
 ('C31','100n',(265,185),{'1':'VSYS_ANA','2':'GND'}),
 ('C32','10u',(315,185),{'1':'+3V3','2':'GND'}),
 ('C33','10u',(365,185),{'1':'+3V3','2':'GND'}),
 ('C34','39p',(365,140),{'1':'+3V3','2':'REG_FB'}),
 ]: add(ref,C,value,xy,nets,'PENDING: effective capacitance / exact MPN',cfp)
add('L1','Device:L','2.2uH',(335,75),{'1':'SW1','2':'SW2'},'XFL4020-222MEC','Pager:Coilcraft_XFL4020_4x4mm')
for index,(net,xy) in enumerate([('VBUS',(190,230)),('GND',(280,230)),('VSYS_ANA',(325,230))],1):
    add('#FLG'+str(index),'power:PWR_FLAG','PWR_FLAG',xy,{'1':net},on_board=False)
doc.block('Pager:TLV7042DDFR',[
 ('3','INA+','input','left'),('2','INA-','input','left'),('5','INB+','input','left'),('6','INB-','input','left'),
 ('8','VCC','power_in','right'),('1','OUTA','open_collector','right'),('7','OUTB','open_collector','right'),('4','VEE','power_in','right')],
 'Package_TO_SOT_SMD:SOT-23-8')
add('U4','Pager:TLV7042DDFR','TLV7042DDFR',(475,70),
 {'1':'TEMP_OK','2':'TEMP_HOT_REF','3':'BAT_TS','4':'GND','5':'TEMP_COLD_REF','6':'BAT_TS','7':'TEMP_OK','8':'VBUS'},'TLV7042DDFR')
add('U5','Reference_Voltage:LM4040DBZ-2.5','LM4040C25IDBZR',(455,150),
 {'1':'TEMP_VREF2V5','2':'GND','3':None},'LM4040C25IDBZR')
add('Q1','Transistor_FET:AO3400A','AO3400A',(530,150),
 {'1':'TEMP_OK','2':'GND','3':'CHG_CE_N'},'AO3400A')
for ref,value,xy,nets in [
 ('R40','3.9k',(420,225),{'1':'VBUS','2':'TEMP_VREF2V5'}),
 ('R41','82k',(420,285),{'1':'TEMP_VREF2V5','2':'TEMP_HOT_REF'}),
 ('R42','18k',(470,285),{'1':'TEMP_HOT_REF','2':'GND'}),
 ('R43','33k',(520,285),{'1':'TEMP_VREF2V5','2':'TEMP_COLD_REF'}),
 ('R44','68k',(555,285),{'1':'TEMP_COLD_REF','2':'GND'}),
 ('R47','100k',(470,225),{'1':'VBUS','2':'TEMP_OK'}),
 ('R48','100k',(520,225),{'1':'VBUS','2':'CHG_CE_N'}),
 ('R49','1M',(555,225),{'1':'TEMP_OK','2':'GND'}),
 ]:add(ref,R,value,xy,nets,'PENDING: 1% exact MPN',rfp)
for ref,value,xy,nets in [
 ('C40','100n',(420,345),{'1':'VBUS','2':'GND'}),
 ('C41','100n',(470,345),{'1':'TEMP_VREF2V5','2':'GND'}),
 ('C42','100n',(520,345),{'1':'TEMP_OK','2':'GND'}),
 ]:add(ref,C,value,xy,nets,'PENDING: X7R exact MPN',cfp)
doc.note('USB: EN1/EN2 pulldowns select USB100 during reset. MCU/source detector integration required.',20,17)
doc.note('Charge: ~244 mA nominal. 68k timer. Battery and probe assembly still need qualification.',20,110)
doc.note('J1 PH 2mm: pad1 battery+, pad2 ground; verify pack polarity. J2 SH 1mm is a separate thermistor harness.',20,120)
doc.note('Buck-boost: 3.3 V nominal, power-save enabled; exact L/C and transients pending.',200,117)
doc.note('Temperature: hardware window pulls TEMP_OK low on hot/cold fault; Q1 then disables charging.',20,285)
doc.note('Native BQ24074 TS remains connected to the actual cell-contact NTC. No fixed-resistor bypass.',20,292)
doc.note('Reference, comparator tolerances, probe R-T table, startup and thermal contact must be verified.',20,299)
doc.note('This power sheet is part of one PCB. USB/control/display and mechanical integration are not released.',20,360)
doc.write('power-intent.json')
print(out/'Pager-F-power.kicad_sch')
