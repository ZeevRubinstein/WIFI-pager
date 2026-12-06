#!/usr/bin/env python3
"""Measured geometry, assembly sampling and fault-injection checks; no FEA claims."""
import hashlib,itertools,json,sys
from pathlib import Path
import numpy as np
import trimesh
import build as b
H=b.HERE; R=b.ROOT
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def main():
 p,h,s,e,c=b.build();checks=[];fail=[]
 def pair(label,a,z,expected=False):
  aa=np.array(a.bounding_box()).reshape(2,3);zz=np.array(z.bounding_box()).reshape(2,3)
  vol=0. if np.any(np.minimum(aa[1],zz[1])-np.maximum(aa[0],zz[0])<=1e-7) else max(0,float((a^z).volume()))
  checks.append({'pair':label,'mm3':round(vol,7),'intentional_contact':expected})
  if vol>1e-4 and not expected:fail.append(checks[-1])
  return vol
 for (a,aa),(z,zz) in itertools.combinations(p.items(),2):pair(a+' / '+z,aa,zz)
 for a,aa in p.items():
  for z,zz in e.items():pair(a+' / '+z,aa,zz)
 for a,aa in h.items():
  for z,zz in e.items():pair(a+' / '+z,aa,zz)
  for z,zz in p.items():pair(a+' / '+z,aa,zz, (a.startswith('stop-insert') and z=='retaining-frame') or (a.startswith('battery-insert') and z=='rear-shell'))
 for i in range(1,5):
  x,y=c['anchors'][f'K{i}']['xy'];k=p[f'key-{i}']
  moving=k+h[f'key-wear-pad-{i}']+h[f'key-pad-film-{i}']
  for t in np.linspace(0,1.75,36):
   moved=moving.translate((0,0,float(t)))
   spring=b.post(x,y,3.2+t,1.35,4-t)-b.post(x,y,3.1+t,1.15,4.2-t)
   for z,zz in {**p,**e}.items():
    if z not in [f'key-{i}',f'K{i}']:pair(f'key-{i}@{t:.2f} / '+z,moved,zz)
    if z!=f'key-{i}':pair(f'spring-{i}@{t:.2f} / '+z,spring,zz)
   pair(f'spring-{i}@{t:.2f} / moving key',spring,moved)
  for t in [.1,.8,1.3,1.75]:
   screw=b.post(x,b.STOP_Y,b.WEAR_Z+t,1,8)
   assert pair(f'key-{i} stop contact@{t}',moving.translate((0,0,t+.02)),screw,True)>.005
   pair(f'key-{i} before stop@{t}',moving.translate((0,0,t-.02)),screw)
  # Springs push the flange against the front face; no cap may fall out.
  assert pair(f'key-{i} captive flange',k.translate((0,0,-.05)),p['front-shell'],True)>.05
 # Sample final rear-shell insertion and populated-board insertion. Flexible
 # leads/FPC are staged out of the path and routed afterward, not rigidly swept.
 rear_group=p['rear-shell']+p['battery-retainer-1']+p['battery-retainer-2']+e['battery-growth']
 for n,v in h.items():
  if n.startswith('battery-'):rear_group+=v
 for t in np.linspace(0,25,51):
  rear=rear_group.translate((0,0,float(t)))
  for z,zz in {**{k:v for k,v in p.items() if k!='rear-shell' and not k.startswith('battery-retainer')},**e}.items():
   if z not in ['battery','battery-growth','thermistor','antenna','FPC']:
    pair(f'rear closure +{t:.1f} / '+z,rear,zz)
 # Populated board approaches from the back; frame and front remain stationary.
 compnames=list(b.old.build()[2]['components'])
 populated=e['PCB']
 for n in compnames:populated+=e[n]
 for t in np.linspace(0,25,51):
  for n in ['front-shell','retaining-frame','key-1','key-2','key-3','key-4']:
   pair(f'board insertion +{t:.1f} / '+n,populated.translate((0,0,float(t))),p[n])
 # Corrected motor sequence: install M1 BEFORE the PCB. Its straight insertion
 # path is checked against the already fitted front/frame, not a seated PCB.
 for t in np.linspace(0,25,101):
  for n in ['front-shell','retaining-frame']:
   pair(f'motor before PCB +{t:.2f} / '+n,e['M1'].translate((0,0,float(t))),p[n])
 # Back cover is off the pager. Fit battery first, then its two removable bars
 # from the OPEN inside. These are reverse paths too, after screws are removed.
 for t in np.linspace(0,25,101):
  pair(f'battery insertion -{t:.2f} / rear',e['battery-growth'].translate((0,0,-float(t))),p['rear-shell'])
  for n in ['battery-retainer-1','battery-retainer-2']:
   moving=p[n].translate((0,0,-float(t)))
   pair(f'{n} insertion -{t:.2f} / rear',moving,p['rear-shell'])
   pair(f'{n} insertion -{t:.2f} / battery space',moving,e['battery-growth'])
 # Temporary M2x4 screws clamp the PCB for calibration with the back off.
 for x,y in b.MOUNTS:
  temporary=b.post(x,y,8.65,1,4)+b.post(x,y,12.65,1.9,2)
  for n,v in {**p,**e}.items():
   if n not in ['rear-shell','battery','battery-growth','antenna','thermistor'] and not n.startswith('battery-retainer'):pair(f'calibration screw {x,y} / '+n,temporary,v)
  pair(f'calibration screw tip gap {x,y}',temporary,h[f'front-screw-{x}-{y}'])
 # External tools: 1.5 mm hex shaft for case screws; 0.9 mm shaft for stops.
 for x,y in b.MOUNTS:
  for n in ['front-shell','rear-shell','retaining-frame']:
   pair(f'front driver {x,y} / '+n,b.post(x,y,-15,.85,16.17),p[n])
   pair(f'rear driver {x,y} / '+n,b.post(x,y,20.21,.85,16),p[n])
 for i in range(1,5):
  x,y=c['anchors'][f'K{i}']['xy']
  tool=b.post(x,b.STOP_Y,9.6,.55,20)
  for n in ['PCB',*compnames]:pair(f'key-{i} adjuster access / '+n,tool,e[n])
 # Simulated rounded USB plug overmold: bounded gauge, not all USB-C cables.
 plug=b.C.square((8.8,1.8)).translate((33.6,9.0)).offset(1.5,circular_segments=48).extrude(3.2).rotate((90,0,90)).translate((-2,0,0))
 pair('USB 11.8 x 4.8 R1.5 overmold gauge / shell',plug,p['rear-shell'])
 faults=[]
 for label,a,z in [('oversize battery',b.box(4,9,14,62.3,35.3,12),p['rear-shell']),
  ('longer front screw meets rear screw',b.post(65,5,1.2,1,8),h['back-screw-65-5']),
  ('shifted frame touches rear wall',p['retaining-frame'].translate((-1,0,0)),p['rear-shell']),
  ('oversize guide stem',b.post(14,50.7,7.3,1.2,1.4),p['retaining-frame'])]:
  v=pair('FAULT: '+label,a,z,True);assert v>.001,(label,v);faults.append(label)
 # Tolerance screen for adjustable vertical stop, with explicitly stated
 # engineering allowances. This does not establish switch safe overtravel.
 corners=[]
 for zerr,tiperr,height,closure in itertools.product([-.15,.15],[-.15,.15],[1.4,1.7],[.05,.35]):
  needed=(11.45+zerr-height)-(9.4+tiperr)+closure
  assert .1-1e-8<=needed<=1.75+1e-8,needed
  corners.append(needed)
 # Nominal threaded interfaces and conservative +/-0.2 mm screw length,
 # +/-0.1 mm seat and spacer combined allowances.
 fasteners={'front_engagement_nominal_mm':7.18-5.45,'rear_engagement_nominal_mm':11.45-8.2,
  'opposed_tip_gap_nominal_mm':8.2-7.18,'front_engagement_screen_min_mm':1.73-.3,
  'rear_engagement_screen_min_mm':3.25-.3,'tip_gap_screen_min_mm':1.02-.6,
  'rear_boss_min_radial_web_mm':3.7-2.15,'front_bearing_seat_at_skin_mm':1.18,
  'insert_min_wall_after_knurl_mm':3.35-1.8,'insert_guideline_min_wall_mm':1.3}
 assert min(fasteners[k] for k in ['front_engagement_screen_min_mm','rear_engagement_screen_min_mm'])>1.2
 assert fasteners['tip_gap_screen_min_mm']>0
 mesh_records={}
 for name in {**p,**b.fixtures(e,c)}:
  path=H/'stl'/f'{name}-assembly.stl';m=trimesh.load(path,force='mesh')
  assert m.is_watertight and m.is_winding_consistent and m.volume>0 and len(({**p,**b.fixtures(e,c)})[name].decompose())==1,name
  assert abs(m.volume-({**p,**b.fixtures(e,c)})[name].volume())<.05
  bed=trimesh.load(H/'stl'/f'{name}-print.stl',force='mesh')
  assert abs(bed.bounds[0,2])<1e-5
  mesh_records[name]={'watertight':True,'connected':True,'volume_mm3':float(m.volume),'sha256':sha(path)}
 baseline=json.loads((H.parent/'physical-review/audit.json').read_text())['protected_source_sha256']
 assert all(sha(R/n)==v for n,v in baseline.items()),'An old protected PCB or print file changed'
 # Record cross sections directly from the new meshes for an honest drawing.
 sections=[]
 solids={**p,**h,**s,**{n:e[n] for n in ['PCB','LCD','battery-growth','K2']}}
 for axis,pos,title in [(1,5,'Case screw and metal standoff'),(0,28,'Key, return spring and adjustable stop'),(1,20,'Battery and low guides')]:
  normal=np.eye(3)[axis];origin=normal*pos;axes=[j for j in range(3) if j!=axis]
  rows={n:trimesh.intersections.mesh_plane(b.mesh(v),normal,origin)[:,:,axes].tolist() for n,v in solids.items()}
  sections.append({'title':title,'axis':axis,'position_mm':pos,'layers':rows})
 report={'status':'FAIL' if fail else 'GEOMETRY_SCREEN_PASSED_NOT_RELEASED','date_local':'2026-12-05',
  'geometric_checks':len(checks),'unexpected_intersections':fail,'fault_injections_detected':faults,
  'mesh_checks':mesh_records,'protected_files_unchanged':len(baseline),
  'pcb_hashes':{n:v for n,v in baseline.items() if n.endswith('.kicad_pcb')},
  'vertical_adjustment_screen':{'cases':len(corners),'required_travel_mm':[min(corners),max(corners)],
   'available_mm':[.1,1.75],'allowances_mm':{'frame_and_spacer':.15,'printed_key_tip':.15},
   'manufacturer_switch_height_mm':[1.4,1.7],'manufacturer_closure_travel_mm':[.05,.35]},
  'spring':{'mpn':'CIM020CA 01S','free_mm':5.4,'solid_mm':1.3,'assembled_length_mm':4,
   'shortest_at_max_stop_mm':2.25,'nominal_coil_bind_margin_mm':.95,'rate_N_per_mm':.252,
   'return_force_nominal_N':[.3528,.7938]},'fasteners':fasteners,
  'pcb_clamp':{'nominal_thickness_range_mm':[1.0,1.3],'ring_cross_section_mm':1.5,
   'nominal_ring_compression_range_percent':[13.333,33.333],
   'includes_force_qualification':False},
  'sampling':{'key_stroke_mm':.05,'assembly_insertion_mm':.5},
  'limitations':['No physical print, torque, pull-out, drop, fatigue or electrical switch test performed.',
   'Component heights include package-family proxies; full toleranced manufacturer CAD is unavailable.',
   'PCB assembly XY error and printed key alignment must be measured against Panasonic 0.3 mm recommendation.',
   'Adjust each stop against actual electrical closure. Safe switch overtravel is not specified by the retained drawing.',
   'Battery is a maximum fit envelope; exact pack, lead exit and manufacturer swelling allowance remain unqualified.',
   'LCD FPC exit datum, bend radius, antenna/coax route and motor preload retain earlier component-level uncertainties.',
   'R2 battery retention is a removable rigid capture with no intended preload; actual pack, rattle, shock and dimensional growth remain unqualified.',
   'Antenna/coax and battery/NTC lead strain relief are not completed in this intermediate R2.'],
  'release_ready':False,'sections':sections,'checks':checks,
  'source_sha256':{'build.py':sha(H/'build.py'),'validate.py':sha(Path(__file__))}}
 (H/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({k:report[k] for k in ['status','geometric_checks','unexpected_intersections','fasteners','vertical_adjustment_screen']},indent=2))
 assert not fail,fail[:10]
if __name__=='__main__':
 try:main()
 except Exception as exc:
  (H/'validation.json').write_text(json.dumps({'status':'ERROR','error':str(exc),
    'release_ready':False,'source_sha256':{'build.py':sha(H/'build.py'),'validate.py':sha(Path(__file__))}},indent=2)+'\n')
  raise
