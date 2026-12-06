#!/usr/bin/env python3
"""Generate Rev F display power/translation/backlight and haptic driver."""
import argparse
from pathlib import Path
from native_schematic import Schematic,children,child
from sexpr import Atom as A
from display_footprints import write_display_footprints
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--symbols',required=True,type=Path);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
write_display_footprints(a.footprints,ROOT/'rev-f/electronics')
doc=Schematic(a.symbols,ROOT/'rev-f/electronics','Pager-F-display','Wi-Fi pager Rev F - display and vibration',paper='A3')
add=doc.add
# Exact panel interface, independent of the generic connector symbol numbering.
names=['LEDA','LEDK1','LEDK2','LEDK3','LEDK4','IM0','IM1','IM2','IM3','RESET','VSYNC','HSYNC','DOTCLK','DE']
names += ['DB'+str(i) for i in range(17,-1,-1)]
names += ['SDO','SDI','RD','WRX_DC','DCX_SCL','CSX','TE','VDDI','VDDI','VCI','GND','TOUCH_XR','TOUCH_YD','TOUCH_XL','TOUCH_YU','GND','GND','GND']
doc.block('Pager:LCD_50_BOTTOM',[(str(51-i),'LCD'+str(i)+'_'+n,'passive','left') for i,n in enumerate(names,1)]+[('MP','HOLD_DOWN','passive','right')], 'Pager:Hirose_FH12-50S-0.5SH_BottomContact')
panel={str(i):'GND' for i in range(1,51)}
panel.update({'1':'LCD_LEDA',**{str(i+1):'LCD_K'+str(i) for i in range(1,5)},
    '7':'LCD_2V8','8':'LCD_2V8','9':'LCD_2V8','10':'PANEL_RST','33':None,'34':'PANEL_MOSI','35':'LCD_2V8',
    '36':'PANEL_DC','37':'PANEL_SCK','38':'PANEL_CS','39':None,'40':'LCD_2V8','41':'LCD_2V8','42':'LCD_2V8',
    '44':None,'45':None,'46':None,'47':None,'MP':'GND'})
# Panel numbers are NOT connector pad numbers. A single 180-degree fold
# keeps the lateral conductor order but reverses the insertion direction.
connector={str(51-int(pin)) if pin.isdigit() else pin:net for pin,net in panel.items()}
add('J4','Pager:LCD_50_BOTTOM','FH12-50S-0.5SH(55)',(65,110),connector,'FH12-50S-0.5SH(55)',fields_at=(32,28))
doc.block('Pager:TLV75728PDBVR',[(1,'IN','power_in','left'),(3,'EN','input','left'),(2,'GND','power_in','left'),(5,'OUT','power_out','right'),(4,'NC','no_connect','right')], 'Package_TO_SOT_SMD:SOT-23-5')
add('U7','Pager:TLV75728PDBVR','TLV75728PDBVR',(165,42),{'1':'+3V3','2':'GND','3':'+3V3','4':None,'5':'LCD_2V8'},'TLV75728PDBVR')
buffer=[(1,'OE1_N','input','left'),(2,'1A1','input','left'),(4,'1A2','input','left'),(6,'1A3','input','left'),(8,'1A4','input','left'),(19,'OE2_N','input','left'),(11,'2A1','input','left'),(13,'2A2','input','left'),(15,'2A3','input','left'),(17,'2A4','input','left'),(10,'GND','power_in','left'),
    (20,'VCC','power_in','right'),(18,'1Y1','output','right'),(16,'1Y2','output','right'),(14,'1Y3','output','right'),(12,'1Y4','output','right'),(9,'2Y1','output','right'),(7,'2Y2','output','right'),(5,'2Y3','output','right'),(3,'2Y4','output','right')]
doc.block('Pager:SN74LVC244APWR',buffer,'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm')
add('U8','Pager:SN74LVC244APWR','SN74LVC244APWR',(165,108),
    {'1':'GND','2':'LCD_SCK','3':None,'4':'LCD_MOSI','5':None,'6':'LCD_CS','7':None,'8':'LCD_DC','9':'PANEL_RST','10':'GND',
     '11':'LCD_RST','12':'PANEL_DC','13':'GND','14':'PANEL_CS','15':'GND','16':'PANEL_MOSI','17':'GND','18':'PANEL_SCK','19':'GND','20':'LCD_2V8'},'SN74LVC244APWR')
driver=[(13,'VIN','power_in','left'),(14,'GND','power_in','left'),(7,'PGND','power_in','left'),(17,'EP','power_in','left'),(15,'EN1','input','left'),(16,'EN2','input','left'),(1,'ISET','passive','left'),
    (8,'VOUT','power_out','right'),(6,'D1','passive','right'),(5,'D2','passive','right'),(4,'D3','passive','right'),(3,'D4','passive','right'),(2,'D5','passive','right'),(10,'C1+','passive','right'),(11,'C1-','passive','right'),(9,'C2+','passive','right'),(12,'C2-','passive','right')]
doc.block('Pager:TPS60230RGTR',driver,'Package_DFN_QFN:QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm')
add('U9','Pager:TPS60230RGTR','TPS60230RGTR',(300,60),
    {'1':'BL_ISET','2':None,'3':'LCD_K4','4':'LCD_K3','5':'LCD_K2','6':'LCD_K1','7':'GND','8':'LCD_LEDA',
     '9':'BL_C2P','10':'BL_C1P','11':'BL_C1N','12':'BL_C2N','13':'+3V3','14':'GND','15':'LCD_BL','16':'LCD_BL','17':'GND'},'TPS60230RGTR')
R='Device:R';C='Device:C'
res=[('R60','10.5k',(270,109),'BL_ISET','GND'),('R61','100k',(320,109),'LCD_BL','GND'),
     ('R62','100k',(124,161),'LCD_SCK','GND'),('R63','100k',(173,161),'LCD_MOSI','GND'),
     ('R64','100k',(222,161),'+3V3','LCD_CS'),('R65','100k',(271,161),'LCD_DC','GND'),('R66','100k',(320,161),'LCD_RST','GND'),
     ('R70','100',(124,218),'MOTOR_EN','MOTOR_GATE'),('R71','100k',(173,218),'MOTOR_GATE','GND')]
for ref,val,xy,one,two in res:add(ref,R,val,xy,{'1':one,'2':two},'PENDING: exact 1% MPN','Resistor_SMD:R_0603_1608Metric')
caps=[('C60','1u',(124,63),'+3V3','GND'),('C61','1u',(220,42),'LCD_2V8','GND'),('C62','100n',(220,75),'LCD_2V8','GND'),
      ('C63','100n',(220,109),'LCD_2V8','GND'),('C64','2.2u',(373,109),'+3V3','GND'),('C65','1u',(373,144),'LCD_LEDA','GND'),
      ('C66','470n',(373,42),'BL_C1P','BL_C1N'),('C67','470n',(373,75),'BL_C2P','BL_C2N'),
      ('C70','100n',(373,218),'+3V3','MOTOR_N'),('C71','10u',(320,218),'+3V3','GND')]
for ref,val,xy,one,two in caps:add(ref,C,val,xy,{'1':one,'2':two},'PENDING: exact X7R >=10V MPN / effective capacitance','Capacitor_SMD:C_0805_2012Metric')
add('Q2','Transistor_FET:AO3400A','AO3400A',(222,218),{'1':'MOTOR_GATE','2':'GND','3':'MOTOR_N'},'AO3400A',fields_at=(232,209))
add('D3','Device:D_Schottky','SS14',(270,199),{'1':'+3V3','2':'MOTOR_N'},'PENDING: exact 1A Schottky MPN','Diode_SMD:D_SMA',fields_at=(271,187))
add('M1','Motor:Motor_DC','Z4TH3B0791626',(270,232),{'1':'+3V3','2':'MOTOR_N'},'Z4TH3B0791626','Pager:KOTL_Z4TH3B0791626_SpringContacts',fields_at=(285,237))
# Compression-contact motor is a separate final-assembly item, not reflow fit.
motor=next(s for s in children(doc.root,'symbol') if any(p[1:3]==['Reference','M1'] for p in children(s,'property')))
child(motor,'dnp')[1]=A('yes')
motor.append(doc.prop('Assembly','DNP at PCBA; final case-retained spring-contact installation only',270,232,True))
doc.parts[-1]['assembly']='DNP at PCBA; final mechanical installation';doc.parts[-1]['dnp']=True
doc.note('ER-TFT024IPS-3 no touch, provisional. IM3..0=1110; all unused parallel/RGB inputs fixed; SDO/TE open.',18,184)
doc.note('2.8 V logic and five translated MCU outputs. LDO regulation/loads and SPI timing need bench validation.',18,191)
doc.note('D1 feedback channel MUST have LED attached. Four sinks; 10.5k sets about 59 mA total nominal.',18,252)
doc.note('Motor uses spring contacts, not reflow solder. DNP in PCBA; case retention and rotating clearance pending.',18,259)
doc.note('FH12 BOTTOM contact: panel pin n mates J4 pad 51-n. Fold/section in mechanical; sample fit still required.',18,266)
doc.note('Exact passives/diode, power transients, footprints, both-vendor acceptance and physical tests remain open.',18,273)
doc.write('display-intent.json')
print(ROOT/'rev-f/electronics/Pager-F-display.kicad_sch')
