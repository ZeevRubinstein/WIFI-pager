#!/usr/bin/env python3
"""Repair the single CC2 antipad intrusion in the otherwise connected first pass.

The broad keepout reroute is retained as pass2; it left four connector-region
opens. This edit preserves pass1 routing except one low-current CC2 via and
its attached endpoints. Native DRC/connectivity/reference checks must accept it.
"""
import hashlib,json,math,shutil
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'routing';EDA=HERE/'electronics'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def xy(v):return [pcb.ToMM(v.x),pcb.ToMM(v.y)]
def main():
    for vendor in ['jlc','pcbway']:
        source=WORK/'pass1'/('Pager-Compact-full-'+vendor+'.kicad_pcb');target=EDA/source.name
        board=pcb.LoadBoard(str(source));old=[11.9559,35.6959];new=[11.82,35.6959];nv=pcb.VECTOR2I(*(pcb.FromMM(x) for x in new))
        vias=[t for t in board.GetTracks() if t.Type()==pcb.PCB_VIA_T and t.GetNetname()=='USB_CC2' and math.dist(xy(t.GetPosition()),old)<.001]
        assert len(vias)==1;via=vias[0];via.SetPosition(nv);via.SetWidth(pcb.FromMM(.55));via.SetDrill(pcb.FromMM(.25))
        modified=[];removed=[]
        for t in list(board.GetTracks()):
            if t.Type()!=pcb.PCB_TRACE_T or t.GetNetname()!='USB_CC2':continue
            before=[xy(t.GetStart()),xy(t.GetEnd())]
            for getter,setter in [(t.GetStart,t.SetStart),(t.GetEnd,t.SetEnd)]:
                if math.dist(xy(getter()),old)<.001:setter(nv)
            after=[xy(t.GetStart()),xy(t.GetEnd())]
            if before!=after:modified.append({'layer':board.GetLayerName(t.GetLayer()),'before':before,'after':after})
            if before!=after and t.GetStart()==t.GetEnd():board.Remove(t);removed.append(t)
        assert len(modified)==3 and len(removed)==1,(len(modified),len(removed),modified)
        pcb.ZONE_FILLER(board).Fill(board.Zones());pcb.SaveBoard(str(target),board)
        for s in ['.kicad_pro','.kicad_dru']:shutil.copyfile(source.with_suffix(s),target.with_suffix(s))
        result={'status':'targeted_reference_repair_native_checks_pending','release_ready':False,'vendor':vendor,
            'moved_net':'USB_CC2','old_via_mm':old,'new_via_mm':new,'via_diameter_mm':.55,'via_drill_mm':.25,
            'modified_trace_endpoints':modified,'removed_zero_length_quantization_stub':1,
            'output_sha256':sha(target),'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,Path(__file__)]}}
        (WORK/(vendor+'-reference-repair.json')).write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps({'vendor':vendor,'changed_vias':1,'endpoint_updates':len(modified)},indent=2))
if __name__=='__main__':main()
