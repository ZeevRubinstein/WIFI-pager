#!/usr/bin/env python3
"""Create an unsliced native Bambu project from verified print STL meshes.
The final project and toolpaths must subsequently be saved by Bambu Studio GUI.
"""
import json,uuid,zipfile,xml.etree.ElementTree as E
from pathlib import Path
import numpy as np
import trimesh
H=Path(__file__).resolve().parent
NS='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
PN='http://schemas.microsoft.com/3dmanufacturing/production/2015/06'
BN='http://schemas.bambulab.com/package/2021'
RN='http://schemas.openxmlformats.org/package/2006/relationships'
E.register_namespace('',NS);E.register_namespace('p',PN);E.register_namespace('BambuStudio',BN)
q=lambda t:'{'+NS+'}'+t
pq=lambda t:'{'+PN+'}'+t
uid=lambda:str(uuid.uuid4())
def xml(x):return E.tostring(x,encoding='utf-8',xml_declaration=True)
def meta(parent,key,val):E.SubElement(parent,'metadata',key=key,value=str(val))
layout={'front-shell':(32,32),'rear-shell':(119,32),'retaining-frame':(32,109),
 'pcb-fit-gauge':(119,109),'fit-coupon':(32,181),'key-1':(110,181),'key-2':(127,181),'key-3':(144,181),'key-4':(161,181)}
model=E.Element(q('model'),unit='millimeter',attrib={'{http://www.w3.org/XML/1998/namespace}lang':'en-US','requiredextensions':'p'})
for n,v in [('Application','BambuStudio-02.04.00.70'),('BambuStudio:3mfVersion','1'),('Title','Pager plastics R1 / both unchanged PCBs'),('CreationDate','2026-12-04')]:E.SubElement(model,q('metadata'),name=n).text=v
resources=E.SubElement(model,q('resources'));build=E.SubElement(model,q('build'),{pq('UUID'):uid()})
config=E.Element('config');plate=E.Element('plate');meta(plate,'plater_id',1);meta(plate,'plater_name','R1 complete plastics + fit checks');meta(plate,'locked','false')
rels=E.Element('Relationships',xmlns=RN);files={};records=[]
for index,(name,(x,y)) in enumerate(layout.items(),1):
 f=H/'stl'/f'{name}-print.stl';m=trimesh.load(f,force='mesh')
 assert m.is_watertight,(name,'invalid exported STL')
 center=(m.bounds[0]+m.bounds[1])/2;vv=m.vertices-center
 part_id=2*index-1;obj_id=2*index;path=f'/3D/Objects/object_{index}.model'
 sub=E.Element(q('model'),unit='millimeter');res=E.SubElement(sub,q('resources'));o=E.SubElement(res,q('object'),id=str(part_id),type='model');me=E.SubElement(o,q('mesh'));vs=E.SubElement(me,q('vertices'));fs=E.SubElement(me,q('triangles'))
 for v in vv:E.SubElement(vs,q('vertex'),{a:format(float(b),'.9g') for a,b in zip('xyz',v)})
 for t in m.faces:E.SubElement(fs,q('triangle'),{a:str(int(b)) for a,b in zip(['v1','v2','v3'],t)})
 files[path.lstrip('/')]=xml(sub)
 obj=E.SubElement(resources,q('object'),{'id':str(obj_id),'type':'model',pq('UUID'):uid()});comps=E.SubElement(obj,q('components'))
 E.SubElement(comps,q('component'),{pq('path'):path,'objectid':str(part_id),pq('UUID'):uid(),'transform':'1 0 0 0 1 0 0 0 1 0 0 0'})
 transform='1 0 0 0 1 0 0 0 1 '+' '.join(format(float(v),'.9g') for v in [x+center[0],y+center[1],center[2]])
 E.SubElement(build,q('item'),{'objectid':str(obj_id),pq('UUID'):uid(),'transform':transform,'printable':'1'})
 cfg=E.SubElement(config,'object',id=str(obj_id));meta(cfg,'name',f.name);meta(cfg,'extruder',1);E.SubElement(cfg,'metadata',face_count=str(len(m.faces)))
 part=E.SubElement(cfg,'part',id=str(part_id),subtype='normal_part')
 for k,v in {'name':f.name,'matrix':'1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1','source_file':f.name,'source_object_id':0,'source_volume_id':0,**{'source_offset_'+a:format(float(v),'.9g') for a,v in zip('xyz',center)}}.items():meta(part,k,v)
 E.SubElement(part,'mesh_stat',face_count=str(len(m.faces)),edges_fixed='0',degenerate_facets='0',facets_removed='0',facets_reversed='0',backwards_edges='0')
 instance=E.SubElement(plate,'model_instance');meta(instance,'object_id',obj_id);meta(instance,'instance_id',0);meta(instance,'identify_id',index)
 E.SubElement(rels,'Relationship',Target=path,Id=f'rel-{index}',Type='http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel')
 records.append({'name':name,'source':f.name,'origin_on_plate_mm':[x,y,0],'bounds_mm':(m.bounds+[x,y,0]).tolist(),'triangles':len(m.faces)})
config.append(plate)
with zipfile.ZipFile(H.parent/'slicing/compact-pager-X1C-0.4-PLA-fit.3mf') as z:
 settings=json.loads(z.read('Metadata/project_settings.config'))
 files['[Content_Types].xml']=z.read('[Content_Types].xml');files['_rels/.rels']=z.read('_rels/.rels')
settings.update({'wall_loops':'4','top_shell_layers':'5','bottom_shell_layers':'5','sparse_infill_density':'25%',
 'sparse_infill_pattern':'gyroid','layer_height':'0.2','initial_layer_print_height':'0.2',
 'enable_support':'1','support_type':'normal(auto)','support_top_z_distance':'0.2','support_bottom_z_distance':'0.2',
 'support_object_xy_distance':'0.35','support_interface_top_layers':'2','support_on_build_plate_only':'0',
 'outer_wall_speed':['45','45'],'inner_wall_speed':['90','90'],'support_speed':['80','80'],
 'support_interface_speed':['40','40'],'brim_width':'4','brim_type':'auto_brim',
 'print_settings_id':'Pager plastics R1 0.20mm 4 walls'})
files.update({'3D/3dmodel.model':xml(model),'3D/_rels/3dmodel.model.rels':xml(rels),
 'Metadata/model_settings.config':xml(config),'Metadata/project_settings.config':json.dumps(settings,indent=2).encode()})
(H/'slicing').mkdir(exist_ok=True)
with zipfile.ZipFile(H/'slicing/pager-plastics-R1-input.3mf','w',zipfile.ZIP_DEFLATED) as z:
 for n,v in files.items():z.writestr(n,v)
(H/'slicing/layout.json').write_text(json.dumps(records,indent=2)+'\n')
print('Prepared 9 objects; GUI slice/save still required.')
