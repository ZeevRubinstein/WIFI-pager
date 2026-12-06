"""Physically lit Blender render using only the extracted CAD triangles.

Run Blender --background --factory-startup --python this.py -- preview|final.
Only materials, cameras, environment and explosion translations are changed.
"""
import bpy,json,sys,math
from pathlib import Path
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

HERE=Path(__file__).resolve().parent
mode=sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else 'preview'
data=np.load(HERE/'scene-triangles.npz')
manifest=json.loads((HERE/'render-manifest.json').read_text())
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene
scene.render.engine='CYCLES';scene.cycles.device='CPU'
scene.cycles.samples=20 if mode=='preview' else 32
scene.cycles.use_denoising=True
scene.cycles.max_bounces=6
scene.render.threads_mode='FIXED';scene.render.threads=8
scene.render.resolution_x=2100;scene.render.resolution_y=2800
scene.render.resolution_percentage=45 if mode=='preview' else 100
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGBA'
scene.render.film_transparent=True
scene.view_settings.view_transform='AgX'
try:scene.view_settings.look='AgX - Medium High Contrast'
except TypeError:pass
scene.view_settings.exposure=0
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.8,.86,1,1)
scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.25

def material(name,color,metal=0,rough=.4):
 m=bpy.data.materials.new(name);m.use_nodes=True
 node=m.node_tree.nodes.get('Principled BSDF')
 node.inputs['Base Color'].default_value=(*[float(c)**2.2 for c in color],1)
 node.inputs['Metallic'].default_value=metal
 node.inputs['Roughness'].default_value=rough
 return m
plastic=material('Printed shell / blue grey',(.29,.43,.53),rough=.38)
keymat=material('Printed keycaps / graphite',(.13,.18,.22),rough=.4)
guide=material('Printed carriers / grey',(.55,.58,.6),rough=.42)
glass=material('LCD envelope / plain glass',(.08,.12,.14),metal=0,rough=.48)
glass.node_tree.nodes.get('Principled BSDF').inputs['Specular IOR Level'].default_value=.13
flex=material('FPC envelope / amber',(.79,.43,.12),metal=.28,rough=.3)
battery=material('Battery envelope / plain silver',(.72,.75,.78),metal=.65,rough=.32)
reserv=material('Unfinished space reservations / teal',(.23,.52,.51),metal=.12,rough=.36)
foam=material('Motor retention pad envelope',(.24,.26,.28),rough=.85)

shifts={p['name']:p['shift'][2] for p in manifest['parts']}
shifts.update(board=122,battery=159,antenna=159,thermistor=159,**{'motor-pad':122},rear=195)
# Keys, springs and guide carriers remain installed in the front subassembly.
for name in shifts:
 if name.startswith(('key','carrier','spring')):shifts[name]=shifts['front']
def world(p,name):
 p=np.asarray(p,dtype=float).copy();p[...,2]+=shifts[name]
 return np.stack([(p[...,0]-35.25)/10,-(p[...,1]-28)/10,(210-p[...,2])/10],axis=-1)

objects=[];counts={}
for p in manifest['parts']:
 name=p['name'];tri=data[name+'_tri'];verts=world(tri.reshape(-1,3),name)
 mesh=bpy.data.meshes.new(name);mesh.from_pydata(verts.tolist(),[],np.arange(len(verts)).reshape(-1,3).tolist());mesh.update()
 obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj);objects.append(obj)
 counts[name]={'source_triangles':len(tri),'render_triangles':len(mesh.polygons),'explosion_Z_mm':shifts[name]}
 if name=='board':
  colors,indices=np.unique(data['board_color'],axis=0,return_inverse=True)
  for i,col in enumerate(colors):
   c=col.astype(float)/255
   if tuple(col)==(34,88,61):mat=material('PCB soldermask appearance',(.12,.32,.23),rough=.4)
   else:
    grey=np.ptp(col)<8;metal=.72 if (grey and col.mean()>90) else .65 if (col[0]>col[2]*1.6 and col[0]>80) else 0
    mat=material('Native CAD material '+str(i),c,metal,.25 if metal else .44)
   obj.data.materials.append(mat)
  obj.data.polygons.foreach_set('material_index',indices.astype(np.int32))
 else:
  mat=plastic if name in ['front','rear'] else keymat if name.startswith('key') else guide if name.startswith('carrier') else reserv if name.startswith('spring') or name in ['antenna','thermistor'] else glass if name=='lcd' else flex if name=='flex' else battery if name=='battery' else foam
  obj.data.materials.append(mat)

sys.path.insert(0,str(HERE))
from detail_models import add_details
add_details(HERE,world,material,objects)
bpy.context.view_layer.update()

def aim(obj,target):obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
def area(name,loc,power,size,color,target):
 light=bpy.data.lights.new(name,'AREA');light.energy=power;light.shape='DISK';light.size=size;light.color=color
 obj=bpy.data.objects.new(name,light);bpy.context.collection.objects.link(obj);obj.location=loc;aim(obj,target)
area('Large softbox',(-12,-18,29),2400,13,(1,.95,.9),(0,0,10))
area('Cool fill',(14,-6,14),1750,16,(.92,.96,1),(0,0,9))
area('Rear rim',(-7,12,25),2600,10,(1,1,1),(0,0,11))

camdata=bpy.data.cameras.new('CAD camera');cam=bpy.data.objects.new('CAD camera',camdata);bpy.context.collection.objects.link(cam)
target=Vector((0,0,10));cam.location=target+Vector((16,-43,27));aim(cam,target)
camdata.type='ORTHO';camdata.ortho_scale=28;scene.camera=cam
bpy.context.view_layer.update()
# Arrange five rigid assembly groups, with identical visible gaps and a shared
# vertical centreline. This is a presentation transform, never a PCB edit.
def group_name(name):
 if name=='front' or name.startswith(('key','carrier','spring')):return 'front'
 if name in ['lcd','flex'] or name.startswith('LCD.'):return 'lcd'
 if name in ['board','motor-pad']:return 'board'
 if name in ['battery','antenna','thermistor'] or name.startswith('BAT.'):return 'battery'
 if name=='rear':return 'rear'
 raise ValueError(name)
groups={name:[] for name in ['front','lcd','board','battery','rear']}
for obj in objects:groups[group_name(obj.name)].append(obj)
right=cam.matrix_world.to_quaternion()@Vector((1,0,0))
up=cam.matrix_world.to_quaternion()@Vector((0,1,0))
def local_bounds(items):
 result=[];inv=np.array(cam.matrix_world.inverted())
 for obj in items:
  if obj.hide_render:continue
  if obj.type=='MESH':
   vv=np.empty(len(obj.data.vertices)*3);obj.data.vertices.foreach_get('co',vv);vv=vv.reshape(-1,3)
  else:vv=np.array(obj.bound_box)
  m=inv@np.array(obj.matrix_world);result.append(vv@m[:3,:3].T+m[:3,3])
 vv=np.concatenate(result);return vv.min(0),vv.max(0)
layout=[];group_shift={};cursor=12.;gap=.95
for name,items in groups.items():
 body=[o for o in items if o.name in ['front','lcd','flex','board','rear','BAT.pouch','BAT.protection-tape']]
 lo,hi=local_bounds(items);bl,bh=local_bounds(body)
 dx=-(bl[0]+bh[0])/2;dy=cursor-hi[1]
 delta=right*float(dx)+up*float(dy);group_shift[name]=delta
 for obj in items:obj.location+=delta
 bpy.context.view_layer.update()
 after_lo,after_hi=local_bounds(items);body_lo,body_hi=local_bounds(body)
 layout.append({'group':name,'top':float(after_hi[1]),'bottom':float(after_lo[1]),
    'body_centre_x':float((body_lo[0]+body_hi[0])/2),'translation_world':list(delta)})
 cursor=after_lo[1]-gap
gaps=[layout[i]['bottom']-layout[i+1]['top'] for i in range(len(layout)-1)]
assert max(abs(g-gap) for g in gaps)<1e-4,gaps
assert max(abs(r['body_centre_x']) for r in layout)<1e-4
points=[o.matrix_world@Vector(c) for o in objects if not o.hide_render for c in o.bound_box]
inv=cam.matrix_world.inverted();local=np.array([tuple(inv@p) for p in points])
centre=(local[:,:2].min(0)+local[:,:2].max(0))/2
cam.location+=cam.matrix_world.to_quaternion()@Vector((float(centre[0]),float(centre[1]),0))
bpy.context.view_layer.update()
for _ in range(2):
 uv=np.array([tuple(world_to_camera_view(scene,cam,p))[:2] for p in points])
 span=uv.max(0)-uv.min(0);camdata.ortho_scale*=max(span[0]/.62,span[1]/.87)
 bpy.context.view_layer.update()

# Floor is placed after presentation transforms, so the lowest shell casts a
# contact shadow without being clipped or sunk into the floor.
floor_z=min((o.matrix_world@Vector(c)).z for o in objects if not o.hide_render for c in o.bound_box)-.025
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,floor_z))
floor=bpy.context.object;floor.name='STUDIO / floor';floor.is_shadow_catcher=True
floor.hide_render=True
floor.data.materials.append(material('Studio floor',(.9,.92,.94),rough=.6))

anchors={'front':('Front shell + keys',[2,44,0]),'lcd':('ER-TFT024IPS-3 LCD',[2,33,1.35]),
 'board':('JLCPCB assembly',[2,38,11.45]),
 'battery':('LP503562 battery',[4,38,15.2]),'rear':('Rear shell',[1,42,22])}
projected={}
for name,(label,p) in anchors.items():
 v=world_to_camera_view(scene,cam,Vector(world(p,name))+group_shift[group_name(name)])
 projected[name]={'label':label,'uv':[v.x,v.y]}
# Exact board coordinates for the two named ICs.
for name,p in [('U1',[15,15,8.25]),('U4',[32,12,10.2])]:
 v=world_to_camera_view(scene,cam,Vector(world(p,'board'))+group_shift['board'])
 projected[name]={'label':name,'uv':[v.x,v.y]}
(HERE/'studio-scene-audit.json').write_text(json.dumps({'mode':mode,'mesh_counts':counts,'projected_labels':projected,
 'layer_layout':layout,'equal_projected_gaps':gaps,'body_centreline_max_error':max(abs(r['body_centre_x']) for r in layout),
 'presentation':{'main_layers':5,'keys_installed_in_front_shell':True,'floor_shadow_visible':False,'background':'white after compositing'},
 'geometry_policy':'Board/plastic source triangles unchanged. Detailed LCD/battery render additions are reconstructed from retained manufacturer drawings; see detail-models-provenance.json.',
 'source_sha256':manifest['source_board_sha256'],'environment_objects':['floor','lights','camera'],
 'missing_body_models':manifest['missing_body_models']},indent=2)+'\n')
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'jlc-pager-studio.blend'))
scene.render.filepath=str(HERE/('studio-'+mode+'.png'))
bpy.ops.render.render(write_still=True)
