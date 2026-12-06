"""Extract actual KiCad GLB and unchanged STL triangles into one mm coordinate frame.

Run with .tools/geometry/bin/python. Produces deterministic render inputs and
assembled/exploded GLB scenes; no generative images or invented component bodies.
"""
import hashlib,json
from pathlib import Path
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
ENC=HERE.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
audit=json.loads((HERE/'board-model-audit.json').read_text())
assert sha(ROOT/audit['source'])==audit['source_sha256']
config=json.loads((ENC.parent/'compact-radio/mechanical-layout.json').read_text())
source=trimesh.load(HERE/'jlc-board-render.glb',process=False)
parts=[]
native_front=float(audit['pcb_nominal_thickness_mm'])
pcb_z=11.45
bt=[];bc=[];omitted_mask_faces=0
for node in source.graph.nodes_geometry:
 transform,name=source.graph[node];mesh=source.geometry[name]
 # KiCad 9's GLB mask sheets cap NPTH holes. Render the already-drilled
 # native board solid in mask green instead; do not fabricate replacement holes.
 if '_soldermask' in name:
  omitted_mask_faces+=len(mesh.faces)
  continue
 p=trimesh.transform_points(mesh.vertices,transform)*1000
 # KiCad GLB: X=board X, Y=height above back, Z=board Y, units metres.
 world=np.stack([p[:,0],p[:,2],pcb_z+native_front-p[:,1]],axis=1)
 tri=world[mesh.faces]
 color=np.array(getattr(mesh.visual.material,'baseColorFactor',[128,128,128,255])[:3],dtype=np.uint8)
 if '_PCB' in name:color=np.array([34,88,61],dtype=np.uint8)
 bt.append(tri);bc.append(np.tile(color,(len(tri),1)))
board_tri=np.concatenate(bt);board_col=np.concatenate(bc)
parts.append({'name':'board','tri':board_tri,'color':board_col,'shift':[0,0,139],
 'kind':'native KiCad board + 99 attached component models','source':'jlc-board-render.glb'})
files=[]
def stl(name,path,color,shift,kind):
 mesh=trimesh.load(path,process=False)
 tri=np.array(mesh.triangles)
 parts.append({'name':name,'tri':tri,'color':np.tile(color,(len(tri),1)),
   'shift':shift,'kind':kind,'source':str(path.relative_to(ROOT))})
 files.append({'name':name,'path':str(path.relative_to(ROOT)), 'sha256':sha(path),
   'triangles':len(tri),'bounds_mm':mesh.bounds.tolist(),'explosion_translation_mm':shift,'kind':kind})
keydir=ENC/'key-mechanism/stl'
base=ENC/'prototype-stl'
stl('front',keydir/'front-assembly.stl',[105,151,180],[0,0,0],'exact printed STL, latest key-mechanism candidate')
stl('lcd',base/'panel-envelope-assembly.stl',[76,94,106],[0,0,34],'existing LCD envelope STL')
stl('flex',base/'flex-envelope-assembly.stl',[205,125,56],[0,0,34],'existing folded FPC envelope STL')
for i in range(1,5):
 stl(f'key{i}',keydir/f'key{i}-assembly.stl',[106,89,142],[0,0,59],'exact printed key STL')
 stl(f'carrier{i}',keydir/f'carrier{i}-assembly.stl',[202,141,70],[0,0,74],'exact printed guide carrier STL')
 stl(f'spring{i}',keydir/f'spring{i}-envelope-assembly.stl',[65,151,151],[0,0,65],'existing spring envelope STL; not a helix model')
stl('battery',base/'battery-envelope-assembly.stl',[210,171,83],[0,0,177],'existing battery envelope STL; battery unselected')
stl('antenna',base/'antenna-reservation-assembly.stl',[65,151,151],[0,0,177],'existing antenna reservation STL; placement unqualified')
stl('thermistor',base/'thermistor-reservation-assembly.stl',[65,151,151],[0,0,177],'existing thermistor reservation STL')
stl('motor-pad',base/'motor-pad-envelope-assembly.stl',[180,112,98],[0,0,139],'existing motor retention pad envelope STL; motor body unavailable')
stl('rear',keydir/'rear-assembly.stl',[124,157,137],[0,0,212],'exact printed STL, latest key-mechanism candidate')

# All three real mounting holes must remain open through the rendered board.
a,b,c=board_tri[:,0,:2],board_tri[:,1,:2],board_tri[:,2,:2]
den=(b[:,1]-c[:,1])*(a[:,0]-c[:,0])+(c[:,0]-b[:,0])*(a[:,1]-c[:,1])
valid=np.abs(den)>1e-10;safe=np.where(valid,den,1)
hole_checks=[]
for fp in audit['footprints']:
 if not fp['ref'].startswith('H'):continue
 x,y=fp['pads'][0]['xy']
 u=((b[:,1]-c[:,1])*(x-c[:,0])+(c[:,0]-b[:,0])*(y-c[:,1]))/safe
 v=((c[:,1]-a[:,1])*(x-c[:,0])+(a[:,0]-c[:,0])*(y-c[:,1]))/safe
 hits=int(np.sum(valid&(u>=0)&(v>=0)&((1-u-v)>=0)))
 assert hits==0,(fp['ref'],'mounting hole capped in rendered geometry',hits)
 hole_checks.append({'ref':fp['ref'],'xy_mm':[x,y],'covering_triangles':hits})

arrays={}
for p in parts:
 arrays[p['name']+'_tri']=np.asarray(p['tri'],dtype=np.float32)
 arrays[p['name']+'_color']=np.asarray(p['color'],dtype=np.uint8)
np.savez_compressed(HERE/'scene-triangles.npz',**arrays)

# These GLB files retain actual geometry and separate named objects. Millimetres
# become metres; axes remain the declared X-right/Y-down/Z-toward-rear frame.
for exploded,filename in [(False,'jlc-pager-assembled.glb'),(True,'jlc-pager-exploded.glb')]:
 scene=trimesh.Scene()
 for p in parts:
  tri=p['tri']+(np.array(p['shift']) if exploded else 0)
  mesh=trimesh.Trimesh(vertices=tri.reshape(-1,3)/1000,
     faces=np.arange(tri.size//3).reshape(-1,3),process=False)
  mesh.visual.vertex_colors=np.repeat(np.column_stack([p['color'],np.full(len(tri),255)]),3,axis=0)
  scene.add_geometry(mesh,geom_name=p['name'],node_name=p['name'])
 scene.export(HERE/filename)

report={'mode':'deterministic CAD mesh rendering; no image generation',
 'source_board':audit['source'],'source_board_sha256':audit['source_sha256'],
 'coordinate_frame':'millimetres; X right, Y down, Z toward rear; PCB front at Z=11.45',
 'board_nominal_thickness_mm':native_front,'case_mm':[70.5,56,22],
 'board_bounds_mm':np.array([board_tri.reshape(-1,3).min(0),board_tri.reshape(-1,3).max(0)]).tolist(),
 'board_triangle_count':len(board_tri),'footprints':audit['footprint_count'],
 'mounting_holes_open':hole_checks,
 'render_layer_filter':{'omitted_export_mask_triangles':omitted_mask_faces,
   'reason':'KiCad 9 GLB soldermask sheets cap NPTH holes. Native drilled board solid is rendered green; no replacement hole geometry was generated.'},
 'pcba_components':audit['assembly_components'],
 'component_body_models':audit['assembly_components']-len(audit['missing_body_models']),
 'missing_body_models':audit['missing_body_models'],'case_installed_motor_M1':'footprint retained; no body model',
 'inputs':files,'parts':[{k:v for k,v in p.items() if k not in ['tri','color']} for p in parts],
 'limitations':['Exploded view uses translations only; no STL vertex scaling or geometry edits.',
   'LCD, FPC, battery, springs, antenna, thermistor and motor pad are existing envelope/reservation meshes, not detailed product CAD.',
   'No invented cables, fasteners, textures or missing component bodies.',
   'Library component meshes are package CAD; this image does not qualify tolerances or physical fit.',
   'Latest key-mechanism STLs remain unqualified prototypes; not the previously saved Bambu plate.',
   'Native footprint graphics mark missing bodies, including the separate case-installed M1 motor.']}
(HERE/'render-manifest.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ['board_triangle_count','component_body_models','missing_body_models','case_mm']}))
