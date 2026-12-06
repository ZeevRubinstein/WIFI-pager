#!/usr/bin/env python3
"""Cross-check the paired nominal STEP review using triangulated solids."""
import hashlib
import json
from pathlib import Path
import numpy as np
import trimesh

H=Path(__file__).resolve().parent
P=H/'private-jst-cad'
R=H.parents[2]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
d=json.loads((H/'sh-pair-review.json').read_text())
checks=[]
def check(name,passed,**details):checks.append(dict(name=name,passed=bool(passed),**details))
for v,digest in d['pcb_hashes'].items():
    check(v+' native PCB unchanged',sha(R/f'design-studies/compact-radio/electronics/Pager-Compact-direct-{v}.kicad_pcb')==digest)
header=trimesh.load_mesh(P/'JST-SH-header-registered.stl')
housing=trimesh.load_mesh(P/'JST-SH-housing-registered-B.stl')
for name,mesh in [('header',header),('housing',housing)]:check(name+' closed solid',mesh.is_volume)
check('housing nominal bounds',np.allclose(housing.bounds,[[29.5,5.075,.1],[32.5,10.075,2.9]],atol=2e-6))
common=trimesh.boolean.intersection([header,housing],engine='manifold')
check('paired header/housing overlap preserved',abs(common.volume-d['poses']['B']['header_total_intersection_mm3'])<.001,mesh_mm3=float(common.volume))
# Localize overlap by volume. The first all-vertices check failed because the
# mesh Boolean retains zero-thickness faces on nominally touching guides.
# Its retained evidence shows those faces have only 4.74e-15 mm3 volume.
# Keep the full 0.234 mm3 interior intersection and the touching surfaces in
# the model; this calculation measures location, not a collision-free fit.
regions=[]
for x in (30.5,31.5):
    region=trimesh.creation.box([.20002,1.75002,.48002])
    region.apply_translation([x,5.95,1.89]);regions.append(region)
outside=trimesh.boolean.difference([common,*regions],engine='manifold')
outside_volume=float(outside.volume) if not outside.is_empty else 0.0
check('volumetric overlap located in pin regions',abs(outside_volume)<1e-6,outside_volume_mm3=outside_volume,nominal_touching_guide_surfaces_retained=True)
wrong=trimesh.load_mesh(P/'JST-SH-housing-registered-A.stl')
wrong_common=trimesh.boolean.intersection([header,wrong],engine='manifold')
wrong_outside=trimesh.boolean.difference([wrong_common,*regions],engine='manifold')
check('upside-down housing guide-interference control',abs(wrong_outside.volume-.66)<.001,outside_volume_mm3=float(wrong_outside.volume))
obstacles={
    'U4_body_no_solder':([1.65,3.25,1.1],[32,12,.55]),
    'U4_body_0.1_solder':([1.65,3.25,1.2],[32,12,.6]),
    'C4_0.1_solder':([.9,1.7,1.0],[28.25,10.5,.5]),
}
samples=d['straight_withdrawal']['0.025']['samples']
for travel in (0,.3,.325,1,3.1):
    moved=housing.copy();moved.apply_translation([0,travel,0])
    expected=next(s for s in samples if abs(s['travel_mm']-travel)<1e-8)
    for name,(extent,center) in obstacles.items():
        obstacle=trimesh.creation.box(extent);obstacle.apply_translation(center)
        common=trimesh.boolean.intersection([moved,obstacle],engine='manifold')
        val=float(common.volume) if not common.is_empty else 0.0
        check(f'{name}: travel {travel:g} mm',abs(val-expected[name])<.001,brep_mm3=expected[name],mesh_mm3=val)
report={'status':'NUMERICAL_CROSS_CHECK_NOT_A_FIT_RELEASE','passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks,'inputs':{str(p.relative_to(R)):sha(p) for p in [H/'sh-pair-review.json',P/'SM02B-SRSS-TB.STEP',P/'SHR-02V-S.STEP']},'script_sha256':sha(Path(__file__))}
(H/'sh-pair-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ('status','passed','total')}))
assert report['passed']==report['total']
