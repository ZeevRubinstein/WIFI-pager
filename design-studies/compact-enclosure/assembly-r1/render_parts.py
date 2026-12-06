"""Render only the actual released print STL triangles; no generated imagery."""
import bpy, struct, json
from pathlib import Path
from mathutils import Vector
H=Path(__file__).resolve().parent
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=16;s.cycles.use_denoising=True
s.render.threads_mode='FIXED';s.render.threads=8
s.render.resolution_x=1800;s.render.resolution_y=1450;s.render.resolution_percentage=100
s.world.use_nodes=True;s.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.8,.85,1,1)
s.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.45
s.view_settings.view_transform='AgX'
def mat(name,color):
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
 p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.48
 return m
shell=mat('Shell',(.16,.29,.38));frame=mat('Retaining frame',(.36,.46,.5));key=mat('Four keys',(.07,.13,.18));fixture=mat('Checking fixtures',(.55,.58,.57))
layout={'front-shell':(0,0),'rear-shell':(88,0),'retaining-frame':(0,82),'pcb-fit-gauge':(88,82),'fit-coupon':(0,160),'key-1':(88,166),'key-2':(106,166),'key-3':(124,166),'key-4':(142,166)}
for name,(x,y) in layout.items():
 b=(H/'stl'/f'{name}-print.stl').read_bytes();n=struct.unpack_from('<I',b,80)[0];vv=[]
 for i in range(n):
  a=struct.unpack_from('<12f',b,84+50*i)
  for j in (3,6,9):vv.append(((a[j]+x)/10,(-a[j+1]-y)/10,a[j+2]/10))
 me=bpy.data.meshes.new(name);me.from_pydata(vv,[],[(i,i+1,i+2) for i in range(0,len(vv),3)]);me.update()
 ob=bpy.data.objects.new(name,me);bpy.context.collection.objects.link(ob)
 ob.data.materials.append(shell if name.endswith('shell') else frame if name=='retaining-frame' else key if name.startswith('key') else fixture)
camera_data=bpy.data.cameras.new('Camera');camera=bpy.data.objects.new('Camera',camera_data);bpy.context.collection.objects.link(camera)
target=Vector((8,-9.5,0));camera.location=(10,-25,40);camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler();camera_data.type='ORTHO';camera_data.ortho_scale=24;s.camera=camera
for name,loc,power,size in [('Key',(-8,-4,25),3500,15),('Fill',(22,-14,17),2300,12)]:
 d=bpy.data.lights.new(name,'AREA');d.energy=power;d.shape='DISK';d.size=size;o=bpy.data.objects.new(name,d);bpy.context.collection.objects.link(o);o.location=loc;o.rotation_euler=(target-o.location).to_track_quat('-Z','Y').to_euler()
s.render.film_transparent=True;s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGBA';s.render.filepath=str(H/'parts-cad.png')
bpy.ops.wm.save_as_mainfile(filepath=str(H/'parts-cad.blend'));bpy.ops.render.render(write_still=True)
