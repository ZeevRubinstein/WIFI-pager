#!/usr/bin/env python3
"""Compose generated standalone circuits into a single multi-sheet PCB project."""
import copy,json
from pathlib import Path
from uuid import uuid5,NAMESPACE_URL
from sexpr import Atom as A,parse,dump,child,children,form as f
from native_schematic import effect
ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
def uid(key):return str(uuid5(NAMESPACE_URL,'wifi-pager/rev-f/integrated/'+key))
root=f('kicad_sch',f('version',20250114),f('generator',A('eeschema')),f('uuid',uid('root')),f('paper','A4'),
 f('title_block',f('title','Wi-Fi pager Rev F - single PCB'),f('rev','F-draft'),f('comment',1,'DRAFT: component qualification, PCB and mechanical integration incomplete')),f('lib_symbols'))
target=EDA/'sheets';target.mkdir(exist_ok=True)
seen_refs={}
for index,(name,title) in enumerate([('power','Power and battery temperature protection'),('control','ESP32, boot, keys and service'),('usb','USB-C sink and programming'),('display','Display and vibration')],2):
 sub=parse((EDA/('Pager-F-'+name+'.kicad_sch')).read_text())
 for node in sub:
  if not isinstance(node,list):continue
  if node[0]=='label':
   node[0]=A('global_label');node.insert(2,f('shape',A('bidirectional')))
  if node[0]=='symbol':
   ref=next(p[2] for p in children(node,'property') if p[1]=='Reference')
   assert ref not in seen_refs, f'Duplicate reference {ref}: {seen_refs.get(ref)} and {name}'
   seen_refs[ref]=name
   inst=child(node,'instances');inst[:]=f('instances',f('project','Pager-F',f('path','/'+uid('root')+'/'+uid(name),f('reference',ref),f('unit',1))))
 (target/(name+'.kicad_sch')).write_text(dump(sub)+'\n')
 x=20+135*((index-2)%2);y=40+65*((index-2)//2)
 root.append(f('sheet',f('at',x,y),f('size',120,35),f('stroke',f('width',.1524),f('type',A('solid'))),f('fill',f('color',0,0,0,0)),f('uuid',uid(name)),
  f('property','Sheetname',title,f('at',x,y-2,0),effect(left=True)),
  f('property','Sheetfile','sheets/'+name+'.kicad_sch',f('at',x,y+37,0),effect(left=True)),
  f('instances',f('project','Pager-F',f('path','/'+uid('root'),f('page',str(index)))))))
root.append(f('text','All sheets belong to ONE populated PCB. Draft interfaces are connected by named global nets.',f('at',20,160,0),effect(1.27,left=True),f('uuid',uid('note'))))
root.append(f('sheet_instances',f('path','/',f('page','1'))));root.append(f('embedded_fonts',A('no')))
(EDA/'Pager-F.kicad_sch').write_text(dump(root)+'\n')
p=EDA/'Pager-F.kicad_pro'
if not p.exists():p.write_text(json.dumps({'meta':{'filename':p.name,'version':1}},indent=2)+'\n')
print(EDA/'Pager-F.kicad_sch')
