#!/usr/bin/env python3
"""Accept width-only changes only after native and complete-copper preservation checks."""
import argparse,hashlib,json,sys
from collections import Counter
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';OUT=HERE/'supply'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import pad_snapshot
from check_route_candidate import protected_copper
from check_current_supplies import unchanged_tracks
from check_power_routes import width_inventory
from check_routing import check
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fill_signature(board):
    zone=next(z for z in board.Zones() if not z.GetIsRuleArea());p=zone.GetFilledPolysList(pcb.In1_Cu)
    def line(l):return [(l.CPoint(i).x,l.CPoint(i).y) for i in range(l.PointCount())]
    return [(line(p.Outline(i)),[line(p.Hole(i,j)) for j in range(p.HoleCount(i))]) for i in range(p.OutlineCount())]
def main(vendor):
    source=EDA/('Pager-Compact-full-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-supply-'+vendor+'.kicad_pcb')
    buildpath=OUT/vendor/'build.json';build=json.loads(buildpath.read_text());assert sha(target)==build['output_sha256']
    for p,h in build['input_hashes'].items():assert sha(ROOT/p)==h,('Stale width input',p)
    check(vendor,'supply')
    reportpath=HERE/'routing'/(vendor+'-supply-check.json');d=json.loads(reportpath.read_text());assert not d['open_nets'] and d['unconnected_items']==0
    before=pcb.LoadBoard(str(source));board=pcb.LoadBoard(str(target));assert pad_snapshot(before)==pad_snapshot(board)
    assert unchanged_tracks(before)==unchanged_tracks(board),'Signal/locked copper changed'
    # Native SES retained zero-length quantization stubs. Verify these exactly,
    # then exclude them from the line-coverage helper's direction division.
    def zero_signature(b):
        return Counter((t.GetNetname(),t.GetLayer(),t.GetStart().x,t.GetStart().y,t.GetWidth()) for t in b.GetTracks()
                       if t.Type()==pcb.PCB_TRACE_T and t.GetStart()==t.GetEnd())
    zero=zero_signature(before);assert zero==zero_signature(board),'Zero-length copper items changed'
    removed=[]
    for t in list(before.GetTracks()):
        if t.Type()==pcb.PCB_TRACE_T and t.GetStart()==t.GetEnd():before.Remove(t);removed.append(t)
    preserved=protected_copper(before,board);preserved['zero_length_items_preserved_exactly']=sum(zero.values())
    assert fill_signature(before)==fill_signature(board),'Ground plane geometry changed'
    widths,flagged=width_inventory(board)
    files=[source,target,buildpath,reportpath,Path(__file__),ROOT/'rev-f/tools/check_current_supplies.py',ROOT/'rev-f/tools/check_power_routes.py']
    result={'status':'compact_supply_widths_native_pass','release_ready':False,'vendor':vendor,
            'connected_nets':len(d['nets']),'DRC_violations':0,'open_connections':0,'all_source_copper_preserved':preserved,
            'signal_and_locked_tracks_unchanged':True,'all_pad_positions_unchanged':True,'ground_plane_filled_geometry_unchanged':True,
            'USB_reference_transfer':'USB copper and exact filled reference-plane geometry are unchanged from the continuous-area audit of the full candidate',
            'trace_segments':sum(d['trace_segments_by_layer'].values()),'vias':d['vias'],'widths':widths,'remaining_long_narrow_segments':flagged,
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files},
            'limits':['Width-only geometry change; no current/thermal qualification','Actual shared branch load and return-path drops still need evaluation']}
    (OUT/vendor/'check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ['widths','remaining_long_narrow_segments','input_hashes']},indent=2),flush=True)
    print('Remaining long narrow segments: '+str(len(flagged)),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--vendor',choices=['jlc','pcbway'],required=True);main(p.parse_args().vendor)
