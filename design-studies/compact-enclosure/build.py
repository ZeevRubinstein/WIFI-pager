#!/usr/bin/env python3
"""Compact fit prototypes. Geometry checks do not qualify hardware or printing.

Run with .tools/geometry/bin/python. Sources and assumptions are emitted with
every result. PCB placement is shared with the native compact-radio candidate.
"""
import copy, hashlib, json, math, sys
from pathlib import Path
import manifold3d as md
import numpy as np
import trimesh
from shapely.geometry import LineString
from shapely.geometry.polygon import orient

HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'rev-f/mechanical'))
from layout import derive
from enclosure import box,post,rounded,mesh
M,C=md.Manifold,md.CrossSection
RADIO=HERE.parent/'compact-radio'

def tube_xz(points,width,cy,thickness=.1):
    poly=orient(LineString(points).buffer(thickness/2,cap_style=2,join_style=1))
    return C([list(poly.exterior.coords)[:-1]]).extrude(width).rotate((90,0,0)).translate((0,cy+width/2,0))

def union(items):
    out=M()
    for s in items:out+=s
    return out

def key(x,y,tip_z=9.4):
    # Separate captured plunger sample. The switch supplies return; final force,
    # tolerances, compliance and overload stop require the real switch coupon.
    s=box(x-3,y-3,-.6,6,6,1.8)+box(x-4,y-3.7,1.2,8,7.4,1)
    s+=post(x,y,2.1,1,tip_z-2.1-.5)
    s+=post(x,y,tip_z-.6,.5,.6)
    return s

def build():
    c=json.loads((RADIO/'mechanical-layout.json').read_text())
    cfg=json.loads((RADIO/'mechanical-inputs.json').read_text());g=derive(c)
    s=c['case'];w,h,depth,wall,split=[s[k] for k in ['width','height','depth','wall','split_z']]
    zpcb=g['pcb_front_z'];back=zpcb+c['pcb']['thickness']
    px,py,pz=c['panel']['origin'];pw,ph,pt=c['panel']['size'];ax,ay=c['panel']['active_offset'];aw,ah=c['panel']['active_size']
    front=rounded(w,h,3,0,split)-rounded(w,h,3,wall,split+1,wall)
    front-=box(px+ax-.5,py+ay-.5,-1,aw+1,ah+1,wall+2)
    keys={}
    for n in range(1,5):
        x,y=c['anchors']['K'+str(n)]['xy']
        front-=box(x-3.2,y-3.2,-1,6.4,6.4,wall+2)
        # Lateral guides. No unqualified snap roof / overload-stop claim.
        for dx in [-5,4.2]:front+=box(x+dx,y-3.4,wall,.8,6.8,3.2)
        keys['key'+str(n)]=key(x,y)
    for x in [12,38]:front+=box(x,py-1.5,wall,8,1.2,3.1)
    for x in [20,34]:front+=box(x,py+ph+.3,wall,3.5,1.2,3.1)
    for y in [6,35]:front+=box(px-1.5,y,wall,1.2,5,split-wall)
    for x,y in c['pcb']['mounts']:
        front+=post(x,y,wall,2.5,zpcb-wall)
        front-=post(x,y,3,.8,zpcb-3+.2)
    # Motor's stationary boot rests against a removable foam pad, away from
    # the spinning counterweight. Roof joins H3, not the display glass.
    front+=box(55.1,40.3,4.15,9.7,6.8,1.0)
    front+=box(62,46.3,4.15,4,5,1.0)
    front+=box(55.1,40.3,5.1,9.7,.6,3.6)
    front+=box(55.1,46.5,5.1,9.7,.6,3.6)
    front+=box(64.2,40.3,5.1,.6,6.8,3.6)
    # The cradle bridge joins H3; bore after adding it so it cannot occlude
    # the blind pilot or leave an enclosed cavity in the printed post.
    for x,y in c['pcb']['mounts']:front-=post(x,y,3,.8,zpcb-3+.2)
    rear=rounded(w,h,3,split,depth-split)-rounded(w,h,3,split-.1,depth-wall-split+.1,wall)
    # Correct side-opening location; overmold opening is an engineering
    # 12.5 x 5.8 mm reservation, not a guarantee for every USB cable.
    rear-=box(-1,31.75,zpcb-4.4,4,12.5,5.8)
    for x,y in c['pcb']['mounts']:
        rear+=post(x,y,back,2.8,depth-wall-back+.1)
        rear-=post(x,y,back-.1,1.2,depth-back+.2)
        rear-=post(x,y,depth-1.8,2.15,2)
    # Rear-wall adhesive leaves a growth reservation toward the PCB. This is
    # neither a selected adhesive nor a manufacturer swelling qualification.
    bx,by,_=cfg['battery_origin_mm'];bw,bh,bt=cfg['battery_maximum_mm']
    battery_back=depth-wall-.3;battery_front=battery_back-bt
    grow=bt*cfg['battery_thickness_reservation_factor']
    for x in [bx-1.2,bx+bw+.4]:
        for y in [by+7,by+23]:rear+=box(x,y,back+.5,.8,6,depth-wall-back-.4)
    for x in [12,49]:
        rear+=box(x,by-1.2,back+.5,9,.8,depth-wall-back-.4)
        rear+=box(x,by+bh+.6,back+.5,9,.8,depth-wall-back-.4)
    pcb=C([c['pcb']['outline']]).extrude(c['pcb']['thickness']).translate((0,0,zpcb))
    for x,y in c['pcb']['mounts']:pcb-=post(x,y,zpcb-.1,1.2,c['pcb']['thickness']+.2)
    panel=box(px,py,pz,pw,ph,pt)
    tx,ty,tz=c['panel']['size_tolerance'];panel_max=box(px-tx,py-ty,pz,pw+2*tx,ph+2*ty,pt+tz)
    battery=box(bx,by,battery_front,bw,bh,bt)
    battery_space=box(bx-.2,by-.2,battery_back-grow,bw+.4,bh+.4,grow)
    pts=copy.deepcopy(g['flex_centerline_xz']);pts[-1][0]+=c['flex']['stiffener_length']
    flex=tube_xz(pts,c['flex']['wide_width'],g['j4_origin'][1])
    # The final 5 mm is the narrower reinforced end. Its shoulder position is
    # an explicit drawing interpretation pending the real panel sample.
    tip=box(g['tip_x'],g['j4_origin'][1]-12.75,g['root'][2]+2*c['flex']['fold_radius']-.15,5,25.5,.3)
    flex+=tip
    entries=json.loads((RADIO/'placement-export.json').read_text())['entries']
    heights={'U1':5.85,'J1':6.6,'J2':3.2,'J3':3.5,'J4':2.2,'L1':2.2,'M1':6.0,'D3':3.0}
    components={};height_records=[]
    for e in entries:
        r=e['ref'];a,b,d,f=e['courtyard_bbox']
        if r.startswith('H'):continue
        ht=heights.get(r,1.7 if r.startswith('K') else .25 if r.startswith('TP') else 2.2)
        if r=='M1':
            body=box(55,41.1,zpcb-6,8.9,5.2,6)
            weight=M.cylinder(3.8,2.6,circular_segments=48).rotate((0,90,0)).translate((50.5,43.7,zpcb-3.2))
            comp=body+weight
        elif r.startswith('K'):
            x,y=e['at'][:2]
            comp=box(x-2.65,y-2.65,zpcb-1.0,5.3,5.3,1.0)+post(x,y,zpcb-ht,1.3,ht)
        else:comp=box(a,b,zpcb-ht,d-a,f-b,ht)
        components[r]=comp
        height_records.append({'ref':r,'height_screen_mm':ht,'basis':
          'Manufacturer 6.4 mm plus 0.2 engineering margin' if r=='J1' else
          'Working 5.8 +/-0.2 mm; spring force not provided' if r=='M1' else
          '3.35 module +2.3 plug +0.2 assembly reservation; exact mated datum unqualified' if r=='U1' else
          'Manufacturer switch height maximum 1.7 mm; body proxy 1.0 mm' if r.startswith('K') else
          'Conservative package-family clearance screen; full toleranced manufacturer CAD not qualified'})
    foam=box(55.2,41.0,5.15,8.5,5.4,.8)
    thermistor=box(33.5,44.7,17.0,3,3,3)
    antenna=box(28,1.2,15,6.5,2.1,4.7)
    parts={'front':front,'rear':rear,**keys,'pcb-envelope':pcb,'panel-envelope':panel,
           'battery-envelope':battery,'flex-envelope':flex,'component-envelopes':union(components.values()),
           'motor-pad-envelope':foam,'thermistor-reservation':thermistor,'antenna-reservation':antenna}
    extras={'panel_max':panel_max,'battery_space':battery_space,'components':components,
            'height_records':height_records,'cfg':cfg,'derived':g,'battery_front':battery_front,
            'battery_growth_front':battery_back-grow}
    return c,parts,extras

def main():
    c,parts,e=build();out=HERE/'prototype-stl';out.mkdir(exist_ok=True)
    checks=[];failures=[]
    def pair(label,a,b):
        v=max(0.,float((a^b).volume()));r={'pair':label,'intersection_mm3':v};checks.append(r)
        if v>1e-5:failures.append(r)
    pair('front / rear',parts['front'],parts['rear'])
    for shell in ['front','rear']:
        for name in ['pcb-envelope','flex-envelope','thermistor-reservation','antenna-reservation']:
            pair(shell+' / '+name,parts[shell],parts[name])
        pair(shell+' / panel maximum',parts[shell],e['panel_max'])
        pair(shell+' / battery growth reservation',parts[shell],e['battery_space'])
        for ref,comp in e['components'].items():pair(shell+' / '+ref,parts[shell],comp)
    pair('PCB / battery growth reservation',parts['pcb-envelope'],e['battery_space'])
    # A metal-nose access gauge, not a selected cable or universal overmold.
    usb_probe=box(-4,33.2,e['derived']['pcb_front_z']-3.0,8.5,9.6,2.8)
    for shell in ['front','rear']:pair('USB access gauge / '+shell,usb_probe,parts[shell])
    for ref,comp in e['components'].items():
        pair('panel maximum / '+ref,e['panel_max'],comp)
        if ref!='J4':pair('flex / '+ref,parts['flex-envelope'],comp)
    for name in ['key1','key2','key3','key4']:
        for travel in [0,.2]:
            k=parts[name].translate((0,0,travel))
            for shell in ['front','rear']:pair(name+f' at {travel} / '+shell,k,parts[shell])
            pair(name+f' at {travel} / panel',k,e['panel_max'])
            for ref,comp in e['components'].items():pair(name+f' at {travel} / '+ref,k,comp)
    faults=[]
    def reject(label,a,b):
        volume=float((a^b).volume())
        assert volume>1e-4,('Failed to detect deliberate interference',label,volume)
        faults.append({'fault':label,'detected_intersection_mm3':volume})
    reject('Former 9.35 mm PCB stack: J1 into display',e['components']['J1'].translate((0,0,-2.1)),e['panel_max'])
    reject('Former 9.35 mm PCB stack: motor into display',e['components']['M1'].translate((0,0,-2.1)),e['panel_max'])
    reject('8.5 mm battery intrudes into PCB',box(4,9,12,62.3,35.3,8.5),parts['pcb-envelope'])
    reject('Key guide offset by 0.5 mm',parts['key1'].translate((.5,0,0)),parts['front'])
    reject('USB side opening omitted',usb_probe,box(0,31.75,7.05,1.2,12.5,5.8))
    reject('Old asymmetric full-width FPC centering',parts['flex-envelope'].translate((0,-3,0)),parts['front'])
    # A small material/clearance coupon is useful before any full case print.
    coupon=box(0,0,0,50,25,1.2)
    for x,width in [(10,6.2),(25,6.4),(40,6.6)]:coupon-=box(x-width/2,8-width/2,-.1,width,width,1.4)
    for x,diam in [(8,1.5),(20,1.6),(32,1.7),(44,1.8)]:
        coupon+=post(x,19,1.1,2.5,6.1)
        coupon-=post(x,19,2.4,diam/2,5)
    parts['clearance-coupon']=coupon
    records={}
    for name,solid in parts.items():
        m=mesh(solid);bodies=len(solid.decompose())
        assert m.is_watertight and m.is_winding_consistent and m.volume>0,(name,'mesh topology')
        if name in ['front','rear','key1','key2','key3','key4','clearance-coupon']:assert bodies==1,(name,bodies)
        m.export(out/(name+'-assembly.stl'))
        if name in ['front','rear','key1','clearance-coupon']:
            bed=m.copy()
            if name=='rear':bed.apply_transform(trimesh.transformations.rotation_matrix(math.pi,[1,0,0]))
            bed.apply_translation(-bed.bounds[0]);bed.export(out/(name+'-print.stl'))
        records[name]={'watertight':True,'connected_bodies':bodies,'volume_mm3':float(m.volume),'bounds_mm':m.bounds.tolist()}
    sections=[]
    for y in [24.36,43.7,50.7]:
        layers=[]
        for name in ['front','rear','panel-envelope','pcb-envelope','battery-envelope',
                     'component-envelopes','flex-envelope','motor-pad-envelope','key1','key2','key3','key4']:
            polys=parts[name].rotate((90,0,0)).slice(y).to_polygons()
            layers.append({'part':name,'polygons_x_minus_z':[np.array(p).tolist() for p in polys]})
        sections.append({'y_mm':y,'layers':layers})
    (HERE/'sections.json').write_text(json.dumps(sections)+'\n')
    files=[Path(__file__),RADIO/'mechanical-layout.json',RADIO/'mechanical-inputs.json',RADIO/'placement-export.json',
      ROOT/'rev-f/mechanical/layout.py',ROOT/'rev-f/mechanical/enclosure.py',
      ROOT/'references/shortlist/Adafruit258-PKCELL-503562.pdf',ROOT/'references/shortlist/JST-PH.pdf',
      ROOT/'references/shortlist/Panasonic-EVQPL.pdf',ROOT/'references/shortlist/KOTL-Z4TH3B0791626.pdf']
    report={'status':'prototype_geometry_screen_pass' if not failures else 'prototype_geometry_findings',
      'release_ready':False,'case_mm':[70.5,56,22],'parts':records,'checks':checks,'findings':failures,
      'injected_interferences_detected':faults,
      'height_screens':e['height_records'],'pcb_front_z_mm':e['derived']['pcb_front_z'],
      'battery_max_front_z_mm':e['battery_front'],'battery_growth_space_front_z_mm':e['battery_growth_front'],
      'scope':'Generated mesh validity and proxy-envelope intersections. Does not certify all component tolerances, assembly sequence, electrical operation, RF, printing or force.',
      'remaining':['Exact available protected battery, connector polarity, Israel delivery, adhesive and growth allowance',
        'Antenna exact assembly/revision, coax route and RF trial; antenna box is a reservation',
        'Battery/NTC harness route and bend radii through the reserved PCB notch',
        'Motor foam selection, spring contact compression/force and rotating test',
        'Key force/travel/compliance/overload stop; current loose plungers are fit samples only',
        'Exact screws, pilot-hole coupon, torque and drop/creep tests',
        'LCD retention adhesive, FPC shoulder/root dimensions and real latch trial',
        'Slicing, support review and physical print fit; no print settings qualified'],
      'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
      'output_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob('*.stl'))}}
    (HERE/'check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'parts':len(parts),'intersection_checks':len(checks),'findings':failures},indent=2))
    if failures:raise SystemExit(1)

if __name__=='__main__':main()
