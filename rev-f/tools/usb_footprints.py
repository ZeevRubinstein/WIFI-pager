"""Project copies with copper lands from the retained TI reference drawings."""
from pathlib import Path
from sexpr import Atom as A,parse,dump,child,children,form as f

def write_usb_footprints(stock,out):
    stock=Path(stock);out=Path(out)
    dest=out/'footprints/Pager.pretty';dest.mkdir(parents=True,exist_ok=True)
    # KiCad expands NPTH F&B.Cu to *.Cu when a footprint enters a 4-layer
    # board. Preserve that physical all-layer drilling in the library copy,
    # avoiding a false library mismatch without changing any GCT dimensions.
    name='GCT_USB4105_GF_A'
    root=parse((stock/'Connector_USB.pretty/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.kicad_mod').read_text())
    root[1]=name
    for prop in children(root,'property'):
        if prop[1]=='Value':prop[2]='USB4105-GF-A'
    for pad in children(root,'pad'):
        if pad[2]=='np_thru_hole':child(pad,'layers')[1:]=['*.Cu','*.Mask']
    child(root,'descr')[1]+=' Project copy: locating NPTH clearance explicitly spans all copper layers; physical land/hole geometry unchanged.'
    (dest/(name+'.kicad_mod')).write_text(dump(root)+'\n')
    for source,name in [
        ('Package_DFN_QFN.pretty/Texas_X2QFN-12_1.6x1.6mm_P0.4mm.kicad_mod','TI_RWB0012A'),
        ('Package_TO_SOT_SMD.pretty/SOT-553.kicad_mod','TI_DRL0005A'),
    ]:
        root=parse((stock/source).read_text());root[1]=name
        for prop in children(root,'property'):
            if prop[1]=='Value':prop[2]=name
        for pad in children(root,'pad'):
            at=child(pad,'at');size=child(pad,'size');x,y=map(float,at[1:3])
            if name=='TI_RWB0012A':
                if pad[1] in {'1','2','7','8'}:x=.65*(1 if x>0 else -1);sx,sy=.7,.2
                else:y=.75*(1 if y>0 else -1);sx,sy=.2,.5
                ratio=.25
            else:
                x=.74*(1 if x>0 else -1);sx,sy=.67,.3;ratio=1/6
            at[1:3]=[x,y];size[1:3]=[sx,sy]
            child(pad,'roundrect_rratio')[1]=ratio
        description=child(root,'descr')
        description[1]='TI manufacturer reference copper lands; retained source in references/shortlist. Body/graphics derived from KiCad 9.0.7.'
        (dest/(name+'.kicad_mod')).write_text(dump(root)+'\n')
    # TPS22950 YBH0006-C02, TI SLVSFJ2B pp.21-23. Component-side view.
    # Use the documented NSMD option: 0.2mm copper, 0.3mm mask opening.
    # Separate paste apertures preserve the 0.21mm / R0.05 stencil drawing.
    name='TI_YBH0006-C02_NSMD'
    root=f('footprint',name,f('version',20241229),f('generator',A('pcbnew')),f('layer','F.Cu'),
        f('descr','TPS22950YBHR only. TI YBH0006-C02: NSMD 0.2mm copper, 0.3mm mask, 0.21mm R0.05 paste. Manufacturer stencil reference is 0.075mm thick; factory process confirmation required.'),f('attr',A('smd')))
    for key,value,y in [('Reference','U?',-1.3),('Value','TPS22950YBHR',1.3)]:
        root.append(f('property',key,value,f('at',0,y),f('layer','F.Fab'),f('effects',f('font',f('size',.8,.8),f('thickness',.12)))))
    for row,y in [('A',-.4),('B',0),('C',.4)]:
        for col,x in [('1',-.2),('2',.2)]:
            root.append(f('pad',row+col,A('smd'),A('circle'),f('at',x,y),f('size',.2,.2),
                f('layers','F.Cu','F.Mask'),f('solder_mask_margin',.05)))
            root.append(f('pad','',A('smd'),A('roundrect'),f('at',x,y),f('size',.21,.21),
                f('layers','F.Paste'),f('roundrect_rratio',.05/.21)))
    for layer,x,y in [('F.Fab',.353,.553),('F.CrtYd',.613,.813)]:
        root.append(f('fp_rect',f('start',-x,-y),f('end',x,y),f('stroke',f('width',.1),f('type',A('solid'))),f('fill',A('none')),f('layer',layer)))
    root.append(f('fp_circle',f('center',-.67,-.62),f('end',-.62,-.62),f('stroke',f('width',.1),f('type',A('solid'))),f('fill',A('solid')),f('layer','F.SilkS')))
    (dest/(name+'.kicad_mod')).write_text(dump(root)+'\n')
    table=f('fp_lib_table',f('version',7),f('lib',f('name','Pager'),f('type','KiCad'),
        f('uri','${KIPRJMOD}/footprints/Pager.pretty'),f('options',''),f('descr','Pager manufacturer reference footprints')))
    (out/'fp-lib-table').write_text(dump(table)+'\n')
