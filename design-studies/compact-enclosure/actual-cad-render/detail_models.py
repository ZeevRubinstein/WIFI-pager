"""Render-only LCD and battery construction, dimensioned from retained drawings.

Outer dimensions, active area and connector pitch are sourced. Internal layer
splits, pouch edge radii, tape/seam widths and free cable pose are visual details,
not manufacturer-toleranced CAD or a new enclosure fit qualification.
"""
import bpy,json,math,hashlib
import numpy as np
from mathutils import Vector

def add_details(here,world,material,objects):
 created=[]
 def plane(name,xywh,z,group,mat):
  x,y,w,h=xywh;v=world([[x,y,z],[x+w,y,z],[x+w,y+h,z],[x,y+h,z]],group)
  mesh=bpy.data.meshes.new(name);mesh.from_pydata(v.tolist(),[],[(0,3,2,1)]);mesh.update()
  uv=mesh.uv_layers.new(name='UVMap');coords=[(0,1),(1,1),(1,0),(0,0)]
  for loop in mesh.loops:uv.data[loop.index].uv=coords[loop.vertex_index]
  obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj);obj.data.materials.append(mat);created.append(obj)
  return obj
 def block(name,origin,size,group,mat,bevel=0):
  p=np.asarray(origin);s=np.asarray(size)
  bpy.ops.mesh.primitive_cube_add(size=1,location=world(p+s/2,group));o=bpy.context.object;o.name=name
  o.dimensions=s/10;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
  if bevel:
   m=o.modifiers.new('Pouch edge rounding / visual detail','BEVEL');m.width=bevel/10;m.segments=4
   bpy.context.view_layer.objects.active=o;bpy.ops.object.modifier_apply(modifier=m.name)
  o.data.materials.append(mat);created.append(o);return o
 def picture(name,path,emission=0):
  m=material(name,(1,1,1),rough=.5);node=m.node_tree.nodes.get('Principled BSDF')
  tex=m.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(path));tex.image.pack();tex.interpolation='Closest'
  m.node_tree.links.new(tex.outputs['Color'],node.inputs['Base Color'])
  m.node_tree.links.new(tex.outputs['Alpha'],node.inputs['Alpha'])
  node.inputs['Specular IOR Level'].default_value=.12
  if emission:
   m.node_tree.links.new(tex.outputs['Color'],node.inputs['Emission Color']);node.inputs['Emission Strength'].default_value=emission
  return m

 # ER-TFT024IPS-3: keep the actual 59.46 x 42.72 x 2.3 mm panel STL
 # as the metal-backed body; define the visible/active areas from page 6.
 steel=material('LCD metal backing',(.55,.58,.60),metal=.7,rough=.29)
 glass=material('LCD glass and black mask',(.045,.055,.06),rough=.4)
 glass.node_tree.nodes.get('Principled BSDF').inputs['Specular IOR Level'].default_value=.12
 o=bpy.data.objects['lcd'];o.data.materials.clear();o.data.materials.append(steel)
 plane('LCD.front-glass',[2.35,3.35,58.76,42.02],1.335,'lcd',glass)
 view=material('LCD viewing-area border',(.08,.09,.095),rough=.45)
 plane('LCD.visible-area',[3.9,5.0,50.96,38.72],1.325,'lcd',view)
 screen=picture('Actual backend sample bitmap',here/'models/screen-actual-backend.png',emission=.12)
 plane('LCD.active-area',[4.9,6.0,48.96,36.72],1.315,'lcd',screen)
 # Real documented 50 contacts: 0.50 mm pitch, 0.35 mm conductor width,
 # on the conductor face of the retained folded FPC tip.
 gold=material('FPC exposed contacts',(.9,.65,.22),metal=.75,rough=.27)
 stiff=material('FPC stiffener',(.17,.22,.29),rough=.45)
 plane('LCD.FPC-stiffener',[53.18345,11.61,5,25.5],10.59,'flex',stiff)
 for i in range(50):
  # Bottom-contact conductor face is toward the board, not the visible stiffener.
  plane('LCD.FPC-contact-%02d'%(i+1),[53.18345,12.11+i*.5-.175,5,.35],10.91,'flex',gold)

 # PKCELL LP503562 candidate, nominal 62 x 35 x 5 mm protected pack.
 # The original maximum-size reservation remains retained but hidden in render.
 bpy.data.objects['battery'].hide_render=True
 foil=material('Battery aluminium pouch',(.77,.79,.81),metal=.8,rough=.34)
 # Subtle foil surface shading only; it does not displace the pack geometry.
 nodes=foil.node_tree.nodes;noise=nodes.new('ShaderNodeTexNoise');noise.inputs['Scale'].default_value=135
 noise.inputs['Detail'].default_value=2
 bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.13;bump.inputs['Distance'].default_value=.002
 foil.node_tree.links.new(noise.outputs['Fac'],bump.inputs['Height'])
 foil.node_tree.links.new(bump.outputs['Normal'],nodes.get('Principled BSDF').inputs['Normal'])
 tape=material('Battery protection tape',(.9,.54,.10),metal=.05,rough=.35)
 pcb=material('Battery protection board edge',(.1,.3,.19),rough=.55)
 block('BAT.pouch',[4.65,9.9,15.45],[56.5,33.5,4.8],'battery',foil,1.9)
 # Thin heat-sealed flange, rather than a solid rectangular metal block.
 for y in [9.15,43.35]:block('BAT.edge-seal',[4.3,y,17.8],[56.85,.8,.15],'battery',foil,.06)
 block('BAT.end-seal',[4.15,9.2,17.8],[.85,34.9,.15],'battery',foil,.06)
 block('BAT.protection-board',[61.4,10,16.4],[3.9,33.3,.65],'battery',pcb,.1)
 block('BAT.protection-tape',[61.15,9.15,15.4],[5,35,4.9],'battery',tape,.45)
 plane('BAT.print',[12,15,42,23.52],15.44,'battery',picture('Manufacturer battery marking',here/'models/battery-print.png'))

 # 100 mm UL1007 24 AWG leads per drawing. A free exploded pose is used;
 # its route is not a finished in-enclosure harness design.
 red=material('Battery positive lead',(.68,.035,.025),rough=.45)
 black=material('Battery negative lead',(.025,.025,.03),rough=.45)
 ivory=material('JST PHR-2 housing',(.87,.85,.78),rough=.42)
 terminal=material('JST socket openings',(.06,.065,.07),metal=.3,rough=.4)
 start=np.array([66.0,26.65,16.4]);path=[start]
 # A single loose coil keeps the real lead length legible in the exploded view.
 path.append(np.array([70.,26.65,14.4]))
 for t in np.linspace(0,2*math.pi,161)[1:]:
  path.append(np.array([70+10*math.sin(t),16.65+10*math.cos(t),14.4-2*t/(2*math.pi)]))
 path=np.array(path);length=np.linalg.norm(np.diff(path,axis=0),axis=1).sum()
 tail=100-length
 end=path[-1]+np.array([.38,.925,0])*tail
 path=np.vstack([path,end])
 for i,mat in enumerate([black,red]):
  pp=path+np.array([i*1.15,0,0])
  curve=bpy.data.curves.new('BAT.100mm-lead-'+str(i),'CURVE');curve.dimensions='3D';curve.resolution_u=2
  curve.bevel_depth=.05;curve.bevel_resolution=4
  spline=curve.splines.new('POLY');spline.points.add(len(pp)-1)
  for point,xyz in zip(spline.points,world(pp,'battery')):point.co=(*xyz,1)
  obj=bpy.data.objects.new(curve.name,curve);bpy.context.collection.objects.link(obj);obj.data.materials.append(mat);created.append(obj)
 # JST PH catalogue: PHR-2 width 5.8, depth 4.5, height 8, contact pitch 2 mm.
 x,y,z=end+np.array([-.425,0,-1.25])
 block('BAT.JST-PHR-2',[x-2.9,y,z],[5.8,8,4.5],'battery',ivory,.12)
 for dx in [-1,1]:
  block('BAT.JST-contact-window',[x+dx-.48,y+5.2,z-.01],[.96,1.7,.06],'battery',terminal)
 block('BAT.JST-latch',[x-1.9,y+2.3,z-.45],[3.8,1.4,.5],'battery',ivory,.08)

 objects.extend(created)
 root=here.parents[2]
 sources=['references/components/e-panel.pdf','references/shortlist/Adafruit258-PKCELL-503562.pdf','references/shortlist/JST-PH.pdf']
 report={'source_documents':[{'path':s,'sha256':hashlib.sha256((root/s).read_bytes()).hexdigest()} for s in sources],
 'lcd':{'mpn':'ER-TFT024IPS-3','body_mm':[59.46,42.72,2.3],'visible_mm':[50.96,38.72],'active_mm':[48.96,36.72],
   'display_bitmap':'models/screen-actual-backend.png','bitmap_source':'api/pager-render, existing CoreText renderer; sample payload retained',
   'fpc_contact_count':50,'pitch_mm':.5,'contact_width_mm':.35},
 'battery':{'candidate':'PKCELL LP503562 protected pack','nominal_mm':[62,35,5],'voltage':3.7,'capacity_mAh':1200,
   'wire_spec':'UL1007 24 AWG, 100 mm drawing length','rendered_centreline_mm':float(np.linalg.norm(np.diff(path,axis=0),axis=1).sum()),
   'selected_or_purchased':False},
 'connector':{'part':'JST PHR-2','body_mm':[5.8,8,4.5],'pitch_mm':2},
 'reconstruction_limits':['Detailed render models reconstructed from 2D drawings, not supplier STEP models.',
   'Pouch rounding, seal/tape widths, glass appearance, connector window details and cable pose are illustrative where undimensioned.',
   'Source PCB, enclosure STLs and engineering component placement are unchanged.',
   'Battery remains an unpurchased candidate; reversed plug polarity in its drawing still requires physical verification.'],
 'added_render_objects':[o.name for o in created]}
 (here/'detail-models-provenance.json').write_text(json.dumps(report,indent=2)+'\n')
 return created
