#!/usr/bin/env python3
"""Inspect the imported PCB using native DRC and every net's copper graph.

This reports remaining work instead of accepting an autorouter success message.
It independently checks component/pad parity, protected regulator copper and BOM
scope. No signal-integrity, current/thermal or physical acceptance is implied.
"""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import pcbnew as pcb
from check_routes import physical_graph,reachable,uid,pad_snapshot,check_groups,pads
from check_bom import validate as validate_bom

ROOT=Path(__file__).resolve().parents[2]
EDA=ROOT/'rev-f/electronics'
BOARD=EDA/'Pager-F-route-candidate.kicad_pcb'
SOURCE=EDA/'Pager-F-routed.kicad_pcb'
USB={'USB_DP','USB_DM','USB_DP_MCU','USB_DM_MCU'}


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def xy(p): return (pcb.ToMM(p.x),pcb.ToMM(p.y))


def protected_copper(source,board):
    traces=[t for t in board.GetTracks() if t.Type()==pcb.PCB_TRACE_T]
    vias=[t for t in board.GetTracks() if t.Type()==pcb.PCB_VIA_T]
    tolerance=.001  # 1 um allowance for Specctra coordinate quantization.
    checked=0
    for old in source.GetTracks():
        if old.Type()==pcb.PCB_VIA_T:
            match=[t for t in vias if t.GetNetname()==old.GetNetname()
                   and math.dist(xy(t.GetPosition()),xy(old.GetPosition()))<=tolerance
                   and all(abs(t.GetWidth(layer)-old.GetWidth(layer))<=pcb.FromMM(tolerance)
                           for layer in [pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu])
                   and (t.TopLayer(),t.BottomLayer(),t.GetViaType())==(old.TopLayer(),old.BottomLayer(),old.GetViaType())
                   and t.GetDrillValue()==old.GetDrillValue()]
            assert len(match)==1,('Protected via missing/changed',xy(old.GetPosition()))
        else:
            assert old.Type()==pcb.PCB_TRACE_T
            start,end=xy(old.GetStart()),xy(old.GetEnd()); length=math.dist(start,end)
            axis=((end[0]-start[0])/length,(end[1]-start[1])/length)
            intervals=[]
            for t in traces:
                if t.GetNetname()!=old.GetNetname() or t.GetLayer()!=old.GetLayer() or t.GetWidth()+pcb.FromMM(tolerance)<old.GetWidth():continue
                positions=[xy(t.GetStart()),xy(t.GetEnd())]
                if any(abs((p[0]-start[0])*axis[1]-(p[1]-start[1])*axis[0])>tolerance for p in positions):continue
                lo,hi=sorted((p[0]-start[0])*axis[0]+(p[1]-start[1])*axis[1] for p in positions)
                intervals.append((lo,hi))
            covered=0.0
            for lo,hi in sorted(intervals):
                if hi<0:continue
                if lo>covered+tolerance:break
                covered=max(covered,hi)
            assert covered>=length-tolerance,('Protected trace missing/narrowed',old.GetNetname(),start,end)
        checked+=1
    return {'source_track_items':checked,'position_tolerance_um':1000*tolerance,'preserved':True}


def connectivity(board):
    _,graph,planes=physical_graph(board)
    bynet=defaultdict(list)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode()>0:
                bynet[pad.GetNetname()].append((fp.GetReference()+'.'+pad.GetNumber(),pad))
    reports=[]
    for net,entries in sorted(bynet.items()):
        todo={uid(p):(label,p) for label,p in entries}; partitions=[]
        while todo:
            reached=reachable(graph,next(iter(todo)))
            selected=set(todo)&reached
            assert selected
            partitions.append(sorted(todo[k][0] for k in selected))
            for key in selected: del todo[key]
        reports.append({'net':net,'physical_pads':len(entries),'connected':len(partitions)==1,
                        'partitions':partitions,'reserved_manual_usb':net in USB})
    return reports,planes


def fault(case='switch'):
    board=pcb.LoadBoard(str(BOARD));source=pcb.LoadBoard(str(SOURCE))
    if case=='via_width':
        old=next(t for t in source.GetTracks() if t.Type()==pcb.PCB_VIA_T)
        target=next(t for t in board.GetTracks() if t.Type()==pcb.PCB_VIA_T
                    and math.dist(xy(t.GetPosition()),xy(old.GetPosition()))<.001)
        target.SetFrontWidth(old.GetWidth(pcb.F_Cu)-pcb.FromMM(.1))
        assert target.GetWidth(pcb.F_Cu)<old.GetWidth(pcb.F_Cu)
        try:protected_copper(source,board)
        except AssertionError as e:
            assert 'Protected via missing/changed' in str(e)
            print('FAULT_RESULT='+json.dumps({'fault':'Reduced protected via front copper diameter by 0.1 mm',
                  'copper_preservation_rejected':True}))
            return
        raise AssertionError('Narrowed protected via escaped detection')
    board.BuildConnectivity()
    candidates=list(board.GetConnectivity().GetConnectedTracks(pads(board,'U3.4')[0]))
    assert len(candidates)==1 and candidates[0].GetNetname()=='SW1', 'Identify the switch pin neck independently'
    target=next(t for t in board.GetTracks() if uid(t)==uid(candidates[0]))
    board.Remove(target)  # Keep this SWIG object alive until the process exits.
    try: protected_copper(source,board)
    except AssertionError as e:
        assert 'Protected trace missing/narrowed' in str(e)
        nets,_=connectivity(board)
        assert not next(n for n in nets if n['net']=='SW1')['connected']
        print('FAULT_RESULT='+json.dumps({'fault':'Removed regulator switch-pin connection',
              'copper_preservation_rejected':True,'all_net_graph_rejected':True}))
        return
    raise AssertionError('Removed switch trace escaped detection')


def main():
    imported=json.loads((EDA/'routing-work/import-check.json').read_text())
    assert digest(BOARD)==imported['output_sha256']
    assert digest(SOURCE)==imported['source_sha256']
    session=ROOT/imported['session']
    assert digest(session)==imported['session_sha256'], 'Router session changed after import'
    run_path=session.with_name(session.stem+'-run.json')
    run=json.loads(run_path.read_text())
    assert run['status']=='completed' and run['exit_code']==0 and run['session_written']
    preparation=EDA/'routing-work/input-check.json'
    prepared=json.loads(preparation.read_text())
    assert run['input_proof']['dsn_sha256']==prepared['dsn_sha256'], 'Session used a different routing input'
    for name,h in prepared['input_hashes'].items():assert digest(ROOT/name)==h,('Stale routing preparation',name)
    cli=ROOT/'.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'
    drc_path=EDA/'routing-work/candidate-drc.json'
    cmd=[str(cli),'pcb','drc','--format','json','-o',str(drc_path),str(BOARD)]
    subprocess.run(cmd,capture_output=True,text=True,check=True)
    drc=json.loads(drc_path.read_text())
    board=pcb.LoadBoard(str(BOARD));source=pcb.LoadBoard(str(SOURCE))
    assert pad_snapshot(board)==pad_snapshot(source),'Routing moved or reassigned a placed pad'
    preserved=protected_copper(source,board)
    local,_=check_groups(board)
    nets,planes=connectivity(board)
    bom_path=ROOT/'rev-f/assembly/bom-draft.json';bom=json.loads(bom_path.read_text())
    for name,h in bom['input_hashes'].items():assert digest(ROOT/name)==h,('Stale BOM',name)
    bom_result=validate_bom(bom,board)
    open_nets=[n for n in nets if not n['connected']]
    faults=[]
    for flag in ['--fault','--fault-via-width']:
        fault_run=subprocess.run([sys.executable,str(Path(__file__)),flag],capture_output=True,text=True)
        assert fault_run.returncode==0,(fault_run.stdout,fault_run.stderr)
        faults += [json.loads(s.removeprefix('FAULT_RESULT=')) for s in fault_run.stdout.splitlines() if s.startswith('FAULT_RESULT=')]
    assert len(faults)==2
    tracks=list(board.GetTracks())
    counts=Counter(board.GetLayerName(t.GetLayer()) for t in tracks if t.Type()==pcb.PCB_TRACE_T)
    assert 'In1.Cu' not in counts, 'Signal routing cut the reserved ground plane'
    status='candidate_requires_DRC_repairs'
    if not drc['violations']:
        status=('candidate_native_checks_pass_only_USB_open' if open_nets and all(n['net'] in USB for n in open_nets)
                else 'candidate_native_checks_pass_remaining_connections' if open_nets
                else 'candidate_native_checks_pass_review_pending')
    files=[BOARD,SOURCE,BOARD.with_suffix('.kicad_pro'),BOARD.with_suffix('.kicad_dru'),
           EDA/'routing-work/import-check.json',bom_path,Path(__file__),
           ROOT/'rev-f/tools/check_routes.py',ROOT/'rev-f/tools/check_bom.py',
           ROOT/'rev-f/tools/route_remaining.py',ROOT/'rev-f/tools/run_autorouter.py',
           preparation,session,run_path,ROOT/'.tools/freerouting/source.json']
    report={'checked_at':datetime.now(timezone.utc).isoformat(),'status':status,'release_ready':False,
            'DRC_violations':len(drc['violations']),'DRC_types':dict(Counter(v['type'] for v in drc['violations'])),
            'DRC_unconnected_items':len(drc['unconnected_items']),
            'native_nets_checked':len(nets),'open_nets':[n['net'] for n in open_nets],
            'open_non_USB_nets':[n['net'] for n in open_nets if n['net'] not in USB],
            'nets':nets,'planes':planes,'pad_parity':True,'protected_copper':preserved,
            'local_regulator_groups':len(local),'BOM_parity':bom_result,
            'track_segments_by_layer':dict(counts),'vias':sum(t.Type()==pcb.PCB_VIA_T for t in tracks),
            'fault_injections_detected':faults,'DRC_command':cmd,
            'input_hashes':{str(p.relative_to(ROOT)):digest(p) for p in files},
            'output_hashes':{str(drc_path.relative_to(ROOT)):digest(drc_path)},
            'remaining':['Resolve every DRC finding and remaining physical disconnection',
                         'Route and qualify USB geometry for both supplier stackups',
                         'Review supply widths, local bypass loops, ground returns and thermal layout',
                         'Finish component qualification, mechanics, CAM and both supplier quotes',
                         'Physical first-article and system acceptance']}
    (EDA/'route-candidate-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','DRC_violations','DRC_types','DRC_unconnected_items',
                      'native_nets_checked','open_non_USB_nets','track_segments_by_layer','vias',
                      'protected_copper','fault_injections_detected']},indent=2))


if __name__=='__main__':
    if sys.argv[1:]==['--fault']:fault()
    elif sys.argv[1:]==['--fault-via-width']:fault('via_width')
    else:main()
