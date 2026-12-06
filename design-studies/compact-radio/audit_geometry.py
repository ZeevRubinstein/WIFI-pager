#!/usr/bin/env python3
"""Continuous USB copper projection and moved-part enclosure checks.

Run with .tools/geometry/bin/python. No SI, thermal or physical-fit claim.
"""
import hashlib,importlib.util,json
from pathlib import Path
from shapely.geometry import LineString,Point
from shapely.ops import unary_union
from plan_usb import polygons
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'routing';ENC=HERE.parent/'compact-enclosure'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    proof=WORK/'native-audit.json';audit=json.loads(proof.read_text())
    for p,h in audit['input_hashes'].items():assert sha(ROOT/p)==h,('Stale native audit',p)
    records=[];files=[proof,Path(__file__),HERE/'plan_usb.py']
    for vendor in ['jlc','pcbway']:
        gp=WORK/('Pager-Compact-full-'+vendor+'-geometry.json');g=json.loads(gp.read_text());assert sha(ROOT/g['source'])==g['source_sha256'];files.append(gp)
        plane=polygons(g['ground_reference']);tracks=[t for t in g['traces'] if t['net'].startswith('USB_D')]
        copper=unary_union([LineString([t['start'],t['end']]).buffer(t['width']/2,quad_segs=32) for t in tracks])
        missing=copper.difference(plane);assert missing.area<1e-7,(vendor,'Missing USB ground reference area',missing.area)
        sample=tracks[len(tracks)//2];mid=LineString([sample['start'],sample['end']]).interpolate(.5,normalized=True)
        broken=plane.difference(mid.buffer(.2,quad_segs=32));detected=copper.difference(broken).area
        assert detected>.01,'Reference-void fault was not detected'
        records.append({'vendor':vendor,'USB_copper_projection_mm2':copper.area,'unreferenced_projection_mm2':missing.area,
                        'injected_ground_void_detected_mm2':detected,'scope':'Continuous 2D polygon coverage of the trace projection, including rounded end caps; no field/impedance solution'})
    encproof=ENC/'check.json';d=json.loads(encproof.read_text());files.append(encproof)
    for group in ['input_hashes','output_hashes']:
        for p,h in d[group].items():assert sha(ROOT/p)==h,('Changed enclosure evidence',p)
    spec=importlib.util.spec_from_file_location('compact_fit_builder',ENC/'build.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    config,parts,extra=module.build();z=extra['derived']['pcb_front_z'];checks=[]
    moved={}
    for row in audit['changed_component_envelopes']:
        a,b,c,e=row['courtyard_xy_mm'];h=row['height_screen_mm'];moved[row['ref']]=module.box(a,b,z-h,c-a,e-b,h)
    obstacles={k:v for k,v in parts.items() if k not in ['component-envelopes','pcb-envelope']}
    obstacles.update({'panel maximum':extra['panel_max'],'battery growth reservation':extra['battery_space']})
    obstacles.update({r:v for r,v in extra['components'].items() if r not in moved})
    for ref,comp in moved.items():
        for name,obstacle in obstacles.items():
            volume=max(0.,float((comp^obstacle).volume()));assert volume<1e-5,(ref,name,volume)
            checks.append({'part':ref,'against':name,'intersection_mm3':volume})
    assert (moved['R10']^moved['R11']).volume()<1e-5
    files += [ENC/'build.py',HERE/'mechanical-layout.json',HERE/'placement-export.json']
    report={'status':'continuous_USB_reference_and_moved_resistor_envelopes_pass','release_ready':False,
            'USB_reference':records,'moved_resistor_checks':checks,'enclosure_files_unchanged':True,
            'scope':'Only R10/R11 moved; native audit proves all other pad placements and board edges unchanged. Uses the same conservative 2.2 mm component-height screens as the saved enclosure, not physical tolerances.',
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    (WORK/'geometry-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'USB_reference':records,'moved_part_checks':len(checks)},indent=2))
if __name__=='__main__':main()
