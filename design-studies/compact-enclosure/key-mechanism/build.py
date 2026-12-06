#!/usr/bin/env python3
"""Generate a captured, spring-return key candidate without changing old exports."""
import importlib.util
import hashlib
import json
import math
import sys
from pathlib import Path

import manifold3d as md
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ROOT = BASE.parents[1]
sys.path.insert(0, str(ROOT / 'rev-f/mechanical'))
from enclosure import box, post, mesh

spec = importlib.util.spec_from_file_location('base_enclosure', BASE / 'build.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
D = json.loads((HERE / 'design.json').read_text())


def key(x, y, tip_z=None, mark=0):
    tip_z = D['tip_z_mm'] if tip_z is None else tip_z
    out = box(x-3, y-3, .1, 6, 6, 1.1)
    out += box(x-4, y-3.3, 1.2, 8, 6.6, 1)
    out += post(x, y, 2.1, .95, tip_z-.65-2.1)
    # 1 mm test pole with R0.2 rolled edge; flat centre is diameter 0.6.
    profile = [[0, tip_z-.7], [.5, tip_z-.7], [.5, tip_z-.2]]
    for a in np.linspace(0, math.pi/2, 10)[1:]:
        profile.append([.3+.2*math.cos(a), tip_z-.2+.2*math.sin(a)])
    profile += [[0, tip_z]]
    out += md.CrossSection([profile]).revolve(64).translate((x, y, 0))
    # Recessed, support-free face marks: previous, next, OK, back/cancel.
    if mark in [1,2]:
        direction=-1 if mark==1 else 1
        pts=[[-1.4,-1.5],[-.7,-1.5],[1.1,0],[-.7,1.5],[-1.4,1.5],[.4,0]]
        if direction<0:pts.reverse()
        out-=md.CrossSection([[ [x+direction*a,y+b] for a,b in pts ]]).extrude(.4).translate((0,0,.05))
    elif mark==3:
        out-=post(x,y,.05,1.5,.4)-post(x,y,0,.9,.6)
    elif mark==4:
        for angle in [-45,45]:
            out-=box(-1.6,-.3,.05,3.2,.6,.4).rotate((0,0,angle)).translate((x,y,0))
    return out


def carrier(x, y, mounts):
    # Two legs seat on the front shell. Rear ledge captures the plate after
    # closure and receives +Z press loads; legs alone cannot resist a press.
    out = box(x-5.4, 47.3, 3.2, 10.8, 7.3, 3)
    for a in [-5.4, 4.15]:
        out += box(x+a, 46.45, 1.2, 1.25, 8.35, 2.1)
    # Flange guidance remains engaged throughout the stroke, including when
    # the recessed cap is nearly past the front-panel aperture.
    out += box(x-5.4,46.45,1.2,10.8,.8,2)
    out += box(x-5.4,54.15,1.2,10.8,.65,2)
    out += post(x, y, 6.1, 2.2, 2.1)
    out -= post(x, y, 3.1, 1.6, 3.9)
    out -= post(x, y, 6.9, 1.05, 1.5)
    for a, b in mounts:
        out -= post(a, b, 1.1, 2.7, 7.3)
    for a in [20,34]:
        out -= box(a-.2,45.82,1.1,3.9,1.6,3.4)
    return out


def build():
    c, original, extras = base.build()
    parts = dict(original)
    front, rear = parts['front'], parts['rear']
    for i in range(1, 5):
        x, y = c['anchors'][f'K{i}']['xy']
        for dx in [-5, 4.2]:
            front -= box(x+dx, y-3.4, 1.2, .8, 6.8, 3.2)
        # New registration rails, separate from the removable load carrier.
        for dx in [-6.35, 5.55]:
            front += box(x+dx, 47.3, 1.2, .8, 7.3, 1.7)
        # D3 courtyard reaches Y=53.795. Keep 0.255 mm nominal clearance.
        rear += box(x-6, 54.05, 6.25, 12, 1.15, 2.75)
        parts[f'key{i}'] = key(x, y,mark=i)
        parts[f'carrier{i}'] = carrier(x, y, c['pcb']['mounts'])
        # Annular keepout, not the shape of a manufactured helical spring.
        spring = post(x, y, 2.2, 1.35, 4.8) - post(x, y, 2.1, 1.15, 5)
        parts[f'spring{i}-envelope'] = spring
    # Restore any post material that coincided with the old guide solids.
    for x, y in c['pcb']['mounts']:
        front += post(x, y, 1.2, 2.5, 11.45-1.2)
        front -= post(x, y, 3, .8, 11.45-3+.2)
    parts['front'], parts['rear'] = front, rear
    return c, parts, extras


def main():
    c, parts, extras = build()
    for name, solid in parts.items():
        assert solid.status()==md.Error.NoError and solid.volume()>0,(name,solid.status())
    dest = HERE / 'stl'
    dest.mkdir(exist_ok=True)
    checks, findings = [], []

    def pair(label, a, b, expect_contact=False):
        # Broad phase avoids thousands of unnecessary mesh booleans.
        aa, bb = np.array(a.bounding_box()).reshape(2,3), np.array(b.bounding_box()).reshape(2,3)
        if np.any(np.minimum(aa[1],bb[1]) - np.maximum(aa[0],bb[0]) <= 1e-8):
            volume = 0.
        else:
            volume = max(0., float((a ^ b).volume()))
        record = {'pair':label, 'intersection_mm3':volume}
        checks.append(record)
        if volume > 1e-5 and not expect_contact:
            findings.append(record)
        return volume

    fixed = {'front':parts['front'], 'rear':parts['rear'], 'PCB':parts['pcb-envelope'],
             'LCD':extras['panel_max'], 'battery':extras['battery_space'], 'FPC':parts['flex-envelope'],
             'motor-pad':parts['motor-pad-envelope'], 'thermistor':parts['thermistor-reservation'],
             'antenna':parts['antenna-reservation'], **extras['components']}
    for shell in ['front','rear']:
        for name, other in fixed.items():
            if name != shell:
                pair(shell+' / '+name, parts[shell], other)
    for i in range(1,5):
        k, carrier_solid = parts[f'key{i}'], parts[f'carrier{i}']
        for name, solid in fixed.items():
            pair(f'carrier{i} / '+name, carrier_solid, solid)
        for j in range(1,i):
            pair(f'carrier{i} / carrier{j}', carrier_solid, parts[f'carrier{j}'])
        for travel in np.linspace(0,1,21):
            moved = k.translate((0,0,float(travel)))
            pair(f'key{i}@{travel:.2f} / carrier',moved,carrier_solid)
            for name, solid in fixed.items():
                if name == f'K{i}':
                    # Its actuator moves; do not pretend a static body proxy
                    # proves force, snap action or allowable overtravel.
                    continue
                pair(f'key{i}@{travel:.2f} / '+name,moved,solid)
        spring=parts[f'spring{i}-envelope']
        for name, solid in [('key',k),('carrier',carrier_solid),*fixed.items()]:
            pair(f'spring{i} / '+name,spring,solid)
        # Contact-area and capture checks: a 0.01 mm overstroke must meet the
        # stop; the carrier must meet the rear ledge after its nominal gap.
        assert pair(f'key{i} positive stop',k.translate((0,0,1.01)),carrier_solid,True) > .2
        assert pair(f'carrier{i} captured by rear',carrier_solid.translate((0,0,.06)),parts['rear'],True) > .04

    faults=[]
    for label,a,b in [
        ('Guide bore too small',parts['key1'],post(14,50.7,7,.95,1.2)),
        ('No positive stop allows extra travel',parts['key1'].translate((0,0,1.3)),parts['carrier1']),
        ('Carrier shifted into adjacent post',parts['carrier1'].translate((-1,0,0)),parts['front']),
        ('Rear ledge lowered onto carrier',parts['rear'].translate((0,0,-.3)),parts['carrier4'])]:
        v=float((a^b).volume())
        assert v>1e-4,(label,v)
        faults.append({'fault':label,'intersection_mm3':v})
    records={}
    exports={k:v for k,v in parts.items() if k in ['front','rear'] or k.startswith(('key','carrier','spring'))}
    for name, solid in exports.items():
        m=mesh(solid)
        assert m.is_watertight and m.is_winding_consistent and m.volume>0, name
        assert len(solid.decompose())==1, (name,'disconnected')
        m.export(dest/(name+'-assembly.stl'))
        if name in ['front','rear','key1','key2','key3','key4','carrier1','carrier2']:
            bed=m.copy()
            # Print carrier upside-down on its guide boss; support is expected
            # and must be checked by slicing. Final orientation is not qualified.
            if name in ['rear','carrier1','carrier2']:
                bed.apply_transform(trimesh.transformations.rotation_matrix(math.pi,[1,0,0]))
            bed.apply_translation(-bed.bounds[0])
            bed.export(dest/(name+'-print.stl'))
        records[name]={'volume_mm3':float(m.volume),'bounds_mm':m.bounds.tolist(),'watertight':True}
    # Cap height samples in 0.1 mm steps; dimensions require measurement after
    # printing. These do not silently replace the nominal integrated key.
    for tip in [9.05,9.15,9.25,9.35,9.45,9.55,9.65]:
        sample=mesh(key(0,0,tip));sample.apply_translation(-sample.bounds[0])
        sample.export(dest/f'key-tip-{tip:.2f}-print.stl')
    sections=[]
    for y in [50.7,54.2]:
        layers=[]
        for name in ['front','rear','key1','carrier1','spring1-envelope','pcb-envelope','component-envelopes']:
            polys=parts[name].rotate((90,0,0)).slice(y).to_polygons()
            layers.append({'part':name,'polygons_x_minus_z':[np.asarray(p).tolist() for p in polys]})
        sections.append({'y_mm':y,'layers':layers})
    (HERE/'sections.json').write_text(json.dumps(sections)+'\n')
    inputs=[Path(__file__),HERE/'design.json',BASE/'build.py',ROOT/'rev-f/mechanical/enclosure.py',
            ROOT/'design-studies/compact-radio/mechanical-layout.json',ROOT/'design-studies/compact-radio/placement-export.json',
            ROOT/'references/shortlist/Panasonic-EVQPL.pdf']
    result={'status':'nominal_geometry_pass' if not findings else 'geometry_findings', 'release_ready':False,
            'checks':len(checks),'findings':findings,'faults_detected':faults,'parts':records,
            'scope':'Nominal geometry, captured travel and spring space; not actuation across tolerance, force, fatigue, friction, print quality or drop qualification.',
            'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
            'output_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dest.glob('*.stl'))}}
    (HERE/'geometry-check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['status','checks','findings','faults_detected']},indent=2))
    if findings:raise SystemExit(1)


if __name__=='__main__':main()
