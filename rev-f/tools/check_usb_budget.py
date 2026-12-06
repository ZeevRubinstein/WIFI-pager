#!/usr/bin/env python3
"""Account for every raw-VBUS branch in the integrated netlist.

Evaluate the upstream limiter separately from the downstream charger and
auxiliary loads. Explicit allowances are not qualified component guarantees.
"""
import hashlib,json
from pathlib import Path
import xml.etree.ElementTree as ET
from check_power import number
from component_values import resistor_bounds
ROOT=Path(__file__).resolve().parents[2]
EDA=ROOT/'rev-f/electronics'

def main():
 root=ET.parse(EDA/'integrated.net.xml').getroot()
 nodes=root.find('./nets/net[@name="VBUS_RAW"]').findall('node')
 actual={(n.get('ref'),n.get('pin')) for n in nodes}
 expected={('C80','1'),('J3','A4'),('J3','A9'),('J3','B4'),('J3','B9'),('U10','A1'),('U10','B1'),('R50','1'),('R7','1')}
 assert actual==expected,('Unreviewed raw-VBUS branch',actual^expected)
 limited={(n.get('ref'),n.get('pin')) for n in root.find('./nets/net[@name="VBUS"]').findall('node')}
 assert limited=={('C20','1'),('C40','1'),('J90','1'),('R40','1'),('R47','1'),('R48','1'),('U2','13'),('U4','8'),('U10','B2')}
 values={c.get('ref'):c.findtext('value') for c in root.findall('./components/comp')}
 resistance={r:number(values[r]) for r in ['R40','R47','R48','R50','R7','R8','R21','R80','R81']}
 assert resistance=={'R40':3900,'R47':100000,'R48':100000,'R50':887000,'R7':1000000,'R8':330000,'R21':3650,'R80':19100,'R81':1210},resistance
 # 5.5V is the selected 5V Type-C upper analysis point, not a PD voltage.
 # Bound each resistor branch by a zero-volt destination, which also covers
 # temporary loss of the 2.5V reference and both pull-downs conducting.
 voltage=5.5
 bounds=resistor_bounds(root)
 lo=lambda ref:bounds[ref]['low']
 branches={r:voltage/lo(r)*1000 for r in ['R40','R47','R48']}
 raw={'R50':voltage/lo('R50')*1000,
      'R7+R8':voltage/(lo('R7')+lo('R8'))*1000,
      'U10_supply_max':.060,'U10_ON_max':.00005,'C80_leakage_allowance_not_qualified_max':.010}
 # TLV7042 specifies 0.75uA/channel max at 1.8V. Do not silently apply
 # that bound at 5.5V. Reserve 10uA pending a qualified high-voltage bound.
 branches['U4_allowance_not_qualified_max']=.010
 # Exact MLCCs are selected; leakage remains an allocation, not a qualified bound.
 branches['C20_C40_leakage_allowance_not_qualified_max']=.010
 auxiliary=sum(branches.values())
 # TI specifies 34/50/66mA at 19.2kohm, VIN-VOUT=0.5V. Use the local
 # sensitivity of its equation for19.1k and R80's total1.5% envelope.
 # Q3 leakage can lower effective R80. The 15% current allocation below
 # is deliberately explicit: TI does not specify ILIM-node voltage here,
 # so the MOSFET's leakage effect cannot yet be bounded from these PDFs.
 low_base_max=66*(lo('R80')/19200)**-1.072
 low_with_leakage_allocation=low_base_max*1.15
 high_r=1/(1/resistance['R80']+1/resistance['R81'])
 high_typical=1.18*(high_r/1000)**-1.072*1000
 limits={'reset_or_unconfigured':100.0,
         'configured_or_TypeC':1720/lo('R21')*1000,
         'USB_suspend':.050}
 budgets={name:{'charger_mA':limit,'downstream_auxiliary_mA':auxiliary,'raw_VBUS_mA':sum(raw.values()),
               'total_mA':(min(limit+auxiliary,low_with_leakage_allocation) if name=='reset_or_unconfigured' else limit+auxiliary)+sum(raw.values()),
               'comparison_mA':ceiling}
          for (name,limit),ceiling in zip(limits.items(),[100,500,2.5])}
 for state in budgets.values():
  state['within_conditional_allocation']=state['total_mA']<=state['comparison_mA']
  assert state['within_conditional_allocation']
 files=[Path(__file__),ROOT/'rev-f/tools/component_values.py',ROOT/'rev-f/assembly/passive-selections.json',EDA/'integrated.net.xml',ROOT/'references/shortlist/BQ24074.pdf',ROOT/'references/shortlist/TLV7042.pdf',ROOT/'references/shortlist/TUSB320LAI.pdf',ROOT/'references/shortlist/TPS22950.pdf']
 report={'status':'conditional_allocations_pass_limiter_qualification_open','release_ready':False,'raw_VBUS_nodes_checked':len(actual),'limited_VBUS_nodes_checked':len(limited),
  'analysis_voltage_V':voltage,'resistor_engineering_envelopes':bounds,'downstream_auxiliary_branch_upper_allocations_mA':branches,'raw_VBUS_upper_allocations_mA':raw,
  'limiter':{'MPN':'TPS22950YBHR','low_setting_datasheet_min_typ_max_mA':[34,50,66],
   'R80_tolerance':bounds['R80']['tolerance'],'low_base_max_with_resistor_sensitivity_mA':low_base_max,'Q3_leakage_current_increase_allowance_not_qualified':.15,
   'low_limit_with_allowance_mA':low_with_leakage_allocation,'high_equivalent_resistance_ohm':high_r,'high_typical_equation_mA':high_typical,
   'scope':'Low-range table is specified at VIN-VOUT=0.5V. Resistor sensitivity, high setting and Q3 leakage allocation require qualification; not full-range guaranteed current bounds.'},
  'states':budgets,'scope':__doc__.strip(),
  'qualification_limits':['Q3 leakage impact is allocated at +15% current, not bounded from a specified ILIM voltage; qualify across voltage and temperature',
   'U4 10uA and capacitor 10uA are engineering allocations, not qualified full-range limits',
   'Charger suspend 50uA maximum is specified at VIN=6V, TJ=85C; full selected operating envelope remains to be checked',
   'No startup/inrush/transient/scheduler, depleted-cell, damaged-part or physical current result',
   'U10 bounds downstream current in reset; its minimum output can be only 34mA, so depleted-cell boot and charging require explicit integration tests',
   'CHG_EN2 also raises U10 range during suspend, when the charger input must remain in suspend; transitions and capacitor charging must be measured',
   'Both factories must accept the exact six-ball package, NSMD footprint and stencil process before release'],
  'input_hashes':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
 (EDA/'usb-budget-check.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({'status':report['status'],'states':budgets},indent=2))
if __name__=='__main__':main()
