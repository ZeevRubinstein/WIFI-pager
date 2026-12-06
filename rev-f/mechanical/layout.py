#!/usr/bin/env python3
"""Common mechanical datums and analytic single-fold cable route (not a fit release)."""
import copy, hashlib, itertools, json, math
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]

def derive(c):
    p,f,j=c['panel'],c['flex'],c['connector']
    x,y,z=p['origin'];edge=x+p['size'][0]
    root_z=z+f['root_z_from_panel_front_assumed']
    r=f['fold_radius'];s=f['root_straight'];arc=math.pi*r
    final=f['length']-s-arc
    tip=edge+s-final
    center_y=y+f['center_y_from_panel_top_assumed']
    # After folding, conductor faces rear (+Z). Connector contacts press from
    # the PCB side. The cable center is half the reinforced thickness above it.
    pcb_z=root_z+2*r+j['conductor_height_above_pcb_ref']+f['tip_thickness']/2
    points=[[edge,root_z],[edge+s,root_z]]
    points += [[edge+s+r*math.sin(t),root_z+r*(1-math.cos(t))]
               for t in [math.pi*i/180 for i in range(1,181)]]
    points.append([tip,root_z+2*r])
    # Transform local footprint coords (u,v) to (tip+v, center_y-u).
    # Panel pin 1 is on the smaller Y side; Hirose pad 1 is on larger Y.
    pairing=[]
    for n in range(1,51):
        panel_y=center_y-12.25+(n-1)*.5
        distances=[(abs(panel_y-(center_y-(-12.25+(pad-1)*.5))),pad) for pad in range(1,51)]
        distance,pad=min(distances)
        pairing.append({'panel_pin':n,'connector_pad':pad,'y_mm':panel_y,'alignment_error_mm':distance})
    return {'pcb_front_z':pcb_z,'root':[edge,center_y,root_z],
        'j4_origin':[tip,center_y,pcb_z],'tip_x':tip,
        'mouth_x':tip+j['mouth_local_y'],'contact_x':tip+j['contact_point_local_y'],
        'outer_fold_x':edge+s+r,'root_straight_mm':s,'arc_length_mm':arc,
        'return_straight_including_insertion_mm':final,
        'exposed_return_mm':final-j['mouth_local_y'],
        'open_latch_clearance_to_panel_mm':pcb_z-j['open_latch_height_ref']-(z+p['size'][2]),
        'flex_centerline_xz':points,'pin_pairs':pairing}

def validate_contact(c,rotation_deg=180,contact_side=None,pad_pairs=None):
    # Rotate initial conductor normal (0,0,-1) about Y; 180 degrees gives +Z.
    t=math.radians(rotation_deg)
    normal=(-math.sin(t),0,-math.cos(t))
    expected=(0,0,1 if (contact_side or c['connector']['contact_side'])=='bottom' else -1)
    assert sum(a*b for a,b in zip(normal,expected))>0.99999,'Wrong contact face or incomplete fold'
    d=derive(c)
    for pair in pad_pairs or d['pin_pairs']:
        # Compute physical contact position separately from nearest-pad lookup.
        cy=d['j4_origin'][1];pad=pair['connector_pad'];n=pair['panel_pin']
        footprint_y=cy+12.25-(pad-1)*.5
        panel_y=cy-12.25+(n-1)*.5
        assert abs(footprint_y-panel_y)<1e-9,('Reversed or offset contacts',n,pad)
    assert d['return_straight_including_insertion_mm']>=c['flex']['stiffener_length']
    assert d['exposed_return_mm']>0
    assert d['open_latch_clearance_to_panel_mm']>.5
    assert d['outer_fold_x']+c['flex']['unreinforced_thickness_assumed']/2<c['case']['width']-c['case']['wall']

def main():
    c=json.loads((HERE/'layout.json').read_text());d=derive(c);validate_contact(c)
    caught=[]
    tests=[('wrong top-contact connector',{'contact_side':'top'}),
           ('only 90-degree fold',{'rotation_deg':90}),
           ('panel numbers used as connector numbers',{'pad_pairs':[{'panel_pin':n,'connector_pad':n} for n in range(1,51)]})]
    for label,kwargs in tests:
        try:validate_contact(c,**kwargs)
        except AssertionError:caught.append(label)
        else:raise AssertionError('Fault escaped: '+label)
    # Sensitivity, not tolerance qualification: missing FPC dimensions get
    # deliberately broad assumed ranges. Keep the connector on the fixed PCB;
    # solve the root straight/radius needed to use the entire available cable.
    sweep=[]
    p,f,j=c['panel'],c['flex'],c['connector']
    for root_offset,length,edge_delta in itertools.product([0,1.3,2.4],[26.5,27,27.5],[-.2,.2]):
        r=(d['pcb_front_z']-j['conductor_height_above_pcb_ref']-f['tip_thickness']/2-p['origin'][2]-root_offset)/2
        edge=d['root'][0]+edge_delta
        straight=(d['tip_x']-edge+length-math.pi*r)/2
        ret=length-straight-math.pi*r
        wall_gap=c['case']['width']-c['case']['wall']-(edge+straight+r+.05)
        assert r>2 and straight>2 and ret>5 and wall_gap>.5
        sweep.append({'root_height_assumed':root_offset,'length_assumed':length,'edge_offset':edge_delta,'radius':r,'initial_straight':straight,'return':ret,'wall_gap':wall_gap})
    d['anchors']=copy.deepcopy(c['anchors'])
    d['anchors']['J4']={'xy':d['j4_origin'][:2],'rotation':c['connector']['rotation_deg_kicad']}
    (HERE/'derived-layout.json').write_text(json.dumps(d,indent=2)+'\n')
    files=[HERE/'layout.json',Path(__file__),*[ROOT/s['path'] for s in c['sources']]]
    report={'status':'nominal_contact_and_route_checks_pass_physical_fit_unqualified','release_ready':False,
        'dimensions_mm':{'case':[c['case'][k] for k in ['width','height','depth']],
                         'pcb_front_z':d['pcb_front_z'],'insertion_reference':j['mouth_local_y'],
                         'root_straight':f['root_straight'],'arc':d['arc_length_mm'],
                         'return_including_insertion':d['return_straight_including_insertion_mm'],
                         'total_path':f['length'],'open_latch_clearance_nominal':d['open_latch_clearance_to_panel_mm']},
        'pins_geometrically_paired':50,'detected_faults':caught,
        'assumed_sensitivity_poses':len(sweep),'sensitivity_extrema':{k:[min(v[k] for v in sweep),max(v[k] for v in sweep)] for k in ['radius','initial_straight','return','wall_gap']},
        'scope':'Analytic route, conductor normal and pad alignment; no real cable compliance, insertion force, accessible-tool trial or hardware test',
        'assumptions':c['assumptions'],
        'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (HERE/'layout-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','dimensions_mm','pins_geometrically_paired','detected_faults','assumed_sensitivity_poses']},indent=2))

if __name__=='__main__':main()
