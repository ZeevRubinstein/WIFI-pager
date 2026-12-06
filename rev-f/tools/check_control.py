#!/usr/bin/env python3
"""Check physical ESP32 pads, firmware GPIOs and cross-sheet power/controls."""
import argparse,copy,hashlib,json,os,re,subprocess
from pathlib import Path
import xml.etree.ElementTree as ET
from check_power import connectivity,structural_checks,number,swap_connections
from check_usb import check as usb_check
from check_display import check as display_check
from sexpr import parse,children,child
ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
# Independently transcribed: ESP32-S3-MINI v1.7, table 3-1, pp.11-12.
GPIO_TO_PAD={i:i+4 for i in range(22)}
GPIO_TO_PAD.update({26:26,47:27,33:28,34:29,48:30,35:31,36:32,37:33,38:34,
 39:35,40:36,41:37,42:38,43:39,44:40,45:41,46:44})
GROUND={1,2,42,43,*range(46,66)}
GPIO_NET={0:'BOOT_N',1:'BAT_ADC',2:'VBUS_ADC',5:'LCD_BL',6:'MOTOR_EN',7:'CHARGING_N',8:'POWER_GOOD_N',
 9:'LCD_CS',10:'LCD_DC',11:'LCD_RST',12:'CHG_EN1',13:'CHG_EN2',15:'KEY_BACK',16:'KEY_OK',17:'KEY_NEXT',18:'KEY_PREV',
 19:'USB_DM_MCU',20:'USB_DP_MCU',35:'LCD_MOSI',36:'LCD_SCK',37:'CC_OUT1',38:'CC_OUT2',43:'UART_TX',44:'UART_RX',45:'STRAP_IO45',46:'STRAP_IO46'}
OPEN_INTERFACES=set()

def check(root):
 n=connectivity(root)
 assert {int(p) for r,p in n if r=='U1'}==set(range(1,66)), 'MCU pad set differs from 65-pad datasheet'
 for pad in GROUND:
  assert n['U1',str(pad)][0]=='GND' and n['U1',str(pad)][1]['pinfunction']=='GND',('ground pad',pad)
 assert n['U1','3'][0]=='+3V3' and n['U1','3'][1]['pinfunction']=='3V3'
 assert n['U1','45'][0]=='EN' and n['U1','45'][1]['pinfunction']=='EN'
 for gpio,pad in GPIO_TO_PAD.items():
  net,attrs=n['U1',str(pad)]
  function={19:'USB_D-',20:'USB_D+',43:'TXD0',44:'RXD0'}.get(gpio,'IO'+str(gpio))
  assert attrs['pinfunction']==function,('GPIO/pad function',gpio,pad,attrs)
  if gpio in GPIO_NET:assert net==GPIO_NET[gpio],('GPIO connection',gpio,pad,net)
  else:assert attrs['pintype'].endswith('+no_connect'),('Unused GPIO must be NC',gpio,pad,net)
 pairs={
  'R1':('+3V3','EN'),'R2':('+3V3','BOOT_N'),'R3':('STRAP_IO45','GND'),'R4':('STRAP_IO46','GND'),
  'R5':('VBAT','BAT_ADC'),'R6':('BAT_ADC','GND'),'R7':('VBUS_RAW','VBUS_ADC'),'R8':('VBUS_ADC','GND'),
  'R10':('USB_DM','USB_DM_MCU'),'R11':('USB_DP','USB_DP_MCU'),
  'C1':('EN','GND'),'C2':('+3V3','GND'),'C3':('+3V3','GND'),'C4':('BAT_ADC','GND'),'C5':('VBUS_ADC','GND'),
  'SW5':('BOOT_N','GND'),'SW6':('EN','GND'),
 }
 for i,name in enumerate(['PREV','NEXT','OK','BACK'],1):
  signal='KEY_'+name;pairs['K'+str(i)]=(signal,'GND');pairs['RK'+str(i)]=('+3V3',signal);pairs['CK'+str(i)]=(signal,'GND')
 for ref,pins in pairs.items():
  assert tuple(n[ref,str(i)][0] for i in [1,2])==pins,(ref,'connection')
 for ref in ['K1','K2','K3','K4','SW5','SW6']:assert n[ref,'0'][0]=='GND',(ref,'case pads must be grounded')
 for ref,net in [('TP1','UART_TX'),('TP2','UART_RX'),('TP3','EN'),('TP4','BOOT_N'),('TP5','GND'),('TP6','+3V3')]:assert n[ref,'1'][0]==net
 values={c.get('ref'):c.findtext('value') for c in root.findall('./components/comp')}
 assert number(values['R1'])==1e4 and number(values['C1'])==1e-6
 assert number(values['R2'])==1e4
 for ref in ['R3','R4']:assert number(values[ref])==1e5
 for ref in ['R10','R11']:assert number(values[ref])==22
 for i in range(1,5):assert number(values['RK'+str(i)])==1e4 and number(values['CK'+str(i)])==10e-9
 # Both checks inspect the integrated export, proving these paths cross sheets.
 structural_checks(root)
 assert n['U1','3'][0]==n['U3','1'][0]
 assert n['U1','16'][0]==n['U2','6'][0] and n['U1','17'][0]==n['U2','5'][0]
 assert n['U1','11'][0]==n['U2','9'][0] and n['U1','12'][0]==n['U2','7'][0]
 usb_check(root)
 display_check(root)
 return values

def firmware_check(root):
 text=(ROOT/'firmware/src/board.h').read_text()
 pins={name:int(value) for name,value in re.findall(r'\b(\w+)\s*=\s*(\d+)',text)}
 expected={'Clock':36,'Mosi':35,'ChipSelect':9,'DataCommand':10,'Reset':11,'Backlight':5,'Motor':6,
  'ChargeEn1':12,'ChargeEn2':13,'Charging':7,'PowerGood':8,'CcOut1':37,'CcOut2':38,'BatteryAdc':1,'VbusAdc':2}
 assert all(pins.get(k)==v for k,v in expected.items()),('firmware pins changed',pins)
 keys=[int(v.strip()) for v in re.search(r'Keys\[\]\s*=\s*\{([^}]+)\}',text)[1].split(',')]
 assert keys==[18,17,16,15]
 return {'existing_GPIO_assignments':expected,'keys_PREV_NEXT_OK_BACK':keys,
  'scope':'Display, key, motor, charger, source detection and ADC assignments match the integrated physical-pad netlist. USB policy has separate host/build checks; electrical timing/current still requires hardware.'}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kicad-cli',required=True,type=Path);p.add_argument('--config',required=True,type=Path);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
 env=dict(os.environ,KICAD_CONFIG_HOME=str(a.config))
 cmds=[['sch','export','netlist','--format','kicadxml','-o',str(EDA/'integrated.net.xml'),str(EDA/'Pager-F.kicad_sch')],
  ['sch','erc','--format','json','--severity-all','-o',str(EDA/'integrated-erc.json'),str(EDA/'Pager-F.kicad_sch')]]
 for c in cmds:
  r=subprocess.run([str(a.kicad_cli),*c],env=env,capture_output=True,text=True,timeout=45)
  if r.returncode:raise RuntimeError(r.stdout+r.stderr[-1500:])
 root=ET.parse(EDA/'integrated.net.xml').getroot();values=check(root);fw=firmware_check(root)
 erc=json.loads((EDA/'integrated-erc.json').read_text());violations=[v for s in erc['sheets'] for v in s['violations']]
 assert all(v['type']=='global_label_dangling' and v['severity']=='warning' for v in violations), 'Unexpected ERC finding'
 missing={re.search(r"Global Label '([^']+)'",v['items'][0]['description'])[1] for v in violations}
 assert missing==OPEN_INTERFACES,('Expected unfinished interfaces changed',missing)
 faults=[]
 for label,pad,other in [('EN/GND swapped',45,1),('USB D+/D- swap',23,24),('GPIO48 mistaken for ground',30,48),('BACK/PREV keys swapped',19,22)]:
  bad=copy.deepcopy(root);swap_connections(bad,'U1',str(pad),str(other))
  try:check(bad)
  except AssertionError:faults.append(label)
  else:raise AssertionError('Fault not caught: '+label)
 bad=copy.deepcopy(root);en=bad.find('./nets/net[@name="EN"]');gnd=bad.find('./nets/net[@name="GND"]')
 gnd.extend(list(en));bad.find('./nets').remove(en)
 try:check(bad)
 except AssertionError:faults.append('EN net shorted to GND')
 else:raise AssertionError('EN-to-ground short escaped detection')
 footprints=[]
 for c in root.findall('./components/comp'):
  ref=c.get('ref');name=c.findtext('footprint')
  if ref not in {'U1','SW5','SW6','K1','K2','K3','K4'}:continue
  lib,fp=name.split(':');path=(EDA/'footprints' if lib=='Pager' else a.footprints)/(lib+'.pretty')/(fp+'.kicad_mod')
  pads={n[1] for n in children(parse(path.read_text()),'pad') if n[1]}
  wanted={pin for r,pin in connectivity(root) if r==ref}
  assert pads==wanted,(ref,'symbol/footprint pad-set mismatch',pads,wanted)
  if ref!='U1':
   actual={(pad[1],*map(float,child(pad,'at')[1:3]),*map(float,child(pad,'size')[1:3])) for pad in children(parse(path.read_text()),'pad')}
   # Panasonic ANCTB121E, page 2, No.2 recommended land pattern, mm.
   expected={('0',-2.525,0,.45,1),('0',2.525,0,.45,1),('1',-1.85,-2.2,.6,1),('1',-1.85,2.2,.6,1),('2',1.85,-2.2,.6,1),('2',1.85,2.2,.6,1)}
   assert actual==expected,(ref,'switch landing pattern mismatch')
  footprints.append({'ref':ref,'library_footprint':name,'unique_pads':len(pads),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
   'scope':'MCU: pad-number membership here; separate component-footprints-check.json compares all 73 copper lands and body/antenna drawing. RF/process validation remains open.' if ref=='U1' else 'Six copper lands and pad mapping match Panasonic ANCTB121E p.2 No.2 reference drawing; height/actuation/assembly must be checked physically.'})
 inputs=[ROOT/'firmware/src/board.h',ROOT/'references/shortlist/ESP32-S3-MINI.pdf',ROOT/'references/shortlist/Panasonic-EVQPL.pdf',Path(__file__),ROOT/'rev-f/tools/check_power.py',ROOT/'rev-f/tools/check_usb.py',ROOT/'rev-f/tools/native_schematic.py',ROOT/'rev-f/tools/control_schematic.py',ROOT/'rev-f/tools/compose_schematic.py',EDA/'Pager-F.kicad_sch',EDA/'integrated.net.xml',EDA/'integrated-erc.json',*sorted((EDA/'sheets').glob('*.kicad_sch'))]
 inputs.extend([ROOT/'rev-f/tools/check_display.py',ROOT/'rev-f/tools/display_schematic.py'])
 inputs.append(ROOT/'rev-f/assembly/passive-selections.json')
 report={'status':'integrated_circuit_checks_pass_release_blocked','release_ready':False,'checked_at':erc['date'],'kicad_version':erc['kicad_version'],
  'MCU_physical_pins_checked':65,'firmware':fw,'fault_injections_detected':faults,
  'connected_cross_sheet_paths':['3.3V supply','CHG_EN1','CHG_EN2','CHARGING_N','POWER_GOOD_N','common ground','USB D+/D-','CC source-current outputs','USB VBUS to charger IN','five translated LCD signals','backlight enable and four LED sinks','motor enable and protected low-side driver'],
  'ERC_errors':0,'ERC_warnings':len(violations),'unfinished_interface_nets':sorted(missing),'footprint_pad_membership':footprints,
  'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
  'remaining':['LCD/motor exact components and mechanical qualification','Complete USB port-current budget and physical source-control/transient verification','Exact remaining footprint dimensions and factory sourcing','PCB routing and mechanics','Physical power/RF/USB/keys/temperature/display/motor validation']}
 (EDA/'control-check.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({k:report[k] for k in ['status','MCU_physical_pins_checked','ERC_errors','ERC_warnings','fault_injections_detected','release_ready']},indent=2))

if __name__=='__main__':main()
