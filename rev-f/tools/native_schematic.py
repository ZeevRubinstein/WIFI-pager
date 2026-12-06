"""Small native KiCad schematic builder. Geometry and exported nets stay editable."""
import copy
import json
from pathlib import Path
from uuid import uuid5,NAMESPACE_URL
from sexpr import Atom as A, parse,dump,child,children,form as f

def effect(size=1.27,left=False,hide=False):
    v=f('effects',f('font',f('size',size,size)))
    if left:v.append(f('justify',A('left')))
    if hide:v.append(f('hide',A('yes')))
    return v

class Schematic:
    def __init__(self,symbols,out,name,title,paper='A3'):
        self.symbols=Path(symbols);self.out=Path(out);self.name=name
        self.out.mkdir(parents=True,exist_ok=True)
        self.cache={};self.parts=[];self.libdefs={}
        selection_path=Path(__file__).resolve().parents[1]/'assembly/passive-selections.json'
        self.selected_passives={}
        for part in json.loads(selection_path.read_text())['parts']:
            for ref in part['designators']:
                assert ref not in self.selected_passives, ('duplicate passive selection',ref)
                self.selected_passives[ref]=part
        self.root=f('kicad_sch',f('version',20250114),f('generator',A('eeschema')),
            f('uuid',self.uid('root')),f('paper',paper),
            f('title_block',f('title',title),f('rev','F-draft'),f('comment',1,'DRAFT - NOT FOR FABRICATION')))
        self.embedded=f('lib_symbols');self.root.append(self.embedded)
    def uid(self,key):return str(uuid5(NAMESPACE_URL,'wifi-pager/rev-f/'+self.name+'/'+key))
    def prop(self,name,value,x,y,hide=False,left=True):
        return f('property',name,value,f('at',x,y,0),effect(left=left,hide=hide))
    def register(self,lib_id,definition):
        lib,name=lib_id.split(':');self.cache[lib_id]=definition
        self.libdefs.setdefault(lib,{})[name]=copy.deepcopy(definition)
        embedded=copy.deepcopy(definition);embedded[1]=lib_id;self.embedded.append(embedded)
        return definition
    def symbol(self,lib_id):
        if lib_id in self.cache:return self.cache[lib_id]
        lib,name=lib_id.split(':')
        root=parse((self.symbols/(lib+'.kicad_sym')).read_text())
        byname={s[1]:s for s in children(root,'symbol')}
        def flatten(name):
            original=copy.deepcopy(byname[name]);parent=child(original,'extends')
            if not parent:return original
            base=flatten(parent[1]);old=base[1];base[1]=name
            for sub in children(base,'symbol'):sub[1]=name+sub[1][len(old):]
            overrides={p[1]:p for p in children(original,'property')}
            base=[n for n in base if not (isinstance(n,list) and n and n[0]=='property' and n[1] in overrides)]
            base.extend(overrides.values())
            return base
        return self.register(lib_id,flatten(name))
    def block(self,lib_id,pins,footprint):
        """Pins: (number, name, electrical_type, side), ordered top to bottom."""
        name=lib_id.split(':')[1]
        left=[p for p in pins if p[3]=='left'];right=[p for p in pins if p[3]=='right']
        height=max(len(left),len(right))*2.54+2.54
        s=f('symbol',name,f('pin_names',f('offset',1.016)),f('in_bom',A('yes')),f('on_board',A('yes')),
            self.prop('Reference','U',0,height/2+2.54),self.prop('Value',name,0,height/2+5.08),
            self.prop('Footprint',footprint,0,0,True))
        g=f('symbol',name+'_0_1',f('rectangle',f('start',-12.7,height/2),f('end',12.7,-height/2),
            f('stroke',f('width',.254),f('type',A('default'))),f('fill',f('type',A('background')))))
        unit=f('symbol',name+'_1_1')
        for side,items in [('left',left),('right',right)]:
            for index,(number,label,kind,_) in enumerate(items):
                unit.append(f('pin',A(kind),A('line'),f('at',-17.78 if side=='left' else 17.78,height/2-2.54-index*2.54,0 if side=='left' else 180),
                    f('length',5.08),f('name',label,effect()),f('number',str(number),effect())))
        s.extend([g,unit]);self.register(lib_id,s)
    def add(self,ref,lib_id,value,xy,nets,mpn='',footprint=None,on_board=True,fields_at=None):
        lib=self.symbol(lib_id);x,y=[round(round(v/1.27)*1.27,4) for v in xy]
        fp=next((p[2] for p in children(lib,'property') if p[1]=='Footprint'),'') if footprint is None else footprint
        if ref in self.selected_passives:
            selection=self.selected_passives[ref]
            assert value==selection['value'] and fp==selection['footprint'], ('passive selection no longer matches circuit',ref)
            assert mpn.startswith('PENDING:') or mpn==selection['mpn'], ('conflicting exact MPN',ref)
            mpn=selection['mpn']
        pinrows=[p for sub in children(lib,'symbol') for p in children(sub,'pin')]
        assert all(sub[1].rsplit('_',2)[-2] in {'0','1'} for sub in children(lib,'symbol')), 'Multiple units need explicit placement'
        top=max(float(child(p,'at')[2]) for p in pinrows) if pinrows else 0
        tx=x+22.86 if ref.startswith('U') else x+3.81
        ty=y-top-7.62 if ref.startswith('U') else y-1.27
        if fields_at is not None:tx,ty=fields_at
        inst=f('symbol',f('lib_id',lib_id),f('at',x,y,0),f('unit',1),
            f('in_bom',A('yes' if on_board else 'no')),f('on_board',A('yes' if on_board else 'no')),f('dnp',A('no')),f('uuid',self.uid(ref)),
            self.prop('Reference',ref,tx,ty),self.prop('Value',value,tx,ty+2.54),
            self.prop('Footprint',fp,x,y,True),self.prop('MPN',mpn,x,y,True),
            f('instances',f('project',self.name,f('path','/'+self.uid('root'),f('reference',ref),f('unit',1)))))
        self.root.append(inst);seen=set();drawn={}
        for p in pinrows:
            number=child(p,'number')[1]
            if number in seen:continue
            seen.add(number);net=nets[number]
            px,py,angle=map(float,child(p,'at')[1:4]);px=round(x+px,5);py=round(y-py,5)
            inst.append(f('pin',number,f('uuid',self.uid(ref+'-'+number))))
            if (px,py) in drawn:
                assert drawn[px,py]==net;continue
            drawn[px,py]=net
            if net is None:
                self.root.append(f('no_connect',f('at',px,py),f('uuid',self.uid(ref+'-nc-'+number))));continue
            dx,dy={0:(-12.7,0),180:(12.7,0),90:(0,7.62),270:(0,-7.62)}[int(angle)]
            ex,ey=round(px+dx,5),round(py+dy,5)
            self.root.append(f('wire',f('pts',f('xy',px,py),f('xy',ex,ey)),f('stroke',f('width',0),f('type',A('default'))),f('uuid',self.uid(ref+'-wire-'+number))))
            ef=effect(1);ef.append(f('justify',A('right' if dx>0 else 'left'),A('bottom')))
            self.root.append(f('label',net,f('at',ex,ey,90 if dy>0 and ref.startswith('U') else 0),ef,f('uuid',self.uid(ref+'-label-'+number))))
        assert seen==set(nets),(ref,seen,set(nets))
        self.parts.append({'ref':ref,'value':value,'lib_id':lib_id,'mpn':mpn,'footprint':fp,'nets':nets,'on_board':on_board})
    def note(self,text,x,y):
        self.root.append(f('text',text,f('at',x,y,0),effect(1.27,left=True),f('uuid',self.uid('note-'+text))))
    def write(self,manifest):
        self.root.append(f('embedded_fonts',A('no')))
        (self.out/(self.name+'.kicad_sch')).write_text(dump(self.root)+'\n')
        (self.out/manifest).write_text(json.dumps(self.parts,indent=2)+'\n')
        symbols=self.out/'symbols';symbols.mkdir(exist_ok=True)
        for lib,defs in self.libdefs.items():
            target=symbols/(lib+'.kicad_sym')
            existing={s[1]:s for s in children(parse(target.read_text()),'symbol')} if target.exists() else {}
            existing.update(defs)
            target.write_text(dump(f('kicad_symbol_lib',f('version',20241209),f('generator',A('kicad_symbol_editor')),*existing.values()))+'\n')
        table=f('sym_lib_table',f('version',7))
        for path in sorted(symbols.glob('*.kicad_sym')):
            table.append(f('lib',f('name',path.stem),f('type','KiCad'),f('uri','${KIPRJMOD}/symbols/'+path.name),f('options',''),f('descr','Pager project symbols; attribution in symbols/ATTRIBUTION.txt')))
        (self.out/'sym-lib-table').write_text(dump(table)+'\n')
        project=self.out/(self.name+'.kicad_pro')
        if not project.exists():project.write_text(json.dumps({'meta':{'filename':project.name,'version':1}},indent=2)+'\n')
