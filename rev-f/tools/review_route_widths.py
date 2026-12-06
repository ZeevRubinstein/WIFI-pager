#!/usr/bin/env python3
"""Inventory routed supply widths without claiming thermal or voltage-drop proof."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import pcbnew as pcb

ROOT=Path(__file__).resolve().parents[2]
EDA=ROOT/'rev-f/electronics'
BOARD=EDA/'Pager-F-route-candidate.kicad_pcb'
NETS={'+3V3','VSYS','VBUS','VBUS_RAW','VBAT','LCD_2V8','LCD_LEDA','MOTOR_N',
      'BL_C1P','BL_C1N','BL_C2P','BL_C2N'}

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    proof=json.loads((EDA/'route-candidate-check.json').read_text())
    assert proof['input_hashes'][str(BOARD.relative_to(ROOT))]==digest(BOARD)
    board=pcb.LoadBoard(str(BOARD));lengths=defaultdict(lambda:defaultdict(float));flagged=[]
    for t in board.GetTracks():
        if t.Type()!=pcb.PCB_TRACE_T or t.GetNetname() not in NETS:continue
        width=pcb.ToMM(t.GetWidth());length=pcb.ToMM(t.GetLength())
        lengths[t.GetNetname()][round(width,4)]+=length
        # A review trigger, not an electrical acceptance threshold. Segment
        # lengths are not complete branch paths; summed lengths include branches.
        if width<.30 and length>2:
            flagged.append({'net':t.GetNetname(),'layer':board.GetLayerName(t.GetLayer()),
                'width_mm':width,'segment_length_mm':length,
                'start_mm':[pcb.ToMM(t.GetStart().x),pcb.ToMM(t.GetStart().y)],
                'end_mm':[pcb.ToMM(t.GetEnd().x),pcb.ToMM(t.GetEnd().y)],
                'uuid':t.m_Uuid.AsString()})
    report={'status':'supply_route_review_required','release_ready':False,
        'method':__doc__,'net_width_lengths':{net:[{'width_mm':w,'summed_segment_length_mm':v}
            for w,v in sorted(widths.items())] for net,widths in sorted(lengths.items())},
        'review_trigger':'Supply/load segment narrower than 0.30 mm and longer than 2 mm; not a current rating',
        'flagged_segments':sorted(flagged,key=lambda x:-x['segment_length_mm']),
        'limitations':['No load assignment, branch-current solution, voltage drop, transient, thermal or EMI acceptance',
            'The router can use its 0.15 mm minimum width over long distances; net-class nominal width is not guaranteed',
            'Review main battery/USB/regulator paths, MCU bypass loops and charge-pump capacitor loops before release'],
        'input_hashes':{str(p.relative_to(ROOT)):digest(p) for p in [BOARD,Path(__file__),EDA/'route-candidate-check.json']}}
    (EDA/'route-width-review.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'nets':len(lengths),'flagged_segments':len(flagged)}))

if __name__=='__main__':main()
