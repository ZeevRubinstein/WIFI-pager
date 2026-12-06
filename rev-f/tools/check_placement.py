#!/usr/bin/env python3
"""Inspect the saved PCB's component clearances and critical pad-to-pad distances.

Courtyard bounding boxes are a conservative 2D screen, not a 3D fit result.
Distance limits below are engineering placement targets, not device guarantees.
"""
import copy, hashlib, itertools, json, math
from pathlib import Path
import pcbnew as pcb

ROOT=Path(__file__).resolve().parents[2]
EDA=ROOT/'rev-f/electronics'

def overlaps(parts):
    result=[]
    for (a,x),(b,y) in itertools.combinations(parts.items(),2):
        dx=min(x[2],y[2])-max(x[0],y[0]);dy=min(x[3],y[3])-max(x[1],y[1])
        if dx>1e-6 and dy>1e-6:result.append({'parts':[a,b],'bbox_overlap_mm':[round(dx,6),round(dy,6)]})
    return result

def main():
    path=EDA/'Pager-F-placement.kicad_pcb';board=pcb.LoadBoard(str(path))
    footprints={f.GetReference():f for f in board.GetFootprints()}
    boxes={};pads={};missing=[]
    for ref,fp in footprints.items():
        fp.BuildCourtyardCaches();shape=fp.GetCourtyard(pcb.F_CrtYd)
        if shape.OutlineCount():
            b=shape.BBox();boxes[ref]=[pcb.ToMM(b.GetX()),pcb.ToMM(b.GetY()),pcb.ToMM(b.GetRight()),pcb.ToMM(b.GetBottom())]
        elif not ref.startswith('H'):missing.append(ref)
        for p in fp.Pads():
            if p.GetNumber():pads.setdefault((ref,p.GetNumber()),[]).append((pcb.ToMM(p.GetPosition().x),pcb.ToMM(p.GetPosition().y),p.GetNetname()))
    collisions=overlaps(boxes)
    mechanical=json.loads((ROOT/'rev-f/mechanical/layout.json').read_text())
    # Use the actual larger shell-post radius plus a placement margin. A bare
    # drill radius (or the earlier 2.2 mm assumption) misses plastic interference.
    post_radius=max(mechanical['pcb']['front_post_radius'],mechanical['pcb']['rear_post_radius'])+mechanical['pcb']['post_component_margin']
    mounting=[]
    for i,(x,y) in enumerate(mechanical['pcb']['mounts'],1):
        for ref,b in boxes.items():
            dx=max(b[0]-x,0,x-b[2]);dy=max(b[1]-y,0,y-b[3])
            if math.hypot(dx,dy)<post_radius:mounting.append({'hole':'H'+str(i),'part':ref,'courtyard_distance_mm':math.hypot(dx,dy),'reserved_radius_mm':post_radius})
    # Check the saved native outline against the same polygon used for STLs.
    def xy(p):return (round(pcb.ToMM(p.x),6),round(pcb.ToMM(p.y),6))
    actual_edges={frozenset((xy(s.GetStart()),xy(s.GetEnd()))) for s in board.GetDrawings() if s.GetLayer()==pcb.Edge_Cuts}
    outline=mechanical['pcb']['outline']
    wanted_edges={frozenset((tuple(a),tuple(b))) for a,b in zip(outline,outline[1:]+outline[:1])}
    assert actual_edges==wanted_edges,'PCB outline differs from enclosure input'
    mcu=footprints['U1'];ox=pcb.ToMM(mcu.GetPosition().x)
    assert mcu.GetOrientationDegrees()==90,'Recalculate antenna-edge transform for new orientation'
    # Manufacturer drawing: antenna boundary local Y=-5.20, land left extent
    # transformed from actual pad geometry; independently of placement intent.
    antenna_boundary=ox-5.20
    critical_edge=next(a[0] for a,b in zip(outline,outline[1:]+outline[:1]) if a[0]==b[0] and a[1]==35 and b[1]==2)
    copper_min=min(pcb.ToMM(p.GetBoundingBox().GetX()) for p in mcu.Pads())
    assert antenna_boundary<=critical_edge+1e-6,'Base PCB extends under nominal antenna area'
    nominal_edge=copper_min-critical_edge
    assert nominal_edge>=.35-1e-6,('MCU copper too close to antenna cutout',nominal_edge)
    targets=[
        ('MCU bulk supply','U1','3','C2','1',4.0),('MCU HF bypass','U1','3','C3','1',3.5),
        ('charger input bypass','U2','13','C20','1',4.0),('charger battery bypass','U2','2','C21','1',4.0),
        ('charger output bypass','U2','10','C22','1',4.0),
        ('buck-boost input bypass','U3','5','C30','1',5.0),('buck-boost output bypass','U3','1','C32','1',5.0),
        ('buck-boost SW1 inductor','U3','4','L1','1',4.0),('buck-boost SW2 inductor','U3','2','L1','2',4.0),
        ('comparator bypass','U4','8','C40','1',4.5),('CC detector bypass','U6','12','C50','1',4.0),
        ('LDO input bypass','U7','1','C60','1',4.0),('LDO output bypass','U7','5','C61','1',4.0),
        ('LCD buffer bypass','U8','20','C62','1',4.0),('backlight supply bypass','U9','13','C64','1',5.0),
        ('backlight flying C1+','U9','10','C66','1',4.0),('backlight flying C1-','U9','11','C66','2',4.0),
        ('backlight flying C2+','U9','9','C67','1',4.0),('backlight flying C2-','U9','12','C67','2',4.0),
        ('limiter input bypass','U10','B1','C80','1',4.0),
        ('USB series D-','U1','23','R10','2',4.0),('USB series D+','U1','24','R11','2',4.0),
        ('USB D- protection','J3','A7','D1','3',5.0),('USB D+ protection','J3','A6','D1','5',5.0),
        ('USB CC1 protection','J3','A5','D2','3',5.0),('USB CC2 protection','J3','B5','D2','5',6.0),
    ]
    distances=[]
    for label,a,pa,b,pb,limit in targets:
        one,two=pads[a,pa],pads[b,pb]
        assert all(p[2]==q[2] for p in one for q in two),(label,'Not the same net')
        distance=min(math.hypot(p[0]-q[0],p[1]-q[1]) for p in one for q in two)
        distances.append({'purpose':label,'pins':[a+'.'+pa,b+'.'+pb],'net':one[0][2],'direct_distance_mm':round(distance,5),'placement_target_mm':limit,'within_target':distance<=limit})
    # Exercise the independent collision detector with a real-footprint overlap.
    broken=copy.deepcopy(boxes);broken['C2']=list(boxes['U1'])
    assert any(set(x['parts'])=={'C2','U1'} for x in overlaps(broken))
    assert not missing,('Missing component courtyards',missing)
    report={'status':'placement_screen_pass' if not collisions and not mounting and all(x['within_target'] for x in distances) else 'placement_findings_open',
        'release_ready':False,'components_checked':len(boxes),'courtyard_bbox_collisions':collisions,
        'mounting_post_conflicts':mounting,'critical_distances':distances,'fault_injections_detected':['bulk capacitor moved onto MCU courtyard'],
        'mounting_post_reserved_radius_mm':post_radius,
        'antenna_edge':{'nominal_copper_clearance_mm':nominal_edge,'antenna_boundary_x_mm':antenna_boundary,'PCB_edge_x_mm':critical_edge,
                        'scope':'Nominal geometry only; requested precision routing, copper registration, enclosure material and RF performance require qualification'},
        'courtyards_mm':boxes,'scope':__doc__.strip(),
        'limitations':['Unrouted board: direct distances do not establish loop area, trace length, return path or impedance',
                       'No package height, LCD/key/motor/harness motion or 3D enclosure acceptance',
                       'Antenna edge/copper problem and fabrication constraints are reported separately by KiCad DRC'],
        'input_hashes':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in [path,Path(__file__),ROOT/'rev-f/mechanical/layout.json']}}
    (EDA/'placement-geometry-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','components_checked','courtyard_bbox_collisions','mounting_post_conflicts']},indent=2))
    print(json.dumps({'distance_target_failures':[x for x in distances if not x['within_target']]},indent=2))
    return 0 if report['status']=='placement_screen_pass' else 1

if __name__=='__main__':raise SystemExit(main())
