"""Affected assembly checks and section-derived retainer beam sensitivity.

No force/drop/creep qualification is implied. Material properties and applied
loads are explicit assumptions; the real battery and printed parts are absent.
"""
from pathlib import Path
import json
import math
import itertools
import numpy as np
import trimesh
import manifold3d as md
import build as model

H=model.HERE;ROOT=model.ROOT;b=model.b


def from_mesh(path):
    mesh=trimesh.load(path,force='mesh')
    assert mesh.is_volume and mesh.is_watertight and mesh.is_winding_consistent
    shape=md.Manifold(md.Mesh64(np.asarray(mesh.vertices,dtype=np.float64),np.asarray(mesh.faces,dtype=np.uint64)))
    assert shape.status()==md.Error.NoError
    return mesh,shape


def integrate(v,x):return float(np.sum((v[:-1]+v[1:])*.5*np.diff(x)))


def section_properties(shape,y):
    section=shape.slice(float(y))
    area=first=second=0.
    for polygon in section.to_polygons():
        q=np.asarray(polygon,dtype=float).copy()
        # Rotated section coordinates are (X,-Z). Translate near the origin
        # to avoid subtracting large parallel-axis moments unnecessarily.
        q[:,0]-=18.5;q[:,1]+=13.4
        r=np.roll(q,-1,axis=0)
        cross=q[:,0]*r[:,1]-r[:,0]*q[:,1]
        area+=float(np.sum(cross)/2)
        first+=float(np.sum((q[:,1]+r[:,1])*cross)/6)
        second+=float(np.sum((q[:,1]**2+q[:,1]*r[:,1]+r[:,1]**2)*cross)/12)
    assert area>0 and abs(area-section.area())<1e-6
    inertia=second-first*first/area
    assert inertia>0
    return area,inertia


def beam_profile(shape,n=1001):
    rotated=shape.rotate((90.,0.,0.))
    length=48.5-5.2
    x=np.linspace(0.,length,n)
    values=np.array([section_properties(rotated,5.2+t) for t in x])
    return x,values[:,0],values[:,1]


def unit_fields(x,a,length):
    return np.where(x<=a,(length-a)/length*x,a/length*(length-x)),np.where(x<a,(length-a)/length,-a/length)


def deflection_profile(x,area,inertia,E,force,a,probe_positions):
    length=x[-1];G=E/(2*(1+.35));k=5/6
    moment,shear=unit_fields(x,a,length)
    result=[]
    for p in probe_positions:
        mp,vp=unit_fields(x,p,length)
        bending=force*integrate(moment*mp/(E*inertia),x)
        shear_def=force*integrate(shear*vp/(k*G*area),x)
        result.append((bending,shear_def))
    return np.array(result)


def fe_centre_displacement(length,inertias,E,force):
    n=len(inertias);ell=length/n;K=np.zeros((2*(n+1),2*(n+1)))
    element=np.array([[12,6*ell,-12,6*ell],[6*ell,4*ell**2,-6*ell,2*ell**2],
                      [-12,-6*ell,12,-6*ell],[6*ell,2*ell**2,-6*ell,4*ell**2]])
    for i,I in enumerate(inertias):
        ids=[2*i,2*i+1,2*i+2,2*i+3]
        K[np.ix_(ids,ids)]+=E*I/ell**3*element
    free=[i for i in range(len(K)) if i not in [0,2*n]]
    f=np.zeros(len(K));f[n]=force
    u=np.zeros(len(K));u[free]=np.linalg.solve(K[np.ix_(free,free)],f[free])
    return float(u[n])


def main():
    before=model.protected_hashes()
    geometry=json.loads((H/'geometry.json').read_text())
    assert before==geometry['protected_source_sha256']
    p,h,s,e,c,r,ntc=model.build()
    changed=['rear-shell','battery-retainer-1','battery-retainer-2']
    checks=[];fail=[]
    def pair(label,aa,bb,expected=False):
        ba=np.array(aa.bounding_box()).reshape(2,3);bbounds=np.array(bb.bounding_box()).reshape(2,3)
        vol=0. if np.any(np.minimum(ba[1],bbounds[1])-np.maximum(ba[0],bbounds[0])<=1e-7) else float((aa^bb).volume())
        assert math.isfinite(vol) and vol>=-1e-8
        row=dict(check=label,overlap_mm3=max(0.,vol),intentional=expected)
        checks.append(row)
        if vol>1e-4 and not expected:fail.append(row)
        return max(0.,vol)
    for n in changed:
        for other,solid in {**p,**h,**s,**e}.items():
            if n==other:continue
            intentional=n=='rear-shell' and other.startswith('battery-insert')
            pair(n+' / '+other,p[n],solid,intentional)
    for thickness,sensor in ntc.items():
        for name,solid in {**p,**h,**s,**e}.items():
            if name in ['battery','battery-growth']:continue
            pair('NTC at '+thickness+' / '+name,sensor,solid)
    rear_group=p['rear-shell']+p['battery-retainer-1']+p['battery-retainer-2']+e['battery-growth']+ntc['6.36']
    for n,solid in h.items():
        if n.startswith('battery-'):rear_group+=solid
    for t in np.linspace(0,25,101):
        moving=rear_group.translate((0,0,float(t)))
        for name,solid in {**p,**e}.items():
            if name in changed or name in ['battery','battery-growth','antenna','FPC']:continue
            pair(f'rear closure {t:.2f} / '+name,moving,solid)
        pair(f'battery insertion {t:.2f}',e['battery-growth'].translate((0,0,-float(t))),p['rear-shell'])
        for name in changed[1:]:
            moved=p[name].translate((0,0,-float(t)))
            pair(f'{name} insertion {t:.2f} / rear',moved,p['rear-shell'])
            pair(f'{name} insertion {t:.2f} / cell',moved,e['battery-growth'])
    for x,y in b.MOUNTS:
        pair(f'rear driver {x},{y}',b.post(x,y,20.21,.85,20),p['rear-shell'])
    plug=b.C.square((8.8,1.8)).translate((33.6,9.)).offset(1.5,circular_segments=48).extrude(3.2).rotate((90,0,90)).translate((-2,0,0))
    pair('USB overmold gauge',plug,p['rear-shell'])
    meshes={}
    for n in changed:
        path=H/'inspection-stl'/(n+'-assembly.stl');m,solid=from_mesh(path)
        assert model.sha(path)==geometry['parts'][n]['assembly_sha256']
        assert len(solid.decompose())==1 and abs(solid.volume()-p[n].volume())<.05
        _,print_solid=from_mesh(H/'inspection-stl'/(n+'-print-orientation.stl'))
        assert abs(print_solid.bounding_box()[2])<1e-5
        meshes[n]=dict(sha256=model.sha(path),watertight=True,connected=True)
    _,rear_mesh=from_mesh(H/'inspection-stl/rear-shell-assembly.stl')
    floor_z=23.5+model.DEPTH_INCREASE
    floor=b.box(1.2,1.2,floor_z+.0001,68.1,58.2,2.3998)
    for x,y in b.MOUNTS:floor-=b.post(x,y,floor_z-.1,2.16,3.)
    missing=float((floor-rear_mesh).volume());assert missing<1e-5
    # Same screw lengths/seats/insert positions; rear floor moved backwards.
    _,barsource=from_mesh(H/'inspection-stl/battery-retainer-1-assembly.stl')
    oldparts,_,_,_,_=b.build()
    profiles={}
    for label,solid in [('R2',oldparts['battery-retainer-1']),('candidate',p['battery-retainer-1']),('candidate_STL',barsource)]:
        x,A,I=beam_profile(solid)
        profiles[label]=(x,A,I)
    assert np.allclose(profiles['candidate'][1],profiles['candidate_STL'][1],atol=2e-4)
    assert np.allclose(profiles['candidate'][2],profiles['candidate_STL'][2],atol=4e-4)
    length=x[-1]
    # Cross-check integration and beam element implementation using a known
    # uniform rectangular beam before evaluating the actual varying sections.
    I0=12*2.4**3/12;E0=1000.;F0=10.
    m,_=unit_fields(x,length/2,length)
    analytical=F0*length**3/(48*E0*I0)
    numerical=F0*integrate(m*m/(E0*I0),x)
    fe_constant=fe_centre_displacement(length,np.full(100,I0),E0,F0)
    assert abs(numerical/analytical-1)<3e-6 and abs(fe_constant/analytical-1)<1e-6
    beam=[]
    probes=np.linspace(0,length,101)
    for label in ['R2','candidate']:
        x,A,I=profiles[label]
        for E,force,fraction in itertools.product([500.,1000.,2000.,3000.],[1.,3.,10.],[.1,.25,.5,.75,.9]):
            a=length*fraction
            values=deflection_profile(x,A,I,E,force,a,probes)
            total=values.sum(axis=1);j=int(np.argmax(total))
            beam.append(dict(design=label,E_assumed_MPa=E,load_N=force,load_fraction=fraction,
                max_deflection_mm=float(total[j]),max_at_mm=float(probes[j]),
                bending_at_max_mm=float(values[j,0]),shear_at_max_mm=float(values[j,1]),
                nominal_PCB_gap_mm=.75,combined_dimensional_allowance_mm=.3,
                residual_gap_mm=.75-.3-float(total[j])))
    xc,Ac,Ic=profiles['candidate']
    mids=(np.arange(100)+.5)*length/100
    fe_variable=fe_centre_displacement(length,np.interp(mids,xc,Ic),500.,10.)
    centre=next(row for row in beam if row['design']=='candidate' and row['E_assumed_MPa']==500 and row['load_N']==10 and row['load_fraction']==.5)
    bending=deflection_profile(xc,Ac,Ic,500.,10.,length/2,np.array([length/2]))[0,0]
    assert abs(fe_variable/bending-1)<.01,(fe_variable,bending)
    worst_candidate=max(r['max_deflection_mm'] for r in beam if r['design']=='candidate')
    residual_target=.20
    assert .75-.3-worst_candidate>=residual_target,('Proposed margin target not met',worst_candidate)
    assert model.protected_hashes()==before
    result=dict(status='FAIL' if fail else 'GEOMETRY SCREEN COMPLETE; MECHANICAL SENSITIVITY ONLY',
        geometric_checks=len(checks),unexpected_intersections=fail,checks=checks,meshes=meshes,
        floor_missing_volume_mm3=missing,beam_cases=beam,
        beam_verification=dict(constant_analytic_mm=analytical,constant_integral_mm=numerical,
            constant_finite_element_mm=fe_constant,variable_finite_element_mm=fe_variable,
            variable_energy_bending_mm=bending,section_samples=len(x),mesh_sections_agree=True),
        PCB_gap_mm=.75,battery_growth_gap_mm=.34,minimum_thin_battery_guide_overlap_mm=1.,
        required_residual_gap_in_assumed_load_screen_mm=residual_target,
        fasteners=dict(unchanged=True,bar_screw='M2x6 socket cap, four',insert='CNC Kitchen TC-M2x3.0, four',
                       screw_tip_gap_nominal_mm=.7,blind_hole_floor_thickness_mm=3.8+model.DEPTH_INCREASE),
        protected_source_sha256=before,source_sha256={str(H/'build.py'):model.sha(H/'build.py'),
            str(Path(__file__)):model.sha(Path(__file__)),str(H/'geometry.json'):model.sha(H/'geometry.json')},
        limitations=['No actual battery selected; same maximum-body and assumed growth envelopes retained.',
            'No printed strength, torque, insert pullout, creep, impact/drop or fatigue testing.',
            'Beam model assumes homogeneous material, simple supports at screw axes and a load along the bar centreline; no plate torsion/local joint compliance.',
            'E=500..3000 MPa, nu=.35 and shear factor 5/6 are assumptions, not measured filament properties.',
            'No slicer/infill equivalence to this solid-section model established.',
            'Attached wires, service loops and connector mating remain unqualified.',
            'Annular key activation/calibration limitation remains; no complete enclosure release.'],release_ready=False)
    (H/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(status=result['status'],checks=len(checks),unexpected=fail,
        worst_R2=max((r for r in beam if r['design']=='R2'),key=lambda r:r['max_deflection_mm']),
        worst_candidate=max((r for r in beam if r['design']=='candidate'),key=lambda r:r['max_deflection_mm']),
        beam_verification=result['beam_verification'])),flush=True)
    assert not fail


if __name__=='__main__':
    try:main()
    except Exception as exc:
        (H/'validation-error.json').write_text(json.dumps(dict(status='ERROR',error=str(exc),release_ready=False),indent=2)+'\n')
        raise
