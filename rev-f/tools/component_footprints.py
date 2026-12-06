"""Reference footprints for the S3 module and selected power inductor."""
from pathlib import Path
from sexpr import Atom as A,parse,dump,child,children,form as f

def rect(root,layer,x1,y1,x2,y2):
    root.append(f('fp_rect',f('start',x1,y1),f('end',x2,y2),f('stroke',f('width',.1),f('type',A('solid'))),f('fill',A('none')),f('layer',layer)))

def write_component_footprints(stock,out):
    dest=Path(out)/'footprints/Pager.pretty';dest.mkdir(parents=True,exist_ok=True)
    root=parse((Path(stock)/'RF_Module.pretty/ESP32-S2-MINI-1.kicad_mod').read_text())
    root[1]='ESP32-S3-MINI-1_ManufacturerLand'
    child(root,'descr')[1]='ESP32-S3-MINI-1: 15.4x20.5mm. Copper from Espressif v1.7 p45 and manufacturer DXF; center lands 1.2mm, one 0.6mm chamfer. Thermal vias and final RF assembly still require layout qualification.'
    root[:]=[n for n in root if not(isinstance(n,list) and n[0] in {'model','fp_line','fp_rect','fp_poly','fp_circle','fp_text'})]
    for prop in children(root,'property'):
        if prop[1]=='Value':prop[2]='ESP32-S3-MINI-1-N8'
    for pad in children(root,'pad'):
        if pad[1]!='61':continue
        child(pad,'size')[1:]=[1.2,1.2]
        pad[:]=[n for n in pad if not(isinstance(n,list) and n[0] in {'roundrect_rratio','chamfer_ratio','chamfer'})]
        x,y=map(float,child(pad,'at')[1:3])
        if abs(x+1.65)<1e-6 and abs(y-.9)<1e-6:
            pad[3]=A('roundrect');pad.extend([f('roundrect_rratio',0),f('chamfer_ratio',.5),f('chamfer',A('top_left'))])
        else:pad[3]=A('rect')
    rect(root,'F.Fab',-7.7,-10.25,7.7,10.25)
    rect(root,'F.Fab',-7.7,-10.25,7.7,-5.2)
    rect(root,'F.CrtYd',-7.95,-10.5,7.95,10.5)
    rect(root,'Dwgs.User',-22.7,-25.25,22.7,-5.2)
    for zone in children(root,'zone'):
        for poly in children(zone,'polygon'):
            for point in children(child(poly,'pts'),'xy'):
                old_y=float(point[2])
                if abs(old_y+24.75)<.01:point[2]=-25.25
                if abs(old_y+5.25)<.01:point[2]=-5.2
    (dest/(root[1]+'.kicad_mod')).write_text(dump(root)+'\n')
    # Coilcraft document 745-3: 0.98 x 3.4 mm lands, centers 2.37 mm apart.
    name='Coilcraft_XFL4020_4x4mm'
    root=f('footprint',name,f('version',20241229),f('generator',A('pcbnew')),f('layer','F.Cu'),
        f('descr','Coilcraft XFL4020, document 745-3 2026-03-10 p3 recommended copper; height max2.10mm. Winding-start orientation to be identified on assembly drawing.'),f('attr',A('smd')))
    for key,value,y in [('Reference','L?',-3),('Value','XFL4020-222MEC',3)]:
        root.append(f('property',key,value,f('at',0,y),f('layer','F.Fab'),f('effects',f('font',f('size',1,1),f('thickness',.15)))))
    for pin,x in [('1',-1.185),('2',1.185)]:root.append(f('pad',pin,A('smd'),A('rect'),f('at',x,0),f('size',.98,3.4),f('layers','F.Cu','F.Paste','F.Mask')))
    rect(root,'F.Fab',-2,-2,2,2);rect(root,'F.CrtYd',-2.45,-2.45,2.45,2.45)
    (dest/(name+'.kicad_mod')).write_text(dump(root)+'\n')
