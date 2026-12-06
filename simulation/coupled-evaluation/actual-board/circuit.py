"""Netlist-derived power/ADC circuit. No diagnostic jumper connections.

TI macromodel: U4 (two TLV7041 family channels). The other ICs use
explicitly bounded functional models in models/functional.lib, NOT vendor
transistor models. Peripheral loads and external supplies are test boundaries.
"""
import pathlib,sys,zipfile,xml.etree.ElementTree as ET,json
HERE=pathlib.Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/'proof'))
from spice import Spice

ROOT=ET.parse(PROJECT/'design-studies/compact-radio/electronics/integrated.net.xml').getroot()
VALUES={c.get('ref'):c.findtext('value') for c in ROOT.findall('components/comp')}
PINS={}
for net in ROOT.findall('nets/net'):
    for n in net.findall('node'):PINS.setdefault(n.get('ref'),{})[n.get('pin')]=net.get('name')
def node(name):return '0' if name=='GND' else 'n_'+name.replace('+','P').replace('-','_').replace('~','_').replace('{','').replace('}','').replace('(','_').replace(')','_')
def pins(ref,order):return ' '.join(node(PINS[ref][str(p)]) for p in order)
PASSIVES=['R5','R6','R7','R8','C4','C5']+['R'+str(x) for x in range(20,27)]+['C20','C21','C22','C30','C31','C32','C33','C34','R30','R31','R32','L1']+['R'+str(x) for x in [40,41,42,43,44,47,48,49,50,51,52,80]]+['C40','C41','C42','C50','C80']
NODES=['VBAT','BAT_ADC','VBUS_RAW','VBUS','VBUS_ADC','VSYS','+3V3','BAT_TS','TEMP_VREF2V5','TEMP_HOT_REF','TEMP_COLD_REF','TEMP_OK','CHG_CE_N','CHG_EN1','CHG_EN2','POWER_GOOD_N','CHARGING_N','CC_OUT1','CC_OUT2','USB_CC1']
PASSIVES.append('R81')
NODES.extend(['USB_ILIM','USB_ILIM_HIGH'])
def vendor_models():
    for archive,ending,name in [('TLV704x.zip','/tlv7041.lib','TLV7041.lib'),('TPS22950.zip','/TPS22950_TRANS.lib','TPS22950.lib')]:
        z=zipfile.ZipFile(HERE.parent/archive);key=next(n for n in z.namelist() if n.endswith(ending))
        (HERE/'models'/name).write_bytes(z.read(key))

def deck(mutation='none'):
    vendor_models()
    lines=['Actual pager power/ADC netlist - bounded functional IC models']
    lines += [f'.include "{HERE / "models" / f}"' for f in ['TLV7041.lib','TPS22950.lib','functional.lib']]
    for r in PASSIVES:
        value=VALUES[r].replace('M','meg').replace('H','')
        lines.append(f'{r} {pins(r,[1,2])} {value}')
    # Physical pin order, including every connected signal and actual tied pins.
    lines += [f'XU2 {pins("U2",range(1,18))} BQ24074_FUNCTIONAL',
              f'XU3 {pins("U3",range(1,12))} TPS63000_AVERAGE',
              f'XU5 {pins("U5",[1,2,3])} LM4040C25_FUNCTIONAL',
              f'XU6 {pins("U6",range(1,13))} TUSB320LAI_FUNCTIONAL',
              f'XU10 {pins("U10",["A2","C1","C2","B1","A1","B2"])} TPS22950_FUNCTIONAL',
              f'XQ1 {pins("Q1",[1,2,3])} AO3400A_SWITCH',
              f'XQ3 {pins("Q3",[1,2,3])} AO3400A_SWITCH']
    if mutation!='u4a-open':lines.append(f'XU4A {pins("U4",[3,2,1,8,4])} TLV7041')
    if mutation!='u4b-open':lines.append(f'XU4B {pins("U4",[5,6,7,8,4])} TLV7041')
    # External USB source and CC Rp; battery pack Thevenin source and real NTC
    # connector. Sources are at connectors, not at ADC/TS/CE internal nodes.
    lines += [f'Vusb {node("VBUS_RAW")} 0 0',
              f'Rhost {node("VBUS_RAW")} {node("USB_CC1")} 56k',
              'Vcell cell_ocv 0 3.8',f'Rcell cell_ocv {node("VBAT")} 0.25',
              f'Rntc {pins("J2",[1,2])} 10k',
              f'Ven1 {node("CHG_EN1")} 0 0',f'Ven2 {node("CHG_EN2")} 0 0',
              # 3V3 load envelope for MCU and peripherals, not a claim of RF,
              # LCD/backlight switching or complete device power measurement.
              f'Rload {node("+3V3")} 0 41.25',
              '.options method=gear reltol=0.0005',
              '.nodeset v(n_VBAT)=3.8 v(n_VSYS)=3.8 v(n_P3V3)=3.3 v(n_VBUS)=4.6 v(n_TEMP_VREF2V5)=2.5 v(n_BAT_TS)=.75 v(n_TEMP_OK)=4 v(n_CHG_CE_N)=0',
              '.save '+ ' '.join('v('+node(n)+')' for n in NODES)+' i(Vcell) i(Vusb)', '.end']
    return '\n'.join(lines)+'\n'

class Circuit(Spice):
    def __init__(self,mutation='none'):
        super().__init__();self.deck=deck(mutation);self.load(self.deck);self.running=False
    def inputs(self,usb,rp,ntc,en1,en2,load=.08):
        for name,value in [('Vusb',usb),('Rhost',rp),('Rntc',ntc),('Ven1',en1),('Ven2',en2),('Rload',3.3/load)]:
            self.cmd(f'alter {name} = {value:.12g}')
    def sample(self):
        return {**{n:self.voltage(node(n)) for n in NODES},'battery_charge_a':self.value('i(Vcell)'), 'usb_current_a':-self.value('i(Vusb)')}
    def initial(self):
        # Settle the power circuit with MCU pins low before releasing MCU reset.
        # Startup is not an ESP power-on/brownout validation.
        return self.advance(.25)
    def advance(self,target):
        self.cmd('delete all');self.cmd(f'stop when time > {target:.12g}')
        self.cmd('resume' if self.running else 'tran 0.00005 120 0 0.00005 uic');self.running=True
        t=self.value('time')
        if not target<=t<=target+.000051:raise RuntimeError(('transient pause failed',target,t,self.lines[-10:]))
        return dict(self.sample(),time_s=t)

if __name__=='__main__':
    c=Circuit();c.inputs(5,22000,10000,0,3.3)
    try:print(json.dumps(c.initial(),indent=2))
    finally:(HERE/'runs/initial-ngspice.log').write_text('\n'.join(c.lines));(HERE/'runs/actual-power.cir').write_text(c.deck)
