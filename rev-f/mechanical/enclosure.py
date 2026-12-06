#!/usr/bin/env python3
"""Draft shell solids and cable/PCB/panel/battery envelope checks.

Outputs are design samples, not an accepted enclosure. Key return/retention,
motor clamping, exact battery, screws and the complete placed PCBA remain open.
"""
import hashlib,json,math
from pathlib import Path
import manifold3d as md
import numpy as np
import trimesh
from shapely.geometry import LineString
from shapely.geometry.polygon import orient
from layout import derive
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
M,C=md.Manifold,md.CrossSection

def box(x,y,z,w,h,t):return M.cube((w,h,t)).translate((x,y,z))
def post(x,y,z,r,h):return M.cylinder(h,r,circular_segments=48).translate((x,y,z))
def rounded(w,h,r,z,t,inset=0):
    points=[]
    for x,y,start in [(w-r,h-r,0),(r,h-r,90),(r,r,180),(w-r,r,270)]:
        for a in np.linspace(start,start+90,13):
            points.append([x+(r-inset)*math.cos(math.radians(a)),y+(r-inset)*math.sin(math.radians(a))])
    return C([points]).extrude(t).translate((0,0,z))

def mesh(solid):
    m=solid.to_mesh()
    return trimesh.Trimesh(vertices=np.array(m.vert_properties)[:,:3],faces=np.array(m.tri_verts),process=False)

def build(c):
    g=derive(c);s=c['case'];w,h,t,wall,split=[s[k] for k in ['width','height','depth','wall','split_z']]
    front=rounded(w,h,3,0,split)-rounded(w,h,3,wall,split+1,wall)
    px,py,pz=c['panel']['origin'];pw,ph,pt=c['panel']['size'];ax,ay=c['panel']['active_offset'];aw,ah=c['panel']['active_size']
    front-=box(px+ax-.5,py+ay-.5,-1,aw+1,ah+1,wall+2)
    for n in range(1,5):
        x,y=c['anchors']['K'+str(n)]['xy'];front-=box(x-3.2,y-3.2,-1,6.4,6.4,wall+2)
    # Edge stops; no glass compression. Panel retention still needs the real
    # adhesive/gasket and sample. No right-edge stop in the FPC exit corridor.
    for x in [30,60]:front+=box(x,py-1.5,wall,8,1.2,3.1)
    for x in [30,41]:front+=box(x,py+ph+.3,wall,7,1.2,3.1)
    for y in [6,39]:front+=box(px-1.5,y,wall,1.2,5,3.1)
    front+=box(px+pw+.3,40,wall,1.2,4,3.1)
    for x,y in c['pcb']['mounts']:
        front+=post(x,y,wall,c['pcb']['front_post_radius'],g['pcb_front_z']-wall)
        front-=post(x,y,3,.8,g['pcb_front_z']-3+.2)
    rear=rounded(w,h,3,split,t-split)-rounded(w,h,3,split-.1,t-wall-split+.1,wall)
    # Shallow locating tongue, .2 mm radial nominal clearance.
    rear+=rounded(w,h,3,split-.8,1.6,1.4)-rounded(w,h,3,split-.9,1.8,2.2)
    rear+=rounded(w,h,3,split,.8,.9)-rounded(w,h,3,split-.1,1,2.2)
    # The upper LCD stops intersect a continuous locating tongue. Relieve the
    # tongue around those stops, retaining .25 mm nominal XY clearance.
    for x in [30,60]:rear-=box(x-.25,py-1.75,split-1,8.5,1.7,2.3)
    for x,y in c['pcb']['mounts']:rear-=post(x,y,split-1,2.75,g['pcb_front_z']+.25-(split-1))
    # Open-at-seam USB window; exact overmold and connector datum pending.
    rear-=box(44,h-2.5,split-.2,16,4,11.5-split+.2)
    for x,y in c['pcb']['mounts']:
        z=g['pcb_front_z']+c['pcb']['thickness']
        rear+=post(x,y,z,c['pcb']['rear_post_radius'],t-wall-z+.1)
        rear-=post(x,y,z-.1,1.2,t-z+.2)
        rear-=post(x,y,t-1.6,2.15,1.8)
    # Provisional battery rails, open for leads; no exact pack selected.
    for x in [20.5,84.7]:
        for y in [14,29]:rear+=box(x,y,11.1,.8,8,t-wall-11.1+.1)
    for x in [30,63]:rear+=box(x,6.5,11.1,13,.8,t-wall-11.1+.1)
    rear+=box(30,42.7,11.1,13,.8,t-wall-11.1+.1)
    pcb=C([c['pcb']['outline']]).extrude(c['pcb']['thickness']).translate((0,0,g['pcb_front_z']))
    for x,y in c['pcb']['mounts']:pcb-=post(x,y,g['pcb_front_z']-.1,1.2,c['pcb']['thickness']+.2)
    panel=box(px,py,pz,pw,ph,pt)
    b=c['battery_envelope'];battery=box(*b['origin'],*b['size'])
    # Conservative full-width unreinforced ribbon; reinforced end handled as a
    # separate envelope. This does not model copper/adhesive stress.
    poly=orient(LineString(g['flex_centerline_xz']).buffer(.05,cap_style=2,join_style=1))
    flex=C([list(poly.exterior.coords)[:-1]]).extrude(c['flex']['wide_width']).rotate((90,0,0)).translate((0,g['j4_origin'][1]+12.75,0))
    end=box(g['tip_x'],g['j4_origin'][1]-12.75,g['root'][2]+2*c['flex']['fold_radius']-.15,5,25.5,.3)
    flex+=end
    return c,g,{'front':front,'rear':rear,'pcb_envelope':pcb,'panel_envelope':panel,'battery_envelope':battery,'flex_envelope':flex}

def main():
    c=json.loads((HERE/'layout.json').read_text());c,g,parts=build(c)
    out=HERE/'draft-stl';out.mkdir(exist_ok=True)
    records={}
    for name,solid in parts.items():
        m=mesh(solid)
        assert m.is_watertight and m.is_winding_consistent and m.volume>0,(name,'invalid mesh')
        count=len(solid.decompose())
        assert count==1,(name,'disconnected bodies',count)
        m.export(out/(name+'-assembly.stl'))
        if name in ['front','rear']:
            bed=m.copy()
            if name=='rear':bed.apply_transform(trimesh.transformations.rotation_matrix(math.pi,[1,0,0]))
            bed.apply_translation(-bed.bounds[0]);bed.export(out/(name+'-print.stl'))
        records[name]={'watertight':True,'connected_bodies':count,'volume_mm3':float(m.volume),'bounds_mm':m.bounds.tolist()}
    checks=[]
    for one,two in [('front','rear'),('front','panel_envelope'),('front','pcb_envelope'),('front','battery_envelope'),('front','flex_envelope'),
                    ('rear','panel_envelope'),('rear','pcb_envelope'),('rear','battery_envelope'),('rear','flex_envelope'),('pcb_envelope','battery_envelope')]:
        volume=(parts[one]^parts[two]).volume()
        checks.append({'one':one,'two':two,'intersection_mm3':volume})
        assert volume<1e-5,(one,two,'collision',volume)
    report={'status':'draft_shell_mesh_and_nominal_envelope_checks_pass','release_ready':False,
        'parts':records,'nominal_intersections':checks,
        'remaining':['Complete populated PCB collision check and all tolerances','Exact protected battery and lead routing','Four key caps, guided travel and return','Motor clamp and rotating clearance','Screw specification, torque and coupon','LCD adhesive/gasket retention and real FPC/latch trial','Slicing and first-layer/support inspection','Physical print fit and closed-case RF'],
        'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HERE/'layout.py',HERE/'layout.json']},
        'output_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob('*.stl'))}}
    (HERE/'enclosure-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'parts':len(parts),'nominal_collision_pairs':len(checks),'release_ready':False},indent=2))

if __name__=='__main__':main()
