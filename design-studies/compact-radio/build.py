#!/usr/bin/env python3
"""Create the compact-radio schematic branch; never overwrite the quoted Rev F.

The footprint uses the dimensioned Espressif v1.8 land pattern. Its thermal
holes use the manufacturer's DXF diameter, with a 0.15 mm annular ring added.
Solder-mask/paste/thermal process acceptance remains a factory review item.
"""
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EDA = ROOT/'rev-f/electronics'
STOCK = ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport'
OUT = HERE/'electronics'
sys.path.insert(0, str(ROOT/'rev-f/tools'))
from native_schematic import Schematic
from sexpr import Atom as A, parse, dump, child, children, form as f


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(obj)+'\n')


def walk(node):
    if isinstance(node, list):
        yield node
        for n in node:
            yield from walk(n)


def footprint():
    source = STOCK/'footprints/RF_Module.pretty/ESP32-S3-WROOM-1U.kicad_mod'
    r = parse(source.read_text())
    r[1] = 'ESP32-S3-WROOM-1U_ManufacturerLand'
    child(r, 'descr')[1] = ('Espressif WROOM-1U v1.8 p46: 40 perimeter lands + nine 0.9 mm EP lands. '
                           '12 x 0.25 mm thermal holes / 0.55 mm annuli; process review pending.')
    r[:] = [n for n in r if not (isinstance(n,list) and n and
             (n[0]=='model' or (n[0]=='pad' and n[1] in {'','41'})))]
    for x in [-2.9,-1.5,-.1]:
        for y in [-2.09,-.69,.71]:
            r.append(f('pad','41',A('smd'),A('rect'),f('at',x,y),f('size',.9,.9),
                       f('layers','F.Cu','F.Mask','F.Paste')))
    centers = [(x,y) for x in [-2.9,-1.5,-.1] for y in [-1.39,.01]]
    centers += [(x,y) for x in [-2.2,-.8] for y in [-2.09,-.69,.71]]
    for x,y in centers:
        r.append(f('pad','41',A('thru_hole'),A('circle'),f('at',x,y),f('size',.55,.55),
                   f('drill',.25),f('layers','*.Cu')))
    # The official STEP uses its own datum: retain separately until that datum
    # has been measured. Do not attach an unverified transform to the footprint.
    target = OUT/'footprints/Compact.pretty'/f'{r[1]}.kicad_mod'
    write(target,r)
    write(OUT/'fp-lib-table',f('fp_lib_table',f('version',7),
          f('lib',f('name','Compact'),f('type','KiCad'),
            f('uri','${KIPRJMOD}/footprints/Compact.pretty'),f('options',''),f('descr','Compact candidate')),
          f('lib',f('name','Pager'),f('type','KiCad'),
            f('uri','${KIPRJMOD}/../../../rev-f/electronics/footprints/Pager.pretty'),
            f('options',''),f('descr','Existing audited pager footprints'))))
    return target


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    shutil.copytree(EDA/'symbols',OUT/'symbols',dirs_exist_ok=True)
    fp = footprint()
    old = parse((EDA/'Pager-F-control.kicad_sch').read_text())
    embedded = {n[1]:n for n in children(child(old,'lib_symbols'),'symbol')}
    positions = {}
    for n in children(old,'symbol'):
        ref = next(p[2] for p in children(n,'property') if p[1]=='Reference')
        positions[ref] = list(map(float,child(n,'at')[1:3]))
    intents = json.loads((EDA/'control-intent.json').read_text())
    mcu = next(p for p in intents if p['ref']=='U1')
    old_symbol = embedded[mcu['lib_id']]
    names = {child(p,'number')[1]:child(p,'name')[1]
             for s in children(old_symbol,'symbol') for p in children(s,'pin')}
    by_function = {}
    for pin,net in mcu['nets'].items():
        function=names[pin]
        assert function not in by_function or by_function[function]==net
        by_function[function]=net
    doc = Schematic(STOCK/'symbols',OUT,'Pager-Compact-control','Compact pager - external-antenna ESP32')
    module = copy.deepcopy(doc.symbol('RF_Module:ESP32-S3-WROOM-1'))
    previous=module[1];module[1]='ESP32-S3-WROOM-1U-N8'
    for s in children(module,'symbol'):s[1]=module[1]+s[1][len(previous):]
    doc.register('Pager:ESP32-S3-WROOM-1U-N8',module)
    new_names = {child(p,'number')[1]:child(p,'name')[1]
                 for s in children(module,'symbol') for p in children(s,'pin')}
    nets = {pin:by_function[name] for pin,name in new_names.items()}
    assert all(net is None for name,net in by_function.items() if name not in set(new_names.values()))
    for lib_id,definition in embedded.items():
        if lib_id==mcu['lib_id']:continue
        d=copy.deepcopy(definition);d[1]=lib_id.split(':')[1];doc.register(lib_id,d)
    for p in intents:
        if p['ref']=='U1':
            doc.add('U1','Pager:ESP32-S3-WROOM-1U-N8','ESP32-S3-WROOM-1U-N8',positions['U1'],nets,
                    'ESP32-S3-WROOM-1U-N8','Compact:ESP32-S3-WROOM-1U_ManufacturerLand')
        else:
            doc.add(p['ref'],p['lib_id'],p['value'],positions[p['ref']],p['nets'],p['mpn'],p['footprint'],p['on_board'])
    doc.note('External-antenna N8 only: 8 MB quad flash, no PSRAM. All used GPIO assignments preserved.',20,17)
    doc.note('Physical module pads differ from MINI. USB D-/D+ = pads 13/14; power = 2; EN = 3.',20,265)
    doc.note('Separate U.FL antenna and coax require enclosed RF/fit validation. This is not a manufacture release.',20,272)
    doc.write('control-intent.json')
    control=parse((OUT/'Pager-Compact-control.kicad_sch').read_text())
    root=parse((EDA/'Pager-F.kicad_sch').read_text())
    root_id=child(root,'uuid')[1]
    title=child(root,'title_block');child(title,'title')[1]='Compact pager - radio migration candidate'
    child(title,'comment')[2]='UNROUTED ENGINEERING STUDY - NOT FOR FABRICATION'
    for sheet in children(root,'sheet'):
        rel=next(p[2] for p in children(sheet,'property') if p[1]=='Sheetfile')
        if rel=='sheets/control.kicad_sch':
            sub=control
            for n in children(sub,'label'):
                n[0]=A('global_label');n.insert(2,f('shape',A('bidirectional')))
            for n in children(sub,'symbol'):
                ref=next(p[2] for p in children(n,'property') if p[1]=='Reference')
                child(n,'instances')[:]=f('instances',f('project','Pager-Compact',
                    f('path','/'+root_id+'/'+child(sheet,'uuid')[1],f('reference',ref),f('unit',1))))
        else:sub=parse((EDA/rel).read_text())
        for n in walk(sub):
            if n and n[0]=='project':n[1]='Pager-Compact'
        write(OUT/rel,sub)
    for n in walk(root):
        if n and n[0]=='project':n[1]='Pager-Compact'
    write(OUT/'Pager-Compact.kicad_sch',root)
    shutil.copy2(EDA/'Pager-F.kicad_pro',OUT/'Pager-Compact.kicad_pro')
    result={'status':'native_schematic_and_footprint_generated_checks_pending','release_ready':False,
            'module':'ESP32-S3-WROOM-1U-N8','pins':nets,'pin_functions':new_names,
            'footprint':str(fp.relative_to(ROOT)),
            'dropped_MINI_functions_all_NC':sorted(set(by_function)-set(new_names.values())),
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in
                      [Path(__file__),EDA/'control-intent.json',EDA/'Pager-F-control.kicad_sch',
                       ROOT/'references/shortlist/ESP32-S3-WROOM.pdf',ROOT/'references/shortlist/ESP32-S3-WROOM-1U-footprint.dxf']}}
    (HERE/'build.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'generated':str(OUT),'module_pins':len(nets),'omitted_unused_functions':result['dropped_MINI_functions_all_NC']}))

if __name__=='__main__':main()
