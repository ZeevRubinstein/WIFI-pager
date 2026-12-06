#!/usr/bin/env python3
"""R2 WORK IN PROGRESS around immutable compact PCB geometry.

Only assembly-r2 is written. No print release is implied by geometry export.
"""
import hashlib, importlib.util, json, math, sys
from pathlib import Path
import manifold3d as md
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent; BASE=HERE.parent; ROOT=BASE.parents[1]
sys.path.insert(0,str(ROOT/'rev-f/mechanical'))
from enclosure import box,post,rounded,mesh
spec=importlib.util.spec_from_file_location('old_enclosure',BASE/'build.py')
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
M,C=md.Manifold,md.CrossSection
DEPTH=25.9; HEIGHT=60.6; WIDTH=70.5; SKIN=1.2; BACK_INNER=23.5
FRAME_SEAT=3.45; FRAME_TOP=5.45; PCB_Z=11.45; KEY_Y=50.7; STOP_Y=55.7
MOUNTS=[(65,5),(7,49),(65,50.5)]
WEAR_Z=2.8+.132+.254
BATTERY_BAR_X=[18.5,53.0]
BATTERY_BAR_Y=[5.2,48.5]
BAR_FRONT=13.4; BAR_THICK=2.4; BAR_SEAT=17.4

def hexagon(x,y,z,af,h):
    return C([[(x+af/math.sqrt(3)*math.cos(a),y+af/math.sqrt(3)*math.sin(a))
               for a in np.arange(6)*math.pi/3+math.pi/6]]).extrude(h).translate((0,0,z))

def outer(z,h):
    return rounded(WIDTH+1.2,HEIGHT+1.2,3.6,z,h).translate((-.6,-.6,0))

def rbox(x,y,z,w,h,t,r=.8):
    return C.square((w-2*r,h-2*r)).translate((x+r,y+r)).offset(r,circular_segments=24).extrude(t).translate((0,0,z))

def key(x,number):
    y=KEY_Y
    s=rbox(x-3,y-3,-.6,6,6,1.8,.35)
    s+=rbox(x-4,y-3.3,1.2,8,6.6,2,.5)
    # A broad 2 mm thick tail carries the adjustable stop load.
    s+=rbox(x-3, y,1.2,6,6.2,2,.6)
    s+=post(x,y,3.1,.95,5.65)
    profile=[[0,8.65],[.5,8.65],[.5,9.2]]
    profile += [[.3+.2*math.cos(a),9.2+.2*math.sin(a)] for a in np.linspace(0,math.pi/2,9)[1:]]
    profile += [[0,9.4]]
    s+=C([profile]).revolve(48).translate((x,y,0))
    # Raised tactile dots are recessed into the face instead of separate islands.
    for n in range(number):
        s-=post(x+(n-(number-1)/2)*1.0,y,-.65,.25,.4)
    s-=box(x-1.6,STOP_Y-1.1,2.8,3.2,2.2,.6)
    return s

def build():
    c,prev,e=old.build()
    native=json.loads((HERE/'native-pcb-envelopes.json').read_text())
    # Use the union of both current boards' courtyard footprints, not the
    # obsolete unrouted placement snapshot. Heights retain documented margins.
    for vendor,record in native['boards'].items():
        assert hashlib.sha256((ROOT/record['path']).read_bytes()).hexdigest()==record['sha256']
        for item in record['entries']:
            ref=item['ref']
            if ref.startswith('H') or ref=='M1' or ref.startswith('K'):continue
            a,y,d,f=item['courtyard_bbox'];old_bounds=e['components'][ref].bounding_box()
            current=box(a,y,old_bounds[2],d-a,f-y,old_bounds[5]-old_bounds[2])
            if vendor=='jlc':e['components'][ref]=current
            else:e['components'][ref]+=current
    front=outer(-.6,4.1)-rounded(WIDTH,HEIGHT,3,1.2,3.4,1.2)
    px,py,pz=c['panel']['origin'];pw,ph,pt=c['panel']['size']
    ax,ay=c['panel']['active_offset'];aw,ah=c['panel']['active_size']
    front-=rbox(px+ax-.5,py+ay-.5,-1,aw+1,ah+1,3,.7)
    for i in range(1,5):
        x,y=c['anchors'][f'K{i}']['xy']
        front-=rbox(x-3.2,y-3.2,-1,6.4,6.4,3,.45)
        for dx in [-5.4,4.2]:front+=box(x+dx,y-3.6,1.2,1.2,10.1,2.15)
        front+=box(x-4.2,y-4.5,1.2,8.4,1.0,2.15)
        front+=box(x-4.2,57.3,1.2,8.4,1.1,2.15)
    # Only lateral LCD stops; the retained frame and specified transfer film
    # provide actual retention, without clamping the active glass.
    for x in [12,38]:front+=box(x,1.4,1.2,8,1.2,2.4)
    for x in [20,34]:front+=box(x,46.0,1.2,3.5,1.2,2.4)
    for y in [6,35]:front+=box(.4,y,1.2,1.2,5,2.15)
    for x,y in MOUNTS:
        front+=M.cylinder(1.0,4.0,2.8,circular_segments=64).translate((x,y,.2))
        front+=post(x,y,1.1,2.8,FRAME_SEAT-1.1)
        front-=post(x,y,-1,1.1,6.6)
        front-=post(x,y,-1,2.15,2.18) # Head seat is in the solid front skin at Z=1.2.
    # Broad low registration lugs, with matching relieved sockets in the rear.
    locs=[(33.5,57.6,3,2.0)]
    for x,y,w,h in locs:front+=rbox(x,y,3.35,w,h,2.0,.35)

    # One removable frame retains the display and four spring/key subassemblies.
    frame=box(1.45,1.45,3.95,65.65,1.95,2.6)
    frame+=box(1.45,1.45,3.95,1.8,46.25,2.6)
    frame+=box(2,45.15,3.95,34.5,1.65,2.6)
    frame+=box(3,46.8,3.45,8,6.7,2)
    frame+=box(61.8,1.2,3.45,5.4,6.6,2)
    frame+=box(61.8,46.8,3.45,5.4,7.0,2)
    frame+=box(7,47.0,5.0,59.8,11.4,2.8)
    for x,y in MOUNTS:
        frame+=post(x,y,3.45,2.9,2)
        frame-=post(x,y,3.3,1.1,2.4)
    keys={};hardware={};spring_spaces={}
    for i in range(1,5):
        x,y=c['anchors'][f'K{i}']['xy']
        k=key(x,i)
        for a,b in MOUNTS:k-=post(a,b,1.1,3.05,2.2)
        keys[f'key-{i}']=k
        frame+=post(x,y,6.4,2.5,2.4)
        frame-=post(x,y,4.9,1.6,2.3) # Spring chamber to seat at Z=7.2.
        frame-=post(x,y,7.15,1.05,1.8)
        frame+=post(x,STOP_Y,5.0,3.35,3.3)
        frame-=post(x,STOP_Y,4.9,1.1,3.6)
        frame-=post(x,STOP_Y,4.9,1.6,3.6) # CNC Kitchen TC-M2x3.0 pilot.
        hardware[f'stop-insert-{i}']=post(x,STOP_Y,5.3,1.8,3)-post(x,STOP_Y,5.2,1,3.3)
        # Nominal stop at 0.8 mm travel; assembly calibration sets actual stop.
        hardware[f'stop-screw-{i}']=post(x,STOP_Y,WEAR_Z+.8,1,8)
        hardware[f'key-wear-pad-{i}']=box(x-1.5,STOP_Y-1,2.932,3,2,.254)
        hardware[f'key-pad-film-{i}']=box(x-1.5,STOP_Y-1,2.8,3,2,.132)
        hardware[f'lock-nut-{i}']=hexagon(x,STOP_Y,8.3,4,1.6)-post(x,STOP_Y,8.2,1,1.8)
        spring_spaces[f'spring-{i}']=post(x,y,3.2,1.35,4.0)-post(x,y,3.1,1.15,4.2)
    # Leave the bottom alignment lug independent of the key frame.
    frame-=rbox(32.6,56.7,3.2,4.8,3.1,6.0,.35)
    for i in range(1,5):
        x,y=c['anchors'][f'K{i}']['xy']
        frame-=rbox(x-4.15,y-3.45,3.3,8.3,6.9,1.7,.5)
        frame-=rbox(x-3.15,y-.1,3.3,6.3,6.45,1.7,.5)
    for a,b,w,h in locs:frame-=rbox(a-.9,b-.9,3.3,w+1.8,h+1.8,6.0,.35)

    frame-=box(0,0,3.4,2.3,2.3,4.0) # Clear the rounded inner corner through the thicker rail.
    # Rebuild the motor support as part of the removable frame: thicker walls
    # and a broad bridge to the lower-right mounting land.
    frame+=box(55.1,40.3,3.95,9.7,6.8,1.2)
    frame+=box(61.6,46.3,3.95,5.6,5.0,1.5)
    frame+=box(54.9,39.9,5.1,10.1,1.2,3.5)
    frame+=box(54.9,46.5,5.1,10.1,1.2,3.5)
    frame+=box(64.2,39.9,5.1,1.2,7.8,3.5)
    # Retainer geometry clears max LCD and flex; no hidden solid crosses glass.
    frame-=e['panel_max'].translate((0,0,.1))
    for x,y in MOUNTS:
        frame-=post(x,y,3.3,1.1,5.6)
        frame-=post(x,y,5.45,2.55,4)

    rear=outer(3.5,DEPTH-3.5)-rounded(WIDTH,HEIGHT,3,3.4,BACK_INNER-3.4,1.2)
    # Rounded USB-C overmold opening, same connector datum.
    cut=rbox(31.5,6.8,-2,13.0,6.3,5,2.0).rotate((90,0,90))
    # Direct YZ profile avoids rotating the connector or board.
    usb=C.square((13-4,6.3-4)).translate((33.5,8.8)).offset(2,circular_segments=48).extrude(5)
    usb=usb.rotate((90,0,90)).translate((-2,0,0))
    rear-=usb
    for x,y in MOUNTS:
        rear+=post(x,y,13.75,3.7,BACK_INNER-13.75+.1)
        rear+=M.cylinder(1.6,3.7,4.6,circular_segments=64).translate((x,y,BACK_INNER-1.6))
        rear-=post(x,y,13.5,1.2,DEPTH-13.3)
        rear-=post(x,y,20.2,2.15,DEPTH-20.0)
        # Back-screw heads seat at 20.2. Front+back M2 screws don't meet inside
        # the 6 mm fully threaded metal standoff.
        hardware[f'standoff-{x}-{y}']=hexagon(x,y,5.45,4,6)-post(x,y,5.3,1,6.3)
        hardware[f'front-screw-{x}-{y}']=post(x,y,1.18,1,6)+post(x,y,-.82,1.9,2)
        hardware[f'back-screw-{x}-{y}']=post(x,y,8.2,1,12)+post(x,y,20.2,1.9,2)
        # Compliant dielectric PCB clamp: envelope of compressed silicone ring.
        hardware[f'pcb-ring-{x}-{y}']=post(x,y,12.65,2.7,1.1)-post(x,y,12.5,1.0,1.4)
    for x,y,w,h in locs:
        rear+=rbox(x-.65,y-.65,4.0,w+1.3,h+1.3,2.0,.5)
        rear-=rbox(x-.2,y-.2,3.35,w+.4,h+.4,2.2,.5)

    # Low battery guides join the continuous floor through broad roots.
    for x in [1.2,66.7]:
        for y in [18,35]:
            rear+=box(x,y,BACK_INNER-4.0,2.4,5.0,4.1)
            rear+=box(x-.7 if x<10 else x,y-.35,BACK_INNER-1.1,3.1,5.7,1.2)
    for x in [28,39]:
        for y in [6.4,44.7]:
            rear+=box(x,y,BACK_INNER-4.0,4.5,2.2,4.1)
            rear+=box(x-.35,y-.7 if y<10 else y,BACK_INNER-1.1,5.2,2.9,1.2)
    # Cutout leaves the original thermistor reservation accessible.
    rear-=box(32.8,44.3,18.8,4.8,4.5,4.1)

    battery=box(4,9,BACK_INNER-1.0-5.3,62.3,35.3,5.3)
    battery_growth=box(3.8,8.8,BACK_INNER-1.0-6.36,62.7,35.7,6.36)
    # Two broad removable bars capture the battery without pouch preload.
    # Each end has a thick counterbored pad and a BLIND insert boss. Insert
    # pilots stop above the floor; there are no battery holes to the exterior.
    battery_bars={}
    for i,x in enumerate(BATTERY_BAR_X,1):
        # Wide centre carries bending load; narrow ends clear existing case
        # bosses. This increases stiffness without taking more PCB clearance.
        a,z=BATTERY_BAR_Y
        outline=[(x-6,a-3.5),(x+6,a-3.5),(x+6,a+4),
                 (x+14,a+9),(x+14,z-9),(x+6,z-4),(x+6,z+3.5),
                 (x-6,z+3.5),(x-6,z-4),(x-14,z-9),(x-14,a+9),(x-6,a+4)]
        bar=C([outline]).extrude(BAR_THICK).translate((0,0,BAR_FRONT))
        for j,y in enumerate(BATTERY_BAR_Y,1):
            rear+=post(x,y,BAR_SEAT,3.35,BACK_INNER-BAR_SEAT+.1)
            rear+=M.cylinder(1.6,3.35,4.8,circular_segments=64).translate((x,y,BACK_INNER-1.6))
            rear-=post(x,y,BAR_SEAT-.1,1.6,3.1) # Insert pilot, 3 mm deep.
            rear-=post(x,y,BAR_SEAT-.1,1.1,4.8) # 0.7 mm nominal screw-tip relief; still blind.
            bar+=post(x,y,BAR_FRONT,3.35,BAR_SEAT-BAR_FRONT)
            bar-=post(x,y,BAR_FRONT-.1,2.15,2.1) # 2 mm cap-head recess.
            bar-=post(x,y,BAR_FRONT-.1,1.1,BAR_SEAT-BAR_FRONT+.2)
            hardware[f'battery-insert-{i}-{j}']=post(x,y,BAR_SEAT,1.8,3)-post(x,y,BAR_SEAT-.1,1,3.2)
            hardware[f'battery-screw-{i}-{j}']=post(x,y,BAR_FRONT+2,1,6)+post(x,y,BAR_FRONT,1.9,2)
        battery_bars[f'battery-retainer-{i}']=bar
    # Preserve the maximum body/growth reservation and remove sharp roots
    # from its space. This remains an envelope pending actual pack selection.
    rear-=battery_growth
    parts={'front-shell':front,'rear-shell':rear,'retaining-frame':frame,**keys,**battery_bars}
    env={'PCB':prev['pcb-envelope'],'LCD':e['panel_max'],'FPC':prev['flex-envelope'],
         'battery':battery,'battery-growth':battery_growth,'antenna':prev['antenna-reservation'],
         'thermistor':prev['thermistor-reservation'].translate((0,0,2.3)),**e['components']}
    return parts,hardware,spring_spaces,env,c

def fixtures(env,c):
    coupon=rbox(0,0,0,60,24,2,1)
    for i,d in enumerate([2.1,2.2,2.4]):
        x=7+i*9
        coupon+=post(x,7,1.8,3.5,4.2)
        coupon-=post(x,7,-.1,d/2,6.3)
    coupon+=post(36,7,1.8,3.35,3.3)
    coupon-=post(36,7,-.1,1.6,5.4)
    coupon+=post(49,7,1.8,3.7,7)
    coupon-=post(49,7,-.1,1.2,9)
    coupon-=post(49,7,6,2.15,3)
    # No obsolete battery strap slot is included in the R2 coupon.
    coupon-=rbox(29,14,-.1,6.4,6.4,2.2,.45)
    coupon-=post(43,17,-.1,1.6,2.3)
    coupon-=post(52,17,-.1,1.05,2.3)
    dummy=env['PCB']
    for i in range(1,5):
        x,y=c['anchors'][f'K{i}']['xy']
        dummy+=post(x,y,9.95,1.3,1.6)
    return {'fit-coupon':coupon,'pcb-fit-gauge':dummy}

def main():
    parts,hardware,springs,env,c=build()
    out=HERE/'stl';out.mkdir(parents=True,exist_ok=True)
    records={}
    for name,solid in {**parts,**fixtures(env,c)}.items():
        m=mesh(solid)
        assert m.is_watertight and m.is_winding_consistent and m.volume>0,(name,'invalid')
        assert len(solid.decompose())==1,(name,'disconnected',len(solid.decompose()))
        m.export(out/f'{name}-assembly.stl')
        bed=m.copy()
        if name in ['rear-shell','pcb-fit-gauge']:bed.apply_transform(trimesh.transformations.rotation_matrix(math.pi,[1,0,0]))
        bed.apply_translation(-bed.bounds[0]);bed.export(out/f'{name}-print.stl')
        # Re-read the actual float32 STL. A watertight in-memory CAD mesh can
        # otherwise acquire collapsed facets when serialized.
        exported=trimesh.load(out/f'{name}-assembly.stl',force='mesh')
        assert exported.is_watertight and exported.is_winding_consistent,(name,'export failure')
        records[name]={'bounds_mm':m.bounds.tolist(),'volume_mm3':float(m.volume),'triangles':len(m.faces),
          'assembly_sha256':hashlib.sha256((out/f'{name}-assembly.stl').read_bytes()).hexdigest(),
          'print_sha256':hashlib.sha256((out/f'{name}-print.stl').read_bytes()).hexdigest()}
    evidence=HERE/'inspection';evidence.mkdir(exist_ok=True)
    for name,solid in {**hardware,**springs,**{k:env[k] for k in ['PCB','LCD','FPC','battery','battery-growth']}}.items():
        mesh(solid).export(evidence/f'{name}.stl')
    (HERE/'geometry.json').write_text(json.dumps({'parts':records,'case_mm':[71.7,61.8,26.5],
        'pcb_front_z_mm':PCB_Z,'mounts':MOUNTS,'nominal_stop_travel_mm':.8,
        'available_stop_range_mm':[.1,1.75],'maximum_mechanical_travel_mm':1.8,
        'requires_per_key_calibration':True,'release_ready':False,
        'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},indent=2)+'\n')
    print(json.dumps(records,indent=2))

if __name__=='__main__':main()
