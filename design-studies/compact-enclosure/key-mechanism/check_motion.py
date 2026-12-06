#!/usr/bin/env python3
"""Separate kinematic/tolerance screen; report unproven cases as failures."""
import hashlib
import itertools
import json
import math
from pathlib import Path
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
D=json.loads((HERE/'design.json').read_text())


def closing_travel(pcb_z, switch_height, switch_travel, tip_z):
    return pcb_z-switch_height-tip_z+switch_travel


def vertical_hits(triangles,x,y,z0):
    a,b,c=triangles[:,0],triangles[:,1],triangles[:,2]
    den=(b[:,1]-c[:,1])*(a[:,0]-c[:,0])+(c[:,0]-b[:,0])*(a[:,1]-c[:,1])
    use=abs(den)>1e-10
    a,b,c,den=a[use],b[use],c[use],den[use]
    u=((b[:,1]-c[:,1])*(x-c[:,0])+(c[:,0]-b[:,0])*(y-c[:,1]))/den
    v=((c[:,1]-a[:,1])*(x-c[:,0])+(a[:,0]-c[:,0])*(y-c[:,1]))/den
    w=1-u-v
    z=u*a[:,2]+v*b[:,2]+w*c[:,2]
    return sorted(z[(u>=-1e-8)&(v>=-1e-8)&(w>=-1e-8)&(z>z0)])


def main():
    old=closing_travel(11.45,1.5,.25,9.4)
    current=closing_travel(11.45,1.5,.25,D['tip_z_mm'])
    assert abs(old-.8)<1e-8 and old>.2
    assert abs(current-.95)<1e-8
    s=D['return_spring']
    length0=D['spring_seat_z_mm']-D['flange_z_mm'][1]
    length1=length0-D['nominal_key_travel_mm']
    f0=(s['free_length_mm']-length0)*s['rate_N_per_mm']
    f1=(s['free_length_mm']-length1)*s['rate_N_per_mm']
    assert 0<f0<f1 and length1>s['solid_height_mm']
    assert D['stem_diameter_mm']<s['recommended_max_rod_mm']
    assert D['spring_chamber_mm']>=s['recommended_hole_mm']
    corners=[]
    for pz,h,t,tip_error,stop_error in itertools.product([11.3,11.6],[1.4,1.7],[.05,.35],[-.1,.1],[-.1,.1]):
        closing=closing_travel(pz,h,t,D['tip_z_mm']+tip_error)
        limit=1+stop_error
        corners.append({'pcb_z':pz,'switch_h':h,'switch_travel':t,'tip_error':tip_error,
                        'stop_error':stop_error,'closing_travel':closing,'stop_travel':limit,
                        'closes_before_stop':closing<=limit,'travel_after_closure':max(0,limit-closing)})
    missed=[x for x in corners if not x['closes_before_stop']]
    assert missed, 'Do not hide uncalibrated stack-up failures'
    # Independent mesh readback establishes the actual exported cap, flange,
    # tip and stop planes used above, rather than trusting configuration alone.
    meshes={n:trimesh.load(HERE/'stl'/f'{n}-assembly.stl',force='mesh')
            for n in ['key1','carrier1','rear','front']}
    key=meshes['key1']
    assert abs(key.bounds[0,2]-.1)<1e-5 and abs(key.bounds[1,2]-9.25)<1e-5
    assert np.allclose(key.bounds[:,:2],[[10,47.4],[18,54.0]],atol=1e-5)
    # Sample central load-bearing points around the pole; require the first
    # downward-facing stop surface to lie on the intended 3.2 mm plane.
    stop_points=[]
    for x,y in [(11,49),(17,49),(11,52),(17,52)]:
        z=vertical_hits(meshes['carrier1'].triangles,x,y,2.21)
        assert z and abs(z[0]-3.2)<1e-5,(x,y,z)
        stop_points.append([x,y,float(z[0])])
    nominal_guide_tilt=math.degrees(math.atan((.15+.1)/(7.0-3.2)))
    # The tip is below the last guide. Extrapolate the two-guide envelope to
    # the longest tested tip (9.65), then add PCB/carrier/placement offsets.
    tip_guide_float=.1+(9.65-8.2)*math.tan(math.radians(nominal_guide_tilt))
    placement_budget=sum([D['engineering_assumptions'][k] for k in
                         ['PCB_to_case_XY_error_mm','carrier_location_radial_play_mm','switch_placement_XY_error_mm']])
    offset=tip_guide_float+placement_budget
    assert nominal_guide_tilt<4 and offset>.3
    # Simple rectangular cantilever screen, not proof of printed anisotropic
    # strength. It exposes the stated load, length, E and support assumptions.
    F,E,L,b,t=20,2500,3.625,10.8,3
    stress=6*F*L/(b*t*t)
    deflection=4*F*L**3/(E*b*t**3)
    negatives=[]
    for label,ok in [
        ('original 0.2 mm motion never closes nominal switch',old<=.2),
        ('shortened spring chamber coils bind',1.2>s['solid_height_mm']),
        ('one fixed tip closes every tolerance corner',not missed),
        ('unqualified XY stack meets Panasonic offset',offset<=.3)]:
        assert not ok,label
        negatives.append(label)
    result={'status':'nominal_motion_screen_pass_with_explicit_tolerance_failures','release_ready':False,
       'old_checked_motion_mm':.2,'old_nominal_closing_travel_mm':old,
       'new_nominal_closing_travel_mm':current,'new_nominal_stop_travel_mm':1,
       'nominal_travel_after_closure_mm':1-current,
       'spring_lengths_rest_pressed_mm':[length0,length1], 'spring_force_rest_pressed_N':[f0,f1],
       'coil_bind_clearance_at_stop_mm':length1-s['solid_height_mm'],
       'spring_price_stock_rate_tolerance_and_friction_qualified':False,
       'tolerance_cases':len(corners),'cases_missing_closure':len(missed),
       'closing_travel_range_mm':[min(r['closing_travel'] for r in corners),max(r['closing_travel'] for r in corners)],
       'maximum_travel_after_closure_in_screen_mm':max(r['travel_after_closure'] for r in corners),
       'manufacturer_safe_overtravel_specified':False,
       'nominal_guide_tilt_bound_deg':nominal_guide_tilt,
       'conservative_alignment_screen_mm':offset,'recommended_alignment_mm':.3,
       'alignment_pass':False,'ray_checked_stop_points':stop_points,
       'stop_beam_screen':{'force_N':F,'E_MPa':E,'length_mm':L,'width_mm':b,'thickness_mm':t,
                           'stress_MPa':stress,'deflection_mm':deflection,'strength_qualification':False},
       'negative_cases_detected':negatives,
       'next_required':'Measure/locate PCB and carrier relative to switches; qualify spring, select tip/stop height against actual switch closure and approved overtravel, then force/return/endurance/drop tests.',
       'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in [Path(__file__),HERE/'design.json',HERE/'geometry-check.json',
                                 *[HERE/'stl'/f'{n}-assembly.stl' for n in meshes]]}}
    (HERE/'motion-check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='input_hashes'},indent=2))


if __name__=='__main__':main()
