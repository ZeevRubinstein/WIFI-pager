"""Freeze a bounded U3 unit study before executing any new transient run."""
from pathlib import Path
import bisect
import csv
import hashlib
import json
import sys

HERE=Path(__file__).resolve().parent
ACTIVE=HERE.parent
ROOT=HERE.parents[4]
sys.path.insert(0,str(ACTIVE.parent))
from circuit import VALUES,PINS,pins,node

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def curve(part):
    path=ROOT/'references/shortlist/capacitors'/(part+'.html')
    data=json.JSONDecoder().raw_decode(path.read_text().split('var datasheetData = ',1)[1])[0]
    g=next(x for x in data if x['graphType']=='DCBias')['selectPartsList'][0]
    expected={'CL21A106KAYNNN':(1000,1.0),'CL21A226MAYNNN':(120,.5)}
    assert g['partsName']==part and g['degC']==25 and (g['dsDcFre'],g['dsDcSign'])==expected[part]
    points=sorted((float(p['x']),float(p['y'])) for p in g['chartList'][0]['data'])
    assert len(set(x for x,y in points))==len(points)
    return path,g,points

def interpolate(points,x):
    i=bisect.bisect_right([p[0] for p in points],x)
    assert 0<i<len(points)
    a,b=points[i-1],points[i]
    return a[1]+(x-a[0])/(b[0]-a[0])*(b[1]-a[1])

def main():
    assert not (HERE/'contract.json').exists(), 'Preserve the declared contract; create a separate study to change it'
    protected=ACTIVE/'spi-fifo-review/protected-before.json'
    before=json.loads(protected.read_text())
    assert all(sha(ROOT/p)==h for p,h in before.items())
    source=ACTIVE/'models/TPS63000_TRANS-port.lib'
    original=ACTIVE/'models/TPS63000_TRANS.lib'
    assert original.read_text().replace('PARAMS: PARAMS:', 'PARAMS:')==source.read_text()
    (HERE/'TPS63000-syntax-only.lib').write_bytes(source.read_bytes())
    quote=ROOT/'design-studies/compact-radio/quotes/2026-12-04-direct'
    jlc=list(csv.reader((quote/'jlc/Pager-Compact-JLC-BOM-QUOTE-ONLY.csv').open()))
    pcbway=next(x for x in map(json.loads,(quote/'pcbway/Pager-Compact-PCBWAY-BOM-QUOTE-ONLY.xlsx.inspect.ndjson').read_text().splitlines()) if x['kind']=='table')['values']
    parts={'C30':('CL21A226MAYNNNE',22e-6),'C32':('CL21A106KAYNNNE',10e-6),'C33':('CL21A106KAYNNNE',10e-6)}
    for ref,(mpn,c) in parts.items():
        assert any(len(row)>4 and ref in row[1].split(',') and row[4]==mpn for row in jlc)
        assert any(len(row)>4 and isinstance(row[1],str) and ref in row[1].split(',') and row[4]==mpn for row in pcbway)
    caps={};sources={}
    for ref,(mpn,c) in parts.items():
        path,meta,points=curve(mpn[:-1]);bias=4.4 if ref=='C30' else 3.6
        delta=interpolate(points,bias);typical=c*(1+delta/100)
        # These are declared sensitivity factors, not guaranteed simultaneous bounds.
        tolerance=.8 if ref=='C30' else .9
        caps[ref]={'mpn':mpn,'nominal_f':c,'bias_v':bias,'typical_delta_percent':delta,
                   'typical_f':typical,'stress_f':typical*tolerance*.85,
                   'initial_tolerance_factor':tolerance,'temperature_sensitivity_factor':.85,
                   'curve':points,'measurement_hz':meta['dsDcFre'],'measurement_vrms':meta['dsDcSign']}
        sources[str(path.relative_to(ROOT))]=sha(path)
    cases=[]
    for name,kind,low,high,load in [('nominal-reference','nominal',3.4,4.4,.45),
                                  ('typical-bias','typical',3.4,4.4,.45),
                                  ('reduced-capacitance','stress',3.4,4.4,.45),
                                  ('low-input-high-load','stress',2.5,2.5,.65)]:
        cases.append({'name':name,'kind':kind,'input_low_v':low,'input_high_v':high,'load_high_a':load,
                      'caps_f':{ref:v[kind+'_f'] for ref,v in caps.items()},'step_s':20e-9})
    contract={'date':'2026-12-06','scope':'U3 unit-model sensitivity on native regulator nets; not full board/firmware execution',
      'model':'Unchanged TI equations; only five duplicated PARAMS syntax tokens removed',
      'model_sha256':sha(source),'original_model_sha256':sha(original),'cases':cases,'capacitors':caps,
      'limits':{'end_s':.003,'post_startup_from_s':.0008,'rail_min_v':3.0,'rail_max_v':3.6,
                'replay_peak_tolerance_v':.01,'refined_envelope_tolerance_v':.01,'wall_seconds_per_run':300},
      'refinement_rule':'After four cases, rerun the case with least rail margin at 10 ns. Keep violations; refinement must not be used to remove evidence.',
      'fixed':{'inductance_h':2.2e-6,'inductor_dcr_ohm':.02135,'method':'trap','reltol':.0005,'load_low_a':.08,
               'load_rise_s':[.0015,.00151],'load_fall_s':[.0025,.00251],'input_rise_s':[.001,.00101]},
      'limits_of_inference':['Typical 25 C capacitor curves are not production lower bounds; C32/C33 measured at 1 kHz / 1 Vrms, C30 at 120 Hz / .5 Vrms.',
        'Fixed effective capacitor values are sensitivity cases, not nonlinear capacitance/charge models.',
        'The .85 temperature factor and initial tolerance are multiplied as a sensitivity, not a guaranteed joint corner.',
        'Input is ideal at VSYS; U2/U4, actual firmware, downstream decoupling, trace parasitics, ESR/ESL, thermal effects and RF are outside this unit bench.',
        'A 2.5 V input case tests the regulator envelope; it does not select the final battery cutoff.',
        'No PCB, BOM, production firmware or accepted coupled-model edits; do not promote this as a full-board result.'],
      'sources':sources,'protected_manifest':str(protected.relative_to(ROOT)),'protected_count':len(before),
      'references':['https://weblib.samsungsem.com/mlcc/mlcc-ec-data-sheet.do?partNumber=CL21A106KAYNNN',
        'https://weblib.samsungsem.com/mlcc/mlcc-ec-data-sheet.do?partNumber=CL21A226MAYNNN',
        'https://www.ti.com/lit/ds/symlink/tps63000.pdf',
        'https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf',
        'https://www.coilcraft.com/getmedia/50632d43-da1b-4cdb-8ab4-3029cab51df3/xfl4020.pdf']}
    for c in cases:
        lines=['U3 actual-net capacitor/load sensitivity unit test',f'.include "{HERE/"TPS63000-syntax-only.lib"}"',
          f'Vinput {node("VSYS")} 0 PWL(0 0 10u {c["input_low_v"]} 1m {c["input_low_v"]} 1.01m {c["input_high_v"]})']
        for ref in ['R30','R31','R32','C30','C31','C32','C33','C34']:
            value=format(c['caps_f'][ref],'.14g') if ref in c['caps_f'] else VALUES[ref].replace('M','meg')
            lines.append(f'{ref} {pins(ref,[1,2])} {value}')
        lines += [f'L1 {node("SW1")} l_dcr 2.2u',f'RL1 l_dcr {node("SW2")} .02135',
          f'Iload {node("+3V3")} 0 PWL(0 .08 1.5m .08 1.51m {c["load_high_a"]} 2.5m {c["load_high_a"]} 2.51m .08)',
          f'XU3 {pins("U3",range(1,11))} TPS63000_TRANS',
          '.options method=trap reltol=.0005',
          '.save v(n_VSYS) v(n_P3V3) i(Vinput) i(L1)', '.end']
        (HERE/(c['name']+'.cir')).write_text('\n'.join(lines)+'\n')
    contract['native_regulator_passives']={ref:{'value':VALUES[ref],'pins':PINS[ref]} for ref in ['R30','R31','R32','C30','C31','C32','C33','C34','L1','U3']}
    (HERE/'contract.json').write_text(json.dumps(contract,indent=2)+'\n')
    print(json.dumps({'cases':len(cases),'caps':{r:{k:v for k,v in c.items() if k!='curve'} for r,c in caps.items()},'protected':len(before)},indent=2))

if __name__=='__main__':main()
