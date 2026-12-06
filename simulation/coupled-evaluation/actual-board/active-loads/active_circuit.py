"""Actual PCB nets with explicit active peripheral model boundaries.

U4 remains the previously qualified TI port. U7 uses the separately audited TI
dropout correction. Other ICs retain bounded behavioral models, not silicon
qualification. No internal voltage source supplies the MCU, LCD or motor rail.
"""
import pathlib,sys
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'usb-removal'))
from power_cycle import PowerCycleCircuit
from circuit import pins,node,VALUES,PINS

class ActiveCircuit(PowerCycleCircuit):
 def __init__(self,step_us=50,motor_mh=1,method='gear'):
  super().__init__(step_us=step_us,load=.1)
  d=self.deck.replace(str(HERE.parent/'models/functional.lib'),str(HERE/'models/active.lib'))
  # Unused U10 vendor include has helper names that collide with U7's library.
  # U10 instance is explicitly the pre-existing FUNCTIONAL model, as before.
  d='\n'.join(l for l in d.splitlines() if 'include' not in l or 'TPS22950.lib' not in l)
  d=d.replace('.end','')
  lines=[f'.include "{HERE}/models/TLV75728P_TRANS-port.lib"']
  self.added_passives=['C'+str(i) for i in range(60,68)]+['R'+str(i) for i in range(60,67)]+['R70','R71','C70','C71','C1','C2','C3','R1','R2','R3','R4']+['RK'+str(i) for i in range(1,5)]+['CK'+str(i) for i in range(1,5)]
  for ref in self.added_passives:
   lines.append(f'{ref} {pins(ref,[1,2])} {VALUES[ref].replace("M","meg")}')
  lines += [f'XU7 {pins("U7",[3,2,1,5,4])} TLV75728P_TRANS',
            f'XU9 {pins("U9",range(1,18))} TPS60230_AVERAGE',
            f'XQ2 {pins("Q2",[1,2,3])} AO3400A_SWITCH',
            f'D3 {pins("D3",[2,1])} SS14_BOUND',
            '.model SS14_BOUND D(Is=20u N=1.2 Rs=.1 Cjo=100p)',
            f'Rmotor {node(PINS["M1"]["1"])} motor_l 28',
            f'Lmotor motor_l {node(PINS["M1"]["2"])} {motor_mh}m',
            # Stalled motor envelope: no invented back-EMF or inertia.
            f'Rlcd {node("LCD_2V8")} 0 140',
            f'Rbuffer {node("LCD_2V8")} 0 280000']
  for ch in range(1,5):
   # Piecewise white LED: 3.2V at 20mA; 5ohm slope is an assumption.
   lines.append(f'Bled{ch} {node("LCD_LEDA")} {node("LCD_K"+str(ch))} I={{MAX(0,(V({node("LCD_LEDA")},{node("LCD_K"+str(ch))})-3.1)/5)}}')
  for i,(a,y,oe) in enumerate([(2,18,1),(4,16,1),(6,14,1),(8,12,1),(11,9,19),(13,7,19),(15,5,19),(17,3,19)]):
   lines.append(f'XU8_{i} {pins("U8",[a,y,oe,20,10])} LVC244_STATIC')
  self.drivers={5:'LCD_BL',6:'MOTOR_EN',9:'LCD_CS',10:'LCD_DC',11:'LCD_RST',35:'LCD_MOSI',36:'LCD_SCK'}
  for pin,net in self.drivers.items():
   lines.extend([f'Vgpio{pin} drive{pin} 0 0',f'Rgpio{pin} drive{pin} {node(net)} 1e12'])
  self.keys={18:'KEY_PREV',17:'KEY_NEXT',16:'KEY_OK',15:'KEY_BACK'}
  for pin,net in self.keys.items():
   lines.extend([f'Vkey{pin} key_control{pin} 0 0',f'Skey{pin} {node(net)} 0 key_control{pin} 0 KEYS'])
  lines.append('.model KEYS SW(Ron=.1 Roff=1e12 Vt=.5 Vh=.1)')
  self.more=['LCD_2V8','LCD_LEDA','LCD_BL','MOTOR_EN','MOTOR_GATE','MOTOR_N','PANEL_RST','PANEL_CS','PANEL_DC','PANEL_SCK','PANEL_MOSI','VSYS_ANA','EN','BOOT_N']+list(self.keys.values())
  self.deck=d+'\n'+'\n'.join(lines)+'\n.save '+ ' '.join('v('+node(n)+')' for n in self.more)+' i(Lmotor) i(v.xu9.vpump) i(v.xu9.vsense)\n.end\n'
  assert method in ['gear','trap'];self.deck=self.deck.replace('method=gear','method='+method)
  self.cmd('destroy all');self.load(self.deck);self.running=False;self.solver_cursor=0
 def key(self,pin,pressed):
  assert pin in self.keys
  self.cmd(f'alter Vkey{pin} = {int(pressed)}')
 def peripherals(self,latch,enable,rail,awake=True,spi_busy=False,lcd_a=.02):
  for pin,net in self.drivers.items():
   self.cmd(f'alter Vgpio{pin} = {rail if latch&(1<<pin) else 0}')
   self.cmd(f'alter Rgpio{pin} = {30 if enable&(1<<pin) else 1e12}')
  # LCD logic current is not specified in the panel sheet. This is a declared
  # load scenario, swept separately to 100mA, NOT a claimed measured current.
  self.cmd(f'alter Rlcd = {2.8/(lcd_a if awake else .00004)}')
  self.cmd(f'alter Rbuffer = {2.8/(.003 if spi_busy else .00001)}')
 def sample(self):
  r=super().sample()
  if hasattr(self,'more'):
   r.update({n:self.voltage(node(n)) for n in self.more})
   r.update(motor_a=self.value('i(Lmotor)'),backlight_a=self.value('i(v.xu9.vpump)'),led_set_a=self.value('i(v.xu9.vsense)')*260*4)
  return r
 def advance(self,target):
  r=super().advance(target)
  for net,key,lo,hi in [('LCD_2V8','lcd',2.5,3.3),('VSYS','vsys',2.4,5.5)]:
   v=self.lib.ngGet_Vec_Info(('v('+node(net)+')').encode()).contents
   count=r['rail_points'];vals=[v.real[i] for i in range(v.length-count,v.length)] if count else [r[net]]
   r[key+'_min_v']=min(vals);r[key+'_max_v']=max(vals)
   if not lo<=min(vals)<=max(vals)<=hi:raise RuntimeError(('rail outside peripheral model envelope',net,min(vals),max(vals)))
  return r

if __name__=='__main__':
 import json
 c=ActiveCircuit();c.inputs(True,5,22000,10000,0,3.3,True,True,.355)
 c.peripherals((1<<5)|(1<<6)|(1<<11),(1<<5)|(1<<6)|(1<<11),3.3)
 try:
  print(json.dumps(c.initial(),indent=2))
  c.inputs(False,5,22000,10000,0,3.3,True,True,.355)
  print(json.dumps(c.advance(.3),indent=2))
 finally:(HERE/'qualification/active-smoke.log').write_text('\n'.join(c.lines));(HERE/'qualification/active-smoke.cir').write_text(c.deck)
