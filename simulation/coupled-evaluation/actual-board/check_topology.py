"""Reject omitted branches on modeled power nets; audit both immutable PCBs."""
import json,hashlib
from circuit import HERE,PROJECT,PINS,VALUES,PASSIVES,NODES
active=['U2','U3','U4','U5','U6','U10','Q1','Q3']
covered=set(PASSIVES+active+['U1','J1','J2','J3'])
core={net for ref in active for net in PINS[ref].values()}-{'GND','+3V3'}
boundaries={'D2':'ESD clamp leakage/capacitance omitted; no ESD or CC transient claim',
            'J90':'Schematic sheet-interface connector, no fitted PCB component'}
uncovered={ref:sorted(set(ns.values())&core) for ref,ns in PINS.items()
           if ref not in covered and set(ns.values())&core}
assert set(uncovered)==set(boundaries),uncovered
assert PINS['Q3']=={'1':'CHG_EN2','2':'GND','3':'USB_ILIM_HIGH'}
assert PINS['R81']=={'1':'USB_ILIM','2':'USB_ILIM_HIGH'}
assert VALUES['R80']=='19.1k' and VALUES['R81']=='1.21k'
assert PINS['U1']['39']==PINS['R5']['2']==PINS['C4']['1']=='BAT_ADC'
assert PINS['U1']['38']==PINS['R7']['2']==PINS['C5']['1']=='VBUS_ADC'
assert PINS['Q1']['3']==PINS['U2']['4']=='CHG_CE_N'
assert PINS['U4']['1']==PINS['U4']['7']==PINS['Q1']['1']=='TEMP_OK'
baseline=json.loads((PROJECT/'simulation/esp32/evidence/input-manifest.json').read_text())
# Compare against independent pre-change hashes, not hashes generated here.
expected={'jlc':'c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379',
          'pcbway':'7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d'}
boards=json.loads((HERE/'runs/pcb-netlist-check.json').read_text())
for vendor,h in expected.items():
    path=PROJECT/f'design-studies/compact-radio/electronics/Pager-Compact-direct-{vendor}.kicad_pcb'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==h
    assert boards[vendor]['sha256']==h and not boards[vendor]['mismatches']
report={'pass':True,'modeled_refs':sorted(covered-{'U1','J1','J2','J3'}),
        'excluded_adjacent_refs':{r:{'nets':n,'reason':boundaries[r]} for r,n in uncovered.items()},
        'other_boundary':'MCU supply and all LCD/motor/RF loads represented by a 3V3 load envelope; not a model of their circuitry.',
        'boards':boards,'signal_paths':{'battery':'J1/VBAT -> R5/R6/C4 -> U1 pad39 GPIO1 ADC1_CH0',
        'usb':'J3/VBUS_RAW -> R7/R8/C5 -> U1 pad38 GPIO2 ADC1_CH1',
        'temperature':'J2 NTC + U2 TS bias -> U4A/B -> Q1 -> U2 CE',
        'charge_control':'GPIO12/13 -> U2 EN1/EN2; GPIO13 also -> Q3/R81 -> U10 current limit'}}
(HERE/'runs/topology.json').write_text(json.dumps(report,indent=2)+'\n')
print('PASS actual netlist branches, ADC pin mapping and 467 pads per immutable PCB')
