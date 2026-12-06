"""Separate follow-up: retain every direct capacitor on the actual 3V3 rail.

The first study is deliberately a regulator unit benchmark. This follow-up
tests whether its typical-bias startup failure persists with the native bank.
It still excludes the active downstream devices and upstream charger/U4.
"""
from pathlib import Path
import csv
import hashlib
import json
import shutil
import xml.etree.ElementTree as E
from prepare import ROOT,HERE,interpolate

out=HERE/'rail-bank';out.mkdir(exist_ok=True)
assert not list(out.glob('*20ns.json')) and not list(out.glob('*10ns.json')), 'Do not change an executed study'
c=json.loads((HERE/'contract.json').read_text());tree=E.parse(ROOT/'design-studies/compact-radio/electronics/integrated.net.xml').getroot()
parts={p.get('ref'):p for p in tree.findall('./components/comp')};nets={}
for n in tree.findall('./nets/net'):
    for p in n.findall('node'):nets.setdefault(p.get('ref'),set()).add(n.get('name'))
refs=sorted(ref for ref,n in nets.items() if ref.startswith('C') and n=={'+3V3','GND'})
assert refs==['C2','C3','C32','C33','C50','C60','C64','C71']
quote=ROOT/'design-studies/compact-radio/quotes/2026-12-04-direct'
jlc=list(csv.reader((quote/'jlc/Pager-Compact-JLC-BOM-QUOTE-ONLY.csv').open()))
pcbway=next(x for x in map(json.loads,(quote/'pcbway/Pager-Compact-PCBWAY-BOM-QUOTE-ONLY.xlsx.inspect.ndjson').read_text().splitlines()) if x['kind']=='table')['values']
caps={};factors={'u':1e-6,'n':1e-9,'p':1e-12}
for ref in refs:
    p=parts[ref];value=p.findtext('value');nominal=float(value[:-1])*factors[value[-1]]
    mpn=next(x.text for x in p.findall('./fields/field') if x.get('name')=='MPN')
    assert any(len(row)>4 and ref in row[1].split(',') and row[4]==mpn for row in jlc)
    assert any(len(row)>4 and isinstance(row[1],str) and ref in row[1].split(',') and row[4]==mpn for row in pcbway)
    source=ROOT/'references/shortlist/capacitors'/(mpn[:-1]+'.html')
    data=json.JSONDecoder().raw_decode(source.read_text().split('var datasheetData = ',1)[1])[0]
    g=next(x for x in data if x['graphType']=='DCBias')['selectPartsList'][0]
    assert g['partsName']==mpn[:-1] and g['degC']==25 and g['dsDcFre']==1000 and g['dsDcSign']==1
    points=sorted((float(x['x']),float(x['y'])) for x in g['chartList'][0]['data'])
    delta=interpolate(points,3.6)
    caps[ref]={'mpn':mpn,'nominal_f':nominal,'typical_f':nominal*(1+delta/100),'stress_f':nominal*(1+delta/100)*.9*.85,'typical_delta_percent':delta,'bias_v':3.6}
    c['sources'][str(source.relative_to(ROOT))]=hashlib.sha256(source.read_bytes()).hexdigest()
    pinmap={}
    for n in tree.findall('./nets/net'):
        for pin in n.findall('node'):
            if pin.get('ref')==ref:pinmap[pin.get('pin')]=n.get('name')
    c['native_regulator_passives'][ref]={'value':value,'pins':pinmap}
cases=[]
for kind,parent_name in [('typical','typical-bias'),('stress','reduced-capacitance')]:
    case=dict(next(x for x in c['cases'] if x['name']==parent_name))
    case.update(name='native-rail-bank-'+kind,caps_f={**case['caps_f'],**{r:v[kind+'_f'] for r,v in caps.items()}})
    deck=(HERE/(parent_name+'.cir')).read_text().replace(str(HERE/'TPS63000-syntax-only.lib'),str(out/'TPS63000-syntax-only.lib'))
    extras=[]
    for ref in refs:
        if ref in ['C32','C33']:continue
        p=c['native_regulator_passives'][ref]['pins'];node=lambda s:'0' if s=='GND' else 'n_'+s.replace('+','P')
        extras.append(f'{ref} {node(p["1"])} {node(p["2"])} {caps[ref][kind+"_f"]:.14g}')
    deck=deck.replace('.options','\n'.join(extras)+'\n.options')
    (out/(case['name']+'.cir')).write_text(deck);cases.append(case)
c.update(cases=cases,scope='U3 unit model with every native direct 3V3 capacitor; not full-board or firmware simulation',
         direct_rail_capacitors=caps,nominal_direct_bank_f=sum(x['nominal_f'] for x in caps.values()),
         typical_direct_bank_f=sum(x['typical_f'] for x in caps.values()),
         refinement_rule='After both native-bank cases, rerun the completed case with least rail margin at 10 ns; retain all failures.',
         initial_unit_failure='typical-bias-20ns ended at 253.327 us with timestep too small, before the post-startup window.')
c['limits_of_inference']=[s.replace('downstream decoupling, ','') for s in c['limits_of_inference']]
c['limits_of_inference'].append('Every direct 3V3 capacitor is included, but distributed copper/ESR/ESL and active peripheral behavior remain absent.')
(out/'contract.json').write_text(json.dumps(c,indent=2)+'\n')
shutil.copy2(HERE/'TPS63000-syntax-only.lib',out/'TPS63000-syntax-only.lib')
(out/'run_case.py').write_text((HERE/'run_case.py').read_text().replace('str(HERE.parents[1])','str(HERE.parents[2])'))
shutil.copy2(HERE/'run_all.py',out/'run_all.py')
print(json.dumps({'refs':refs,'nominal_uF':c['nominal_direct_bank_f']*1e6,'typical_at_3_6V_uF':c['typical_direct_bank_f']*1e6,'scope':c['scope']},indent=2))
