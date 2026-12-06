#!/usr/bin/env python3
"""Audit complete routing against placement/netlist and exercise open-circuit detection."""
import argparse,hashlib,json,math,subprocess,sys,xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'routing'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import pad_snapshot,pads,uid,check_groups
from check_route_candidate import connectivity,protected_copper
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fault(which):
    board=pcb.LoadBoard(str(EDA/'Pager-Compact-full-jlc.kicad_pcb'));label='U3.4' if which=='regulator' else 'U1.13'
    board.BuildConnectivity();tracks=list(board.GetConnectivity().GetConnectedTracks(pads(board,label)[0]))
    assert len(tracks)==1,(label,len(tracks))
    removed=next(t for t in board.GetTracks() if uid(t)==uid(tracks[0]));net=removed.GetNetname();board.Remove(removed)
    nets,_=connectivity(board);assert not next(n for n in nets if n['net']==net)['connected']
    if which=='regulator':
        try:check_groups(board)
        except AssertionError as e:assert 'physical copper disconnected' in str(e)
        else:raise AssertionError('Regulator fault escaped group check')
    print('FAULT_RESULT='+json.dumps({'removed_pad_connection':label,'net':net,'physical_graph_detected':True}),flush=True)
def main():
    placement=EDA/'Pager-Compact-placement.kicad_pcb';netlist=EDA/'integrated.net.xml'
    mapping={(n.get('ref'),n.get('pin')):net.get('name') for net in ET.parse(netlist).getroot().findall('./nets/net') for n in net.findall('node')}
    faults=[]
    for which in ['regulator','usb']:
        r=subprocess.run([sys.executable,str(Path(__file__)),'--fault',which],capture_output=True,text=True)
        assert r.returncode==0,(which,r.stdout[-1000:],r.stderr[-1000:])
        faults.extend(json.loads(s.split('=',1)[1]) for s in r.stdout.splitlines() if s.startswith('FAULT_RESULT='))
    assert len(faults)==2
    results={};changed_envelopes=[]
    for vendor in ['jlc','pcbway']:
        target=EDA/('Pager-Compact-full-'+vendor+'.kicad_pcb');checkpath=WORK/(vendor+'-full-check.json');check=json.loads(checkpath.read_text())
        assert check['status']=='compact_USB_and_regulator_copper_pass' and not check['open_nets'] and check['unconnected_items']==0
        for category in ['input_hashes','output_hashes']:
            for p,h in check[category].items():assert sha(ROOT/p)==h,('Stale native check',p)
        board=pcb.LoadBoard(str(target));expected=pcb.LoadBoard(str(placement));fps={f.GetReference():f for f in expected.GetFootprints()}
        for ref,y,angle in [('R10',22,90),('R11',25.5,270)]:
            fps[ref].SetPosition(pcb.VECTOR2I(pcb.FromMM(4),pcb.FromMM(y)));fps[ref].SetOrientationDegrees(angle)
        assert pad_snapshot(board)==pad_snapshot(expected),'Unexpected component/pad change'
        def edges(b):
            return sorted((d.GetStart().x,d.GetStart().y,d.GetEnd().x,d.GetEnd().y,d.GetWidth()) for d in b.GetDrawings() if d.GetLayer()==pcb.Edge_Cuts)
        assert edges(board)==edges(expected),'Outline changed'
        physical=0
        for f in board.GetFootprints():
            for p in f.Pads():
                if p.GetNumber() and p.GetNetCode()>0:
                    assert mapping[f.GetReference(),p.GetNumber()]==p.GetNetname(),('Netlist differs',f.GetReference(),p.GetNumber());physical+=1
            if vendor=='jlc' and f.GetReference() in ['R10','R11']:
                f.BuildCourtyardCaches();b=f.GetCourtyard(pcb.F_CrtYd).BBox()
                changed_envelopes.append({'ref':f.GetReference(),'courtyard_xy_mm':[pcb.ToMM(b.GetX()),pcb.ToMM(b.GetY()),pcb.ToMM(b.GetRight()),pcb.ToMM(b.GetBottom())],'height_screen_mm':2.2})
        usb=pcb.LoadBoard(str(EDA/('Pager-Compact-usb-'+vendor+'.kicad_pcb')));preserved=protected_copper(usb,board)
        narrow=[]
        for t in board.GetTracks():
            if t.Type()==pcb.PCB_TRACE_T and t.GetNetname() in {'+3V3','VSYS','VBAT','VBUS','VBUS_RAW','LCD_LEDA','MOTOR_N'}:
                length=pcb.ToMM(math.dist((t.GetStart().x,t.GetStart().y),(t.GetEnd().x,t.GetEnd().y)))
                if t.GetWidth()<pcb.FromMM(.3) and length>2:
                    narrow.append({'net':t.GetNetname(),'width_mm':pcb.ToMM(t.GetWidth()),'length_mm':length,'layer':board.GetLayerName(t.GetLayer()),'xy_mm':[pcb.ToMM(t.GetStart().x),pcb.ToMM(t.GetStart().y)]})
        results[vendor]={'native_clearance_violations':0,'native_open_connections':0,'physical_nets_connected':len(check['nets']),
            'physical_numbered_pads_matched_to_netlist':physical,'fixed_USB_and_regulator_items_preserved':preserved,
            'all_other_placement_and_outline_unchanged':True,'narrow_supply_segments_requiring_review':sorted(narrow,key=lambda x:-x['length_mm'])}
    files=[placement,netlist,Path(__file__),HERE/'check_routing.py',ROOT/'rev-f/tools/check_routes.py',ROOT/'rev-f/tools/check_route_candidate.py']
    files += [EDA/('Pager-Compact-full-'+v+'.kicad_pcb') for v in ['jlc','pcbway']]+[WORK/(v+'-full-check.json') for v in ['jlc','pcbway']]
    result={'status':'both_compact_boards_native_connectivity_and_placement_audit_pass','release_ready':False,'vendors':results,
            'intentional_placement_changes':{'R10':[4,22,90],'R11':[4,25.5,270]},'changed_component_envelopes':changed_envelopes,
            'injected_open_circuits_detected':faults,'remaining':['Continuous ground-reference area check','Moved resistor enclosure clearance check','Supply widths/drop/return loops and full fabrication review','Physical unit/integration testing and both revised vendor quotes'],
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    (WORK/'native-audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'vendors':{v:{k:x for k,x in r.items() if k!='narrow_supply_segments_requiring_review'} for v,r in results.items()},'faults':faults,'narrow_supply_counts':{v:len(r['narrow_supply_segments_requiring_review']) for v,r in results.items()}},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--fault',choices=['regulator','usb']);a=p.parse_args()
    if a.fault:fault(a.fault)
    else:main()
