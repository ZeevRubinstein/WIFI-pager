#!/usr/bin/env python3
"""Bootstrap a complete, UNROUTED compact native PCB from the checked netlist.

Never carries old routing into a changed physical module or case. Placement
findings are reported separately and must be resolved before routing.
"""
import hashlib,json,sys,xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as pcb
from outline import outline,configuration
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];OUT=HERE/'electronics'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from place_pcb import field,v


def main():
    out=OUT/'Pager-Compact-placement.kicad_pcb'
    if out.exists():
        old=pcb.LoadBoard(str(out));assert not list(old.GetTracks()),'Refusing to overwrite routing'
    source=ROOT/'rev-f/electronics/Pager-F-supply-jlc-candidate.kicad_pcb'
    original=pcb.LoadBoard(str(source));board=pcb.BOARD();board.SetCopperLayerCount(4)
    board.GetDesignSettings().SetBoardThickness(pcb.FromMM(1.2))
    root=ET.parse(OUT/'integrated.net.xml').getroot();mapping={};nets={}
    for net in root.findall('./nets/net'):
        name=net.get('name');n=pcb.NETINFO_ITEM(board,name);board.Add(n);nets[name]=n
        for p in net.findall('node'):mapping[p.get('ref'),p.get('pin')]=name
    placement=json.loads((HERE/'placement.json').read_text())
    entries=[]
    for old in original.GetFootprints():
        ref=old.GetReference();assert ref in placement,('Missing component',ref)
        if ref=='U1':
            fp=pcb.FootprintLoad(str(OUT/'footprints/Compact.pretty'),'ESP32-S3-WROOM-1U_ManufacturerLand')
            fp.SetReference(ref);fp.SetValue('ESP32-S3-WROOM-1U-N8')
            fp.SetFPID(pcb.LIB_ID('Compact','ESP32-S3-WROOM-1U_ManufacturerLand'))
            field(fp,'MPN','ESP32-S3-WROOM-1U-N8');field(fp,'JLCPCB','C2980297')
        else:fp=old.Duplicate()
        board.Add(fp);x,y,angle=placement[ref];fp.SetOrientationDegrees(angle);fp.SetPosition(v(x,y))
        fp.SetLocked(False)
        for p in fp.Pads():
            p.SetLocked(False);key=(ref,p.GetNumber())
            if key in mapping:p.SetNet(nets[mapping[key]])
            else:
                assert (not p.GetNumber() and not p.IsOnCopperLayer()) or (ref.startswith('H') and p.GetAttribute()==pcb.PAD_ATTRIB_NPTH),('Unmodeled pad',key)
                p.SetNetCode(0)
        fp.Reference().SetLayer(pcb.F_Fab);fp.Reference().SetPosition(fp.GetPosition())
        fp.Reference().SetTextAngle(pcb.EDA_ANGLE(0,pcb.DEGREES_T));fp.Value().SetVisible(False)
        fp.BuildCourtyardCaches();cy=fp.GetCourtyard(pcb.F_CrtYd)
        if cy.OutlineCount():b=cy.BBox()
        else:b=fp.GetBoundingBox(False,False)
        entries.append({'ref':ref,'value':fp.GetValue(),'at':[x,y,angle],
            'courtyard_bbox':[pcb.ToMM(b.GetX()),pcb.ToMM(b.GetY()),pcb.ToMM(b.GetRight()),pcb.ToMM(b.GetBottom())],
            'pads':[{'number':p.GetNumber(),'net':p.GetNetname(),
                     'xy':[pcb.ToMM(p.GetPosition().x),pcb.ToMM(p.GetPosition().y)]}
                    for p in fp.Pads() if p.GetNumber()]})
    assert {e['ref'] for e in entries}==set(placement)
    profile=outline()
    for a,b in zip(profile,profile[1:]+profile[:1]):
        s=pcb.PCB_SHAPE();s.SetShape(pcb.SHAPE_T_SEGMENT);s.SetLayer(pcb.Edge_Cuts)
        s.SetStart(v(*a));s.SetEnd(v(*b));s.SetWidth(pcb.FromMM(.05));board.Add(s)
    text=pcb.PCB_TEXT(board);text.SetText('COMPACT PLACEMENT STUDY / UNROUTED / DO NOT FABRICATE')
    text.SetLayer(pcb.Dwgs_User);text.SetPosition(v(35,58));text.SetTextSize(v(1,1));board.Add(text)
    pcb.SaveBoard(str(out),board)
    base=ROOT/'rev-f/electronics/Pager-F-supply-jlc-candidate'
    for suffix in ['.kicad_pro','.kicad_dru']:
        target=out.with_suffix(suffix);target.write_bytes(Path(str(base)+suffix).read_bytes())
    report={'status':'complete_component_set_placed_unrouted','release_ready':False,'footprints':len(entries),
            'tracks':0,'entries':entries,'case_front_mm':[70.5,56.0],'PCB_extent_mm':[66.5,52.0],
            'PCB_front_z_mm':2.65+2*configuration()['flex_fold_radius_mm']+.7,
            'outline_mm':profile,'source_board_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
    (HERE/'placement-export.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='entries'}))

if __name__=='__main__':main()
