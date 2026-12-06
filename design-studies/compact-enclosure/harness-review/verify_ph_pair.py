#!/usr/bin/env python3
"""Independent triangulated-solid checks for the nominal PH pair study."""
import json
from pathlib import Path
import numpy as np
import trimesh
from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, transform, box, overlap

d=json.loads((HERE/'ph-pair-review.json').read_text())
checks=[]
def check(name,passed,**details):checks.append(dict(name=name,passed=bool(passed),**details))
for vendor,digest in d['pcb_hashes'].items():
    check(vendor+' native unchanged',sha(ROOT/f'design-studies/compact-radio/electronics/Pager-Compact-direct-{vendor}.kicad_pcb')==digest)
header=trimesh.load_mesh(PRIVATE/'JST-PH-header-registered.stl')
housing=trimesh.load_mesh(PRIVATE/'JST-PH-housing-registered.stl')
for name,m in [('header',header),('housing',housing)]:
    check(name+' closed solid',m.is_volume)
    check(name+' volume vs BRep',abs(m.volume-d['source_volumes_mm3'][name])<.01)
check('housing nominal bounds',np.allclose(housing.bounds,[[42.05,38.85,.3],[48.9,44.65,4.8]],atol=3e-6))
common=trimesh.boolean.intersection([header,housing],engine='manifold')
check('intact pair overlap agrees',abs(common.volume-d['pair_intersection_mm3'])<.001,mesh_mm3=float(common.volume))
regions=[]
for y in (40.75,42.75):
    q=trimesh.creation.box([3.90002,.50002,.50002]);q.apply_translation([44,y,3.1]);regions.append(q)
outside=trimesh.boolean.difference([common,*regions],engine='manifold')
check('overlap localized by volume to pin regions',abs(outside.volume)<1e-6,mm3=float(outside.volume))
wrong=trimesh.load_mesh(PRIVATE/'JST-PH-housing-upside-down-control.stl')
wrong_common=trimesh.boolean.intersection([header,wrong],engine='manifold')
wrong_outside=trimesh.boolean.difference([wrong_common,*regions],engine='manifold')
check('upside-down control detects guide collision',wrong_outside.volume>.1,mm3=float(wrong_outside.volume))
check('upside-down total vs BRep',abs(wrong_common.volume-d['upside_down_control']['intersection_mm3'])<.01)
fine=d['straight_withdrawal']['0.025']['samples']
for travel in (0,.65,.675,1.5,2.5,2.75,5):
    moving=housing.copy();moving.apply_translation([travel,0,0])
    expected=next(s for s in fine if abs(s['travel_mm']-travel)<1e-8)
    for ref,y in [('R70',41.75),('R71',45)]:
        for solder in (0,.1):
            height=.55+solder;q=trimesh.creation.box([.9,1.7,height]);q.apply_translation([49.5,y,height/2])
            intersection=trimesh.boolean.intersection([moving,q],engine='manifold')
            v=float(intersection.volume) if not intersection.is_empty else 0.0
            key=f'{ref}_solder_{solder:.1f}'
            check(f'{key} at {travel:g} mm',abs(v-expected[key])<.001,mesh_mm3=v,brep_mm3=expected[key])
# The manufacturer's header model has metal .1 below its plastic datum.
# Check both datum choices, keeping the complete mating pair together.
# These are discrete sensitivities, not a tolerance-qualified mounting height.
brep=transform(load(PRIVATE/'PHR-2.STEP'),d['housing_matrix'])
sensitivities=[]
for lift in (0,.1):
    for ref,y in [('R70',41.75),('R71',45)]:
        q=box(49.05,y-.85,0,.9,1.7,.65)
        moving=transform(brep,[[1,0,0,1.5],[0,1,0,0],[0,0,1,lift]])
        value=overlap(moving,q)
        sensitivities.append({'lift_mm':lift,'travel_mm':1.5,'ref':ref,'intersection_mm3':value})
        check(f'{ref} obstruction persists at header lift {lift:g}',value>1e-4,mm3=value)
report={'status':'NUMERICAL_CROSS_CHECK_NOT_ASSEMBLY_RELEASE','passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks,'header_height_sensitivity':sensitivities,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in (HERE/'ph-pair-review.json',PRIVATE/'PHR-2.STEP',PRIVATE/'S2B-PH-SM4-TB.STEP')},'script_sha256':sha(Path(__file__))}
(HERE/'ph-pair-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ('status','passed','total','header_height_sensitivity')},indent=2))
assert report['passed']==report['total']
