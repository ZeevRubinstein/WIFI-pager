"""Review the dimensioned asymmetric FPC against the frozen assembly.

This is a conditional clearance envelope, not manufacturer CAD. Root height,
lateral datum, bend radius and unstiffened thickness remain unqualified.
Never edits a PCB, original study or printable part.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('battery_for_display', HERE.parent/'battery-review/build.py')
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)
b = model.b


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def center_at(u, cfg):
    d = b.old.derive(cfg)
    edge, cy, z = d['root']
    straight = cfg['flex']['root_straight']
    radius = cfg['flex']['fold_radius']
    end = straight + math.pi*radius
    if u <= straight:
        return [edge+u, z]
    if u < end:
        t = (u-straight)/radius
        return [edge+straight+radius*math.sin(t), z+radius*(1-math.cos(t))]
    return [edge+straight-(u-end), z+2*radius]


def band(a, z, ymin, ymax, thickness, cfg, step):
    special = [cfg['flex']['root_straight'], cfg['flex']['root_straight']+math.pi*cfg['flex']['fold_radius']]
    us = sorted(set([a, z, *[x for x in special if a < x < z], *np.linspace(a,z,max(2,math.ceil((z-a)/step)+1))]))
    return b.old.tube_xz([center_at(float(u),cfg) for u in us], ymax-ymin, (ymax+ymin)/2, thickness)


def profile(cfg, step=.05, offset=-3.):
    # 31.5 -> 25.5 mm: extra 6 mm on the pin-1 side in the front drawing.
    # The tip's Y center is fixed by J4. +/-3 offset is explicitly screened.
    cy = b.old.derive(cfg)['j4_origin'][1]
    wide = band(2.,13.5,cy+offset-15.75,cy+offset+15.75,.1,cfg,step)
    # 0..2 mm root tabs are not dimensioned in detail; keep full-width envelope.
    root = band(0.,2.,cy+offset-15.75,cy+offset+15.75,.1,cfg,step)
    tail = band(13.5,22.,cy-12.75,cy+12.75,.1,cfg,step)
    stiff = band(22.,27.,cy-12.75,cy+12.75,.3,cfg,step)
    return root+wide+tail+stiff


def overlap(a, other):
    ab=np.array(a.bounding_box()).reshape(2,3)
    bb=np.array(other.bounding_box()).reshape(2,3)
    if np.any(np.minimum(ab[1],bb[1])-np.maximum(ab[0],bb[0])<=0):
        return 0.
    return max(0.,float((a^other).volume()))


def ray_inside(mesh, point):
    """Independent triangle ray parity, no manifold Boolean or graph engine."""
    point=np.asarray(point,dtype=float)
    if np.any(point<mesh.bounds[0]) or np.any(point>mesh.bounds[1]):
        return False
    direction=np.array([1.,.173,.317]);direction/=np.linalg.norm(direction)
    triangles=np.asarray(mesh.triangles)
    v0=triangles[:,0];e1=triangles[:,1]-v0;e2=triangles[:,2]-v0
    h=np.cross(np.broadcast_to(direction,e2.shape),e2)
    determinant=np.sum(e1*h,axis=1)
    valid=np.abs(determinant)>1e-12
    inverse=np.zeros_like(determinant);inverse[valid]=1/determinant[valid]
    delta=point-v0
    u=inverse*np.sum(delta*h,axis=1)
    q=np.cross(delta,e1)
    v=inverse*(q@direction)
    t=inverse*np.sum(e2*q,axis=1)
    distances=np.sort(t[valid&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)&(t>1e-8)])
    distinct=sum(i==0 or x-distances[i-1]>1e-7 for i,x in enumerate(distances))
    return bool(distinct%2)


def main():
    protected=json.loads((HERE/'protected-before.json').read_text())
    assert all(sha(ROOT/p)==v for p,v in protected.items())
    parts,hardware,springs,env,cfg,rings,ntc=model.build()
    original=env['FPC']
    obstacles={**parts,**hardware,**springs,**{n:s for n,s in env.items() if n not in ['FPC','J4','LCD']}}
    records=[]
    shapes={}
    for name,shape in [('old-centered-envelope',original),('asymmetric-envelope',profile(cfg)),('opposite-side-screen',profile(cfg,offset=3.))]:
        shapes[name]=shape
        hits=[dict(part=n,overlap_mm3=overlap(shape,s)) for n,s in obstacles.items()]
        records.append(dict(name=name,bounds_mm=list(shape.bounding_box()),volume_mm3=float(shape.volume()),
                            intersections=[x for x in hits if x['overlap_mm3']>1e-5],checks=len(hits)))
    full=shapes['asymmetric-envelope']
    fine=profile(cfg,step=.025)
    refinement=[]
    for n,s in obstacles.items():
        v1,v2=overlap(full,s),overlap(fine,s)
        if max(v1,v2)>1e-5:
            refinement.append(dict(part=n,coarse_mm3=v1,fine_mm3=v2,difference_mm3=abs(v1-v2)))
            assert abs(v1-v2)<.01,'Curve discretization affects collision result'
    # Isolate the interior of the dimensioned wide section, clear of root and
    # shoulder corners. This is still conditional on the same unknown datums.
    cy=b.old.derive(cfg)['j4_origin'][1]
    witness=band(4.,9.,cy-17.75,cy+11.75,.1,cfg,.025)
    witness_hits=[dict(part=n,overlap_mm3=overlap(witness,s)) for n,s in obstacles.items()]
    witness_hits=[x for x in witness_hits if x['overlap_mm3']>1e-5]
    missing=full-original
    assert missing.volume()>1.,'Expected geometric undercoverage not detected'
    # Independent chord sum verifies the material coordinate remains 27 mm.
    xyz=np.array([center_at(u,cfg) for u in np.linspace(0,27,2701)])
    arc=float(np.linalg.norm(np.diff(xyz,axis=0),axis=1).sum())
    assert abs(arc-27)<.00002
    assert np.allclose(center_at(27,cfg),[b.old.derive(cfg)['tip_x'],10.75])
    expected_volume=13.5*31.5*.1+8.5*25.5*.1+5*25.5*.3
    assert abs(full.volume()-expected_volume)<.001
    out=HERE/'inspection-stl';out.mkdir(exist_ok=True)
    exported={}
    for name,shape in {**shapes,'missed-envelope':missing,'interior-witness':witness,
                       'front-shell':parts['front-shell'],'retaining-frame':parts['retaining-frame']}.items():
        f=out/(name+'.stl');b.mesh(shape).export(f)
        m=trimesh.load(f,force='mesh')
        if name not in ['old-centered-envelope','missed-envelope']:
            assert m.is_watertight and m.is_winding_consistent and m.is_volume,name
        assert abs(float(m.volume)-float(shape.volume()))<.002
        exported[name]={'sha256':sha(f),'volume_mm3':float(m.volume),'cad_components':len(shape.decompose()),
                        'watertight':bool(m.is_watertight),'winding_consistent':bool(m.is_winding_consistent),
                        'is_volume':bool(m.is_volume),'role':'diagnostic derived from old reference, not accepted' if name in ['old-centered-envelope','missed-envelope'] else 'inspection only'}
    # A dimension-derived point inside the first boss annulus and cable,
    # outside the old centered-width envelope, away from shoulder/root corners.
    x,z=center_at(4.5,cfg);point=[x,7.,z]
    radial=math.hypot(x-65,7-5)
    assert 1.1<radial<2.8 and 1.1<z<3.45
    independent={n:ray_inside(trimesh.load(out/(n+'.stl'),force='mesh'),point)
                 for n in ['front-shell','asymmetric-envelope','old-centered-envelope']}
    assert independent=={'front-shell':True,'asymmetric-envelope':True,'old-centered-envelope':False}
    cube=trimesh.creation.box(extents=[2,2,2])
    assert ray_inside(cube,[0,0,0]) and not ray_inside(cube,[3,0,0])
    assert all(sha(ROOT/p)==v for p,v in protected.items())
    report=dict(status='CONDITIONAL_FPC_CLEARANCE_REVIEW_NOT_RELEASED',release_ready=False,
      source_drawing='references/components/e-panel.pdf page 6; ER-TFT024IPS-3, no touch, Rev A 2021-12-21',
      wide_section_mm=[2.,13.5],narrow_section_mm=[13.5,27.],stiffener_section_mm=[22.,27.],
      width_mm={'wide':31.5,'tip':25.5,'one_sided_extra':6.},
      primary_offset_from_tip_center_mm=-3.,
      interpretation='Pin-1-side extension from front drawing; reference datums match existing layout; opposite side separately screened',
      root_tabs='0..2 mm full-width conservative envelope, not exact geometry',
      assumptions=['Tip lateral center from existing J4 at Y=24.36; actual panel FPC datum undimensioned',
                   'Root exit Z=2.65, unreinforced thickness=0.1, 4.05 mm bend radius are existing assumptions',
                   'Shoulder/root fillets not dimensioned; square envelope is conservative',
                   'No FPC force/stress, physical assembly, tolerance or manufacturer bend qualification',
                   'J4 is excluded as intended mating interface, not proven collision-free insertion'],
      material_path_mm=arc,missed_envelope_mm3=float(missing.volume()),
      analytic_envelope_volume_mm3=expected_volume,
      independent_stl_witness={'point_mm':point,'boss_radial_mm':radial,'inside':independent},
      comparisons=records,refinement=refinement,interior_witness_intersections=witness_hits,
      exports=exported,protected_sha256=protected,script_sha256=sha(Path(__file__)))
    (HERE/'review.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','missed_envelope_mm3','comparisons','refinement','interior_witness_intersections']},indent=2))


if __name__=='__main__':
    main()
