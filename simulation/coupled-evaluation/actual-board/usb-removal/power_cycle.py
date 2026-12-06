"""Same power/ADC netlist, with the audited TI U4 port and physical cable opens.

The PCB netlist and functional power IC models are unchanged. Cable switches,
source resistance, cell and NTC are external test equipment/boundaries.
"""
import sys,pathlib
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Circuit,Spice,deck,node,NODES

class PowerCycleCircuit(Circuit):
    def __init__(self,original=False,step_us=50,load=.02):
        Spice.__init__(self)
        d=deck()
        # Start connector supplies and capacitors from zero. The old powered
        # nodeset hints also seed capacitors under UIC, precharging an unplugged
        # VBUS to 4.6V and invalidating a genuine battery-only cold start.
        d='\n'.join(line for line in d.splitlines() if not line.startswith('.nodeset'))+'\n'
        if not original:d=d.replace(str(HERE.parent/'models/TLV7041.lib'),str(HERE/'TLV7041-ngspice.lib'))
        # Disconnect at J3, including the host CC resistor. A 0V source at
        # VBUS_RAW would short C80 and misrepresent cable removal.
        d=d.replace(f'Vusb {node("VBUS_RAW")} 0 0',f'''Vusb usb_host 0 5
Vattach attached 0 0
Rusb usb_host usb_cable .15
Susb usb_cable {node("VBUS_RAW")} attached 0 CABLE
Scc host_rp {node("USB_CC1")} attached 0 CABLE
.model CABLE SW(Ron=.001 Roff=1e12 Vt=.5 Vh=.1)''')
        d=d.replace(f'Rhost {node("VBUS_RAW")} {node("USB_CC1")} 56k','Rhost usb_host host_rp 56k')
        # An external source is connected only when the actual MCU enables a
        # driver. Fitted R25/R26 determine the level while each pin is input.
        for pin in [1,2]:
            d=d.replace(f'Ven{pin} {node("CHG_EN"+str(pin))} 0 0',f'Ven{pin} mcu_en{pin} 0 0\nRdrive{pin} mcu_en{pin} {node("CHG_EN"+str(pin))} 1e12')
        d=d.replace('.save ','.save v(attached) v(xu4a.x_u1.v+_buff) v(xu4b.x_u1.v+_buff) ')
        self.deck=d;self.load(d);self.running=False;self.step_us=step_us;self.solver_cursor=0
        self.inputs(False,5,56000,10000,0,0,False,False,load)
    def inputs(self,attached,usb,rp,ntc,en1,en2,drive1=True,drive2=True,load=.02):
        for name,value in [('Vattach',int(attached)),('Vusb',usb),('Rhost',rp),('Rntc',ntc),('Ven1',en1),('Ven2',en2),('Rdrive1',30 if drive1 else 1e12),('Rdrive2',30 if drive2 else 1e12),('Rload',3.3/load)]:
            self.cmd(f'alter {name} = {value:.12g}')
    def advance(self,target):
        self.cmd('delete all');self.cmd(f'stop when time > {target:.12g}')
        step=self.step_us/1e6
        self.cmd('resume' if self.running else f'tran {step} 120 0 {step} uic');self.running=True
        t=self.value('time')
        if not target<=t<=target+step+1e-6:raise RuntimeError(('transient pause failed',target,t,self.lines[-8:]))
        r=dict(self.sample(),time_s=t)
        r['u4a_supply_v']=self.voltage('xu4a.x_u1.v+_buff')
        r['u4b_supply_v']=self.voltage('xu4b.x_u1.v+_buff')
        # Inspect every accepted analog point, not only the value handed to
        # the MCU at the end of a coupling interval. A hidden rail collapse
        # invalidates execution because the bridge does not emulate brownout.
        tv=self.lib.ngGet_Vec_Info(b'time').contents
        end=tv.length;start=self.solver_cursor
        while start<end and tv.real[start]<.25:start+=1
        # ngGet_Vec_Info reuses its metadata struct on the next call. Consume
        # time indices before requesting the rail vector.
        rv=self.lib.ngGet_Vec_Info(('v('+node('+3V3')+')').encode()).contents
        values=[rv.real[i] for i in range(start,end)]
        self.solver_cursor=end
        r['rail_points']=len(values)
        r['rail_min_v']=min(values) if values else r['+3V3']
        r['rail_max_v']=max(values) if values else r['+3V3']
        if not 3.0<=r['rail_min_v']<=r['rail_max_v']<=3.6:
            raise RuntimeError(('rail outside valid MCU execution envelope',t,r['rail_min_v'],r['rail_max_v']))
        return r

if __name__=='__main__':
    import json,argparse
    ap=argparse.ArgumentParser();ap.add_argument('--original',action='store_true');a=ap.parse_args()
    c=PowerCycleCircuit(a.original);c.inputs(True,5,22000,10000,0,3.3);rows=[]
    try:
        rows.append(c.initial())
        for plug,t in [(False,3.25),(True,3.5),(False,6.5),(True,6.75)]:
            c.inputs(plug,5,22000,10000,0,3.3);rows.append(c.advance(t))
        print(json.dumps(rows,indent=2))
    finally:(HERE/('physical-original.log' if a.original else 'physical-port.log')).write_text('\n'.join(c.lines))
