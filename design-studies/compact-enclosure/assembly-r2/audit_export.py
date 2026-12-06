"""Independent R2 STL wall/feature audit. No CAD imports, no release claim."""
import hashlib,json
from pathlib import Path
import numpy as np
import trimesh
import manifold3d as md
H=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def hits(m,x,y):
 t=m.triangles;a=t[:,1,:2]-t[:,0,:2];b=t[:,2,:2]-t[:,0,:2]
 v=np.array([x,y])-t[:,0,:2];d=a[:,0]*b[:,1]-a[:,1]*b[:,0]
 ok=np.abs(d)>1e-10;u=np.zeros(len(t));w=u.copy()
 u[ok]=(v[ok,0]*b[ok,1]-v[ok,1]*b[ok,0])/d[ok]
 w[ok]=(a[ok,0]*v[ok,1]-a[ok,1]*v[ok,0])/d[ok]
 mask=ok&(u>=-1e-8)&(w>=-1e-8)&(u+w<=1+1e-8)
 z=t[:,0,2]+u*(t[:,1,2]-t[:,0,2])+w*(t[:,2,2]-t[:,0,2])
 return sorted(set(round(float(k),4) for k in z[mask]))

def main():
 rear=trimesh.load(H/'stl/rear-shell-assembly.stl',force='mesh')
 old=trimesh.load(H.parent/'assembly-r1/stl/rear-shell-assembly.stl',force='mesh')
 frame=trimesh.load(H/'stl/retaining-frame-assembly.stl',force='mesh')
 probes=[]
 for x in [18.5,53]:
  for y in [7.45,47.15]:
   before=hits(old,x,y);after=hits(rear,x,y)
   assert before==[],before
   assert after and after[-1]==25.9 and after[-2]<=23.5,after
   probes.append({'xy':[x,y],'r1_hits_mm':before,'r2_hits_mm':after})
 # Independent solid coverage check from the exported STL, not the source
 # boolean tree. Covers the whole flat floor rectangle except the three
 # required case-screw counterbores (+0.01 mm radial numerical allowance).
 missing={}
 for revision,m,z0 in [('R1',old,21.2),('R2',rear,23.5)]:
  imported=md.Manifold(md.Mesh(np.array(m.vertices,dtype=np.float32),np.array(m.faces,dtype=np.uint32)))
  expected=md.Manifold.cube((68.1,58.2,2.3998)).translate((1.2,1.2,z0+.0001))
  for x,y in [(65,5),(7,49),(65,50.5)]:
   expected-=md.Manifold.cylinder(3,2.16,2.16,circular_segments=128).translate((x,y,z0-.1))
  missing[revision]=float((expected-imported).volume())
 assert missing['R1']>250,missing
 assert missing['R2']<1e-5,missing
 # Dense independently located rays across the flat interior. Case screw holes
 # are intentional and excluded by their drawing diameter, not by test failure.
 samples=[]
 for x in np.arange(3.13,68.0,1.0):
  for y in np.arange(3.27,58.0,1.0):
   if any((x-a)**2+(y-b)**2<(2.15+.1)**2 for a,b in [(65,5),(7,49),(65,50.5)]):continue
   z=hits(rear,float(x),float(y))
   assert len(z)>=2 and z[-1]==25.9 and z[-2]<=23.5+.0001,(x,y,z)
   samples.append(z[-1]-z[-2])
 blind=[]
 for x in [18.5,53]:
  for y in [5.2,48.5]:
   z=hits(rear,x,y)
   assert z==[22.1,25.9],(x,y,z)
   blind.append({'xy':[x,y],'solid_below_pilot_mm':z[-1]-z[-2],
                 'nominal_screw_tip_gap_mm':22.1-21.4,
                 'tip_gap_with_0_3mm_combined_allowance_mm':22.1-21.4-.3})
 features={}
 for name,x,y,thickness in [('LCD top rail',40,2.5,2.6),('LCD left rail',2.5,25,2.6),('key bridge',35,54.5,2.8)]:
  z=hits(frame,x,y);assert len(z)==2 and abs(z[1]-z[0]-thickness)<.001,(name,z)
  features[name]={'hits_mm':z,'thickness_mm':z[-1]-z[0]}
 # Z guide capture remains positive even when the thinnest model body moves
 # forward until it touches the bar. This is a bounded envelope calculation.
 battery_min_thickness=4.7
 guide_front=19.5; bar_back=15.8
 assert bar_back+battery_min_thickness-guide_front>0
 meshes={}
 for f in sorted((H/'stl').glob('*-print.stl')):
  m=trimesh.load(f,force='mesh');assert m.is_watertight and m.is_winding_consistent and m.volume>0
  assert abs(m.bounds[0,2])<1e-5
  meshes[f.name]={'sha256':sha(f),'watertight':True,'bounds_mm':m.bounds.tolist()}
 assert len(meshes)==11
 # A deliberately simplified sensitivity screen. E is an ASSUMED range, not
 # an asserted property of the user's unspecified PLA/PLA+. Not FEA, creep,
 # fatigue, impact, insert pullout or proof of a finished battery restraint.
 L=43.3; thickness=2.4
 # Variable-width Euler-Bernoulli beam, point load at centre, simply supported
 # at screw axes. Ignore thicker end pads for a lower stiffness estimate.
 x=np.linspace(0,L,4001); edge=np.minimum(x,L-x)
 width=12+16*np.clip((edge-4)/5,0,1); I=width*thickness**3/12
 unit_moment=np.minimum(x,L-x)/2
 def integrate(v):return float(np.sum((v[:-1]+v[1:])*.5*np.diff(x)))
 # Verify integration against the closed-form constant-width beam solution.
 numerical=integrate(unit_moment**2/(1000*(12*thickness**3/12)))
 analytic=L**3/(48*1000*(12*thickness**3/12))
 assert abs(numerical/analytic-1)<1e-6
 beam=[]
 for E in [500,1000,2000,3000]:
  for force in [1,3,10]:
   deflection=force*integrate(unit_moment**2/(E*I))
   stress=float(np.max(force*unit_moment*(thickness/2)/I))
   beam.append({'assumed_E_MPa':E,'centre_load_N_per_bar':force,
    'simply_supported_deflection_mm':deflection,'bending_stress_MPa':stress,
    'nominal_PCB_gap_mm':.75,'reaches_PCB_nominally':deflection>=.75})
 native=json.loads((H/'native-pcb-envelopes.json').read_text());root=H.parents[2]
 for n,d in native['boards'].items():assert sha(root/d['path'])==d['sha256']
 report={'status':'GEOMETRY_SCREEN_ONLY_NOT_RELEASED','former_slots':probes,
  'continuous_floor_missing_volume_mm3':missing,
  'floor_ray_count':len(samples),'minimum_sampled_floor_mm':min(samples),
  'blind_bosses':blind,'frame_features':features,
  'minimum_thin_battery_guide_overlap_mm':bar_back+battery_min_thickness-guide_front,
  'battery_bar_beam_sensitivity':beam,'meshes':meshes,
  'pcbs_unchanged':{n:d['sha256'] for n,d in native['boards'].items()},
  'limitations':['Finite ray sampling is not a water-ingress rating.',
   'The case still has the required three case-screw holes, keys, screen opening and USB opening.',
   'No actual battery, wire strain relief, FPC bend, switch overtravel, motor preload or strength qualification.',
   'Beam sensitivity includes load/material combinations that consume the PCB gap; no drop or strength pass is claimed.'],
  'release_ready':False,'source_sha256':{'build.py':sha(H/'build.py'),'audit_export.py':sha(Path(__file__))}}
 (H/'export-audit.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({k:report[k] for k in ['status','former_slots','floor_ray_count','minimum_sampled_floor_mm','blind_bosses','frame_features']},indent=2))
if __name__=='__main__':
 try:main()
 except Exception as exc:
  (H/'export-audit.json').write_text(json.dumps({'status':'ERROR','error':str(exc),
   'release_ready':False,'source_sha256':{'build.py':sha(H/'build.py'),'audit_export.py':sha(Path(__file__))}},indent=2)+'\n')
  raise
