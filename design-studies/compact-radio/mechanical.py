#!/usr/bin/env python3
"""Bind the populated compact placement to shared mechanical datums.

Nominal geometry only: keeps missing component/pack/cable facts explicit.
"""
import copy,hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'rev-f/mechanical'))
from layout import derive,validate_contact
from outline import outline,configuration


def overlap(a,b):return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]


def main():
    c=json.loads((ROOT/'rev-f/mechanical/layout.json').read_text())
    p=json.loads((HERE/'placement.json').read_text())
    cfg=configuration()
    c['revision']='Compact WROOM-1U placement candidate; no final enclosure release'
    c['case'].update(width=70.5,height=56.0,depth=cfg['case_depth_mm'])
    c['flex'].update(fold_radius=cfg['flex_fold_radius_mm'],root_straight=cfg['flex_root_straight_mm'])
    c['panel']['origin'][0]=2.0
    c['pcb']['outline']=outline()
    c['pcb']['mounts']=[p['H'+str(i)][:2] for i in range(1,4)]
    c['anchors']={r:{'xy':p[r][:2],'rotation':p[r][2]} for r in ['U1','K1','K2','K3','K4','J3','M1']}
    c['battery_envelope']['origin']=cfg['battery_origin_mm']
    c['battery_envelope']['size']=cfg['battery_maximum_mm']
    c['battery_envelope']['note']=cfg['battery_reservation_note']
    c['assumptions']=[s for s in c['assumptions'] if 'antenna-edge' not in s.lower()]
    c['assumptions']=[s.replace('3 mm nominal fold radius','4.05 mm nominal fold radius') for s in c['assumptions']]
    c['assumptions'] += [
      'WROOM-1U module replaces MINI; no integrated antenna. External antenna/coax placement is not qualified.',
      'Full populated height, plugs, cable strain relief, key travel, motor preload and rear-shell clearances are unfinished.',
      cfg['battery_reservation_note'],
      'Only module body maximum height is screened below; solder standoff and mated RF plug are not included.',
      'Three post XY envelopes clear the panel drawing envelope; actual front/rear post solids are not generated here.'
    ]
    c['sources']=[s for s in c['sources'] if 'ESP32-S3-MINI' not in s['path']]
    c['sources'].append({'path':'references/shortlist/ESP32-S3-WROOM.pdf','pages':[42,46],
                        'role':'New module body tolerance and land pattern'})
    d=derive(c);validate_contact(c)
    assert abs(d['j4_origin'][0]-p['J4'][0])<.000001
    assert abs(d['j4_origin'][1]-p['J4'][1])<.000001
    assert abs(d['pcb_front_z']-11.45)<1e-9
    px,py,pz=c['panel']['origin'];pw,ph,pt=c['panel']['size'];tx,ty,tz=c['panel']['size_tolerance']
    panel=[px-tx,py-ty,px+pw+tx,py+ph+ty]
    posts=[]
    for x,y in c['pcb']['mounts']:
        b=[x-2.8,y-2.8,x+2.8,y+2.8]
        assert not overlap(b,panel),(b,panel)
        assert b[0]>1.2 and b[1]>1.2 and b[2]<69.3 and b[3]<54.8
        posts.append(b)
    for i in range(1,5):
        x,y,_=p['K'+str(i)];assert not overlap([x-3.2,y-3.2,x+3.2,y+3.2],panel)
        assert y+3.2<54.8
    module_gap=d['pcb_front_z']-(3.2+.15)-(pz+pt+tz)
    assert module_gap>2
    c['external_antenna']={'candidate':'FXP75.07.0045B','selected':False,'placed':False,
        'remaining':'Gain/revision discrepancy; complete antenna solder envelope; mated plug; 45 +/-5 mm coax route; bend/retention and closed-case RF.'}
    (HERE/'mechanical-layout.json').write_text(json.dumps(c,indent=2)+'\n')
    report={'status':'nominal_shared_datums_and_panel_post_screens_pass','release_ready':False,
      'case_mm':[70.5,56,cfg['case_depth_mm']],'PCB_front_z_mm':d['pcb_front_z'],'J4_origin_mm':d['j4_origin'],
      'panel_pins_paired':len(d['pin_pairs']),'mount_post_XY_envelopes_mm':posts,
      'module_body_to_panel_back_gap_mm_excluding_solder_and_RF_plug':module_gap,
      'active_front_percent':100*48.96*36.72/(70.5*56),
      'front_area_reduction_percent':100*(1-70.5*56/(91*54)),
      'scope':'Conductor face/contact mapping, nominal fold route, post/key XY screens and module body-height screen only. Full 3D fit and RF/pack selection remain open.',
      'input_hashes':{str(q.relative_to(ROOT)):hashlib.sha256(q.read_bytes()).hexdigest() for q in
                      [Path(__file__),HERE/'placement.json',HERE/'outline.py',HERE/'mechanical-inputs.json',ROOT/'rev-f/mechanical/layout.py',ROOT/'rev-f/mechanical/layout.json']}}
    (HERE/'mechanical-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
