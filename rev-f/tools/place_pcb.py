#!/usr/bin/env python3
"""Create an UNROUTED board with shared mechanical anchors and functional placement.

Run with KiCad's Python/pcbnew, after a fresh integrated netlist export. Never
use this regenerating placement bootstrap over a manually routed board.
"""
import argparse,hashlib,json,sys,xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as pcb
from sexpr import parse,child
from board_rules import write_rules
ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
sys.path.insert(0,str(ROOT/'rev-f/mechanical'))
from layout import derive

def v(x,y):return pcb.VECTOR2I(pcb.FromMM(x),pcb.FromMM(y))
def field(fp,name,value):
    item=fp.GetFieldByName(name)
    if item is None:
        item=pcb.PCB_FIELD(fp,fp.GetNextFieldId(),name);item=fp.AddField(item)
    item.SetText(value);item.SetVisible(False)

def place_references(board):
    """Keep all references on the assembly layer, printing larger parts where room permits.

    A missing silk label is reported, not waived. Footprint graphics remain intact.
    This is a draft label layout; full KiCad silk DRC still runs independently.
    """
    def box(item,margin=0):
        b=item.GetBoundingBox()
        return [pcb.ToMM(b.GetX())-margin,pcb.ToMM(b.GetY())-margin,
                pcb.ToMM(b.GetRight())+margin,pcb.ToMM(b.GetBottom())+margin]
    def intersects(a,b):return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    keep=[]; bodies={}; placed=[]; assembly_only=[]
    for fp in board.GetFootprints():
        fp.BuildCourtyardCaches(); c=fp.GetCourtyard(pcb.F_CrtYd)
        if c.OutlineCount():
            b=c.BBox();bodies[fp.GetReference()]=[pcb.ToMM(b.GetX()),pcb.ToMM(b.GetY()),pcb.ToMM(b.GetRight()),pcb.ToMM(b.GetBottom())]
            keep.append(bodies[fp.GetReference()])
        keep.extend(box(p,.20) for p in fp.Pads())
        for graphic in fp.GraphicalItems():
            if graphic.GetLayer()==pcb.F_SilkS:keep.append(box(graphic,.15))
        ref=fp.Reference();ref.SetLayer(pcb.F_Fab);ref.SetPosition(fp.GetPosition());ref.SetTextAngle(pcb.EDA_ANGLE(0,pcb.DEGREES_T))
    for fp in sorted(board.GetFootprints(),key=lambda x:x.GetReference()):
        name=fp.GetReference();label=fp.Reference()
        if name.startswith(('R','C','TP','H')) or name not in bodies:
            assembly_only.append(name);continue
        b=bodies[name];cx=(b[0]+b[2])/2;cy=(b[1]+b[3])/2
        candidates=[]
        for gap in [.8,1.5,2.2,3.0]:
            for slide in [0,1.5,-1.5,3,-3]:
                candidates.extend([(cx+slide,b[1]-gap),(cx+slide,b[3]+gap),
                                   (b[0]-gap-1.3,cy+slide),(b[2]+gap+1.3,cy+slide)])
        for x,y in candidates:
            label.SetPosition(v(x,y));q=box(label,.15)
            # Conservative rectangular on-board area; the antenna notch is excluded.
            xmin=7.6 if q[1]<35 else 2.6
            if q[0]<xmin or q[2]>88.4 or q[1]<2.6 or q[3]>51.4:continue
            if any(intersects(q,k) for k in keep):continue
            label.SetLayer(pcb.F_SilkS);keep.append(q);placed.append(name);break
        else:
            label.SetPosition(fp.GetPosition());assembly_only.append(name)
    return {'silkscreen_references':placed,'assembly_layer_only_references':assembly_only,
            'scope':'Reference placement only; final assembly legend and independent silk DRC remain required'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--footprints',required=True,type=Path);a=p.parse_args()
    out=EDA/'Pager-F-placement.kicad_pcb'
    if out.exists():
        old=pcb.LoadBoard(str(out))
        assert len(list(old.GetTracks()))==0,'Refusing to overwrite routing with a placement bootstrap'
    process=write_rules(EDA)
    c=json.loads((ROOT/'rev-f/mechanical/layout.json').read_text());g=derive(c)
    assert process['layers']==4 and process['board_thickness_mm']==c['pcb']['thickness']
    anchors=dict(c['anchors']);anchors['J4']={'xy':g['j4_origin'][:2],'rotation':90}
    placement_file=EDA/'component-placement.json'
    placement=json.loads(placement_file.read_text())
    selected={}
    for group,parts in placement['groups'].items():
        for ref,xyz in parts.items():
            assert ref not in selected and ref not in anchors,('Repeated placement',ref)
            selected[ref]={'xy':xyz[:2],'rotation':xyz[2],'group':group}
    root=ET.parse(EDA/'display-integrated.net.xml').getroot()
    board=pcb.BOARD();board.SetCopperLayerCount(4)
    board.GetDesignSettings().SetBoardThickness(pcb.FromMM(c['pcb']['thickness']))
    nets={};mapping={}
    for net in root.findall('./nets/net'):
        name=net.get('name');item=pcb.NETINFO_ITEM(board,name);board.Add(item);nets[name]=item
        for n in net.findall('node'):mapping[n.get('ref'),n.get('pin')]=name
    entries=[];staging=0;omitted=[];unmodeled_pads=[]
    root_id=child(parse((EDA/'Pager-F.kicad_sch').read_text()),'uuid')[1]
    for comp in root.findall('./components/comp'):
        ref=comp.get('ref');ident=comp.findtext('footprint')
        if comp.find('./property[@name="exclude_from_board"]') is not None:
            omitted.append({'ref':ref,'reason':'schematic interface, deliberately excluded from PCB'});continue
        if not ident:
            omitted.append({'ref':ref,'reason':'RELEASE BLOCKER: footprint/MPN not selected'});continue
        lib,name=ident.split(':')
        library=(EDA/'footprints' if lib=='Pager' else a.footprints)/(lib+'.pretty')
        fp=pcb.FootprintLoad(str(library),name)
        assert fp is not None,('Missing footprint',ident)
        fp.SetReference(ref);fp.SetValue(comp.findtext('value'))
        fp.SetFPID(pcb.LIB_ID(lib,name))
        path='/'+root_id+comp.find('sheetpath').get('tstamps')+comp.findtext('tstamps')
        fp.SetPath(pcb.KIID_PATH(path))
        fields={x.get('name'):x.text or '' for x in comp.findall('./fields/field')}
        for k,value in fields.items():field(fp,k,value)
        field(fp,'Placement status','Mechanical anchor, qualification pending' if ref in anchors else 'Functional placement draft: '+selected[ref]['group'] if ref in selected else 'UNPLACED: staging area outside board')
        if comp.find('./property[@name="dnp"]') is not None:fp.SetAttributes(fp.GetAttributes()|pcb.FP_DNP)
        if ref in anchors:xy=anchors[ref]['xy'];angle=anchors[ref]['rotation']
        elif ref in selected:xy=selected[ref]['xy'];angle=selected[ref]['rotation']
        else:
            xy=[108+(staging%8)*12,8+(staging//8)*14];angle=0;staging+=1
        fp.SetPosition(v(*xy));fp.SetOrientationDegrees(angle)
        fp.Reference().SetTextSize(v(1,1));fp.Reference().SetTextThickness(pcb.FromMM(.15))
        fp.Value().SetVisible(False)
        for pad in fp.Pads():
            n=pad.GetNumber()
            if n and (ref,n) in mapping:pad.SetNet(nets[mapping[ref,n]])
            elif n:unmodeled_pads.append({'ref':ref,'pad':n,'reason':'RELEASE BLOCKER: no physical symbol pin; pad left without a net'})
        board.Add(fp)
        entries.append({'ref':ref,'footprint':ident,'xy':xy,'angle':angle,'anchored':ref in anchors,'placement_group':selected.get(ref,{}).get('group','mechanical_anchor' if ref in anchors else 'unplaced'),
            'pad_count':len(list(fp.Pads())),'footprint_sha256':hashlib.sha256((library/(name+'.kicad_mod')).read_bytes()).hexdigest()})
    outline=c['pcb']['outline']
    for start,end in zip(outline,outline[1:]+outline[:1]):
        shape=pcb.PCB_SHAPE();shape.SetShape(pcb.SHAPE_T_SEGMENT);shape.SetLayer(pcb.Edge_Cuts)
        shape.SetStart(v(*start));shape.SetEnd(v(*end));shape.SetWidth(pcb.FromMM(.05));board.Add(shape)
    for i,(x,y) in enumerate(c['pcb']['mounts'],1):
        fp=pcb.FOOTPRINT(board);fp.SetReference('H'+str(i));fp.SetValue('M2 clearance - draft')
        fp.SetAttributes(pcb.FP_EXCLUDE_FROM_BOM|pcb.FP_EXCLUDE_FROM_POS_FILES)
        pad=pcb.PAD(fp);pad.SetAttribute(pcb.PAD_ATTRIB_NPTH);pad.SetShape(pcb.PAD_SHAPE_CIRCLE)
        pad.SetSize(v(2.4,2.4));pad.SetDrillSize(v(2.4,2.4));pad.SetLayerSet(pcb.LSET.AllCuMask());fp.Add(pad)
        fp.SetPosition(v(x,y));board.Add(fp)
    assert set(selected)<={e['ref'] for e in entries},'Placement contains unknown component references'
    for text,x,y in [('REV F - PLACEMENT DRAFT / UNROUTED',2,59)]:
        item=pcb.PCB_TEXT(board);item.SetText(text);item.SetPosition(v(x,y));item.SetTextSize(v(1.2,1.2));item.SetLayer(pcb.Dwgs_User);board.Add(item)
    reference_layout=place_references(board)
    pcb.SaveBoard(str(out),board)
    # SaveBoard serializes the new BOARD's default project settings. Apply our
    # explicit process profile after that write so it cannot revert to defaults.
    write_rules(EDA)
    # Verify serialization, not only in-memory assignments.
    reread=pcb.LoadBoard(str(out));actual={fp.GetReference():fp for fp in reread.GetFootprints()}
    assignments=0
    for (ref,n),net in mapping.items():
        if ref not in actual:continue
        pads=[p for p in actual[ref].Pads() if p.GetNumber()==n]
        assert pads and all(p.GetNetname()==net for p in pads),(ref,n,'net lost on save')
        assignments+=1
    for pair in g['pin_pairs']:
        pad=next(p for p in actual['J4'].Pads() if p.GetNumber()==str(pair['connector_pad']))
        assert abs(pcb.ToMM(pad.GetPosition().y)-pair['y_mm'])<1e-5,'Physical J4 orientation reversed'
        assert abs(pcb.ToMM(pad.GetPosition().x)-(g['tip_x']-1.85))<1e-5,'J4 insertion direction wrong'
    inputs=[Path(__file__),placement_file,ROOT/'rev-f/mechanical/layout.py',ROOT/'rev-f/mechanical/layout.json',EDA/'display-integrated.net.xml',ROOT/'rev-f/tools/board_rules.py',EDA/'fabrication.json',EDA/'Pager-F-placement.kicad_pro',EDA/'Pager-F-placement.kicad_dru']
    report={'status':'unrouted_component_placement_saved','release_ready':False,'board':out.name,
        'components':len(entries),'anchored_components':len(anchors),'functionally_placed_components':len(selected),'staged_components':staging,'physical_net_assignments_checked':assignments,
        'omitted_components':omitted,'unmodeled_footprint_pads':unmodeled_pads,
        'connector_positions_checked':50,'copper_layers':4,'board_thickness_mm':c['pcb']['thickness'],
        'reference_layout':reference_layout,
        'remaining':['Refine placement after courtyard/decoupling/access review, then route','Qualify MCU RF clearance and solder process','Complete component sourcing/remaining footprint audits and power/USB review','Full DRC, schematic parity and CAM checks','Populated-board/enclosure integration and physical sample validation'],
        'placements':entries,'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        'board_sha256':hashlib.sha256(out.read_bytes()).hexdigest()}
    (EDA/'placement-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','components','anchored_components','staged_components','physical_net_assignments_checked','connector_positions_checked']},indent=2))

if __name__=='__main__':main()
