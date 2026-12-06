"""Display connector copper and spring-contact motor lands from retained drawings."""
from pathlib import Path
from sexpr import Atom as A,parse,dump,child,children,form as f

def write_display_footprints(stock,out):
    dest=Path(out)/'footprints/Pager.pretty';dest.mkdir(parents=True,exist_ok=True)
    # EDC3-150229-11 pp2/5: bottom-contact FH12, 35 or more positions.
    # Keep manufacturer pin numbers. The folded panel uses the reverse order.
    source=Path(stock)/'Connector_FFC-FPC.pretty/Hirose_FH12-50S-0.5SH_1x50-1MP_P0.50mm_Horizontal.kicad_mod'
    root=parse(source.read_text());root[1]='Hirose_FH12-50S-0.5SH_BottomContact'
    root[:]=[n for n in root if not(isinstance(n,list) and n[0]=='model')]
    child(root,'descr')[1]='FH12-50S-0.5SH(55), BOTTOM contact. EDC3-150229-11 pp2/5. Physical pad numbering; folded ER-TFT024IPS-3 panel pin n mates pad 51-n. No qualified 3D model.'
    for prop in children(root,'property'):
        if prop[1]=='Value':prop[2]=root[1]
    # Manufacturer stencil .25 +/-.03 by 1.3 +/-.1; shrink copper .025
    # on each side: .25 by 1.25. This remains within both stencil limits.
    for pad in children(root,'pad'):
        if str(pad[1]).isdigit():pad.append(f('solder_paste_margin',-.025))
    root.append(f('fp_text',A('user'),'BOTTOM CONTACT',f('at',0,6.5),f('layer','F.Fab'),f('effects',f('font',f('size',.8,.8),f('thickness',.12)))))
    (dest/(root[1]+'.kicad_mod')).write_text(dump(root)+'\n')
    name='KOTL_Z4TH3B0791626_SpringContacts'
    root=f('footprint',name,f('version',20241229),f('generator',A('pcbnew')),f('layer','F.Cu'),
        f('descr','KOTL-B-417 p8 working PCB lands. Spring contacts; NO solder paste or reflow. Mechanical retention and contact force pending.'),f('attr',A('smd')))
    for label,value,y in [('Reference','M?',-4),('Value',name,4)]:
        root.append(f('property',label,value,f('at',3,y),f('layer','F.Fab'),f('effects',f('font',f('size',.7,.7),f('thickness',.1)))))
    # Datum x=0 is the manufacturer's standard line at the front of the motor
    # body. Rear-view + terminal is left; in component-side plan it is y=-1.35.
    for number,y in [('1',-1.35),('2',1.35)]:
        root.append(f('pad',number,A('smd'),A('rect'),f('at',8,y),f('size',3,2.2),f('layers','F.Cu','F.Mask')))
    for layer,x1,y1,x2,y2 in [('F.Fab',0,-2.5,8.7,2.5),('F.CrtYd',-4.4,-3.2,10.1,3.2)]:
        root.append(f('fp_rect',f('start',x1,y1),f('end',x2,y2),f('stroke',f('width',.1),f('type',A('solid'))),f('fill',A('none')),f('layer',layer)))
    root.append(f('fp_text',A('user'),'NO PASTE - CASE RETENTION',f('at',3,5),f('layer','F.Fab'),f('effects',f('font',f('size',.7,.7),f('thickness',.1)))))
    (dest/(name+'.kicad_mod')).write_text(dump(root)+'\n')
