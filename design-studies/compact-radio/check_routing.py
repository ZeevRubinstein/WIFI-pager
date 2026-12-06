#!/usr/bin/env python3
"""Inspect compact candidate copper independently of routing plans."""
import argparse,hashlib,json,math,subprocess,sys
from collections import Counter
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'routing'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import pad_snapshot,check_groups
from check_route_candidate import connectivity,protected_copper
from check_usb_routes import path_length
USB={'USB_DM','USB_DP','USB_DM_MCU','USB_DP_MCU'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(vendor,stage):
    target=EDA/('Pager-Compact-'+stage+'-'+vendor+'.kicad_pcb');source=EDA/('Pager-Compact-usb-seed-'+vendor+'.kicad_pcb')
    drcpath=WORK/(vendor+'-'+stage+'-drc.json');cli=ROOT/'.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'
    subprocess.run([str(cli),'pcb','drc','--format','json','-o',str(drcpath),str(target)],check=True,capture_output=True)
    d=json.loads(drcpath.read_text());board=pcb.LoadBoard(str(target));seed=pcb.LoadBoard(str(source))
    assert pad_snapshot(board)==pad_snapshot(seed)
    preserved=protected_copper(seed,board);groups,planes=check_groups(board);nets,_=connectivity(board)
    selected=[n for n in nets if n['net'] in USB];assert len(selected)==4 and all(n['connected'] for n in selected)
    usb=[t for t in board.GetTracks() if t.GetNetname() in USB]
    assert all(t.Type()==pcb.PCB_TRACE_T and t.GetLayer()==pcb.F_Cu for t in usb)
    width=.2906 if vendor=='jlc' else .254
    assert all(t.GetWidth()==pcb.FromMM(.2 if t.GetNetname().endswith('_MCU') else width) for t in usb)
    plane=next(z for z in board.Zones() if not z.GetIsRuleArea()).GetFilledPolysList(pcb.In1_Cu)
    assert plane.OutlineCount()==1
    samples=0;misses=[]
    for t in usb:
        a,b=t.GetStart(),t.GetEnd();length=math.hypot(b.x-a.x,b.y-a.y);steps=max(1,math.ceil(pcb.ToMM(length)/.1))
        nx,ny=-(b.y-a.y)/length,(b.x-a.x)/length
        for i in range(steps+1):
            for side in [-1,0,1]:
                x=round(a.x+(b.x-a.x)*i/steps+side*nx*t.GetWidth()/2);y=round(a.y+(b.y-a.y)*i/steps+side*ny*t.GetWidth()/2)
                samples+=1
                if not plane.Contains(pcb.VECTOR2I(x,y)):misses.append([pcb.ToMM(x),pcb.ToMM(y)])
    mcu={'DM':path_length(board,'USB_DM_MCU','R10.2','U1.13'),'DP':path_length(board,'USB_DP_MCU','R11.2','U1.14')}
    lengths=[]
    for orientation,dm,dp in [('A','J3.A7','J3.A6'),('B','J3.B7','J3.B6')]:
        lm=path_length(board,'USB_DM',dm,'R10.1')+mcu['DM'];lp=path_length(board,'USB_DP',dp,'R11.1')+mcu['DP']
        lengths.append({'connector_orientation':orientation,'DM_centerline_mm':lm,'DP_centerline_mm':lp,'DP_minus_DM_mm':lp-lm})
    passed=not d['violations'] and not misses and all(abs(x['DP_minus_DM_mm'])<=1.5 for x in lengths)
    counts=Counter(board.GetLayerName(t.GetLayer()) for t in board.GetTracks() if t.Type()==pcb.PCB_TRACE_T)
    assert 'In1.Cu' not in counts
    report={'status':'compact_USB_and_regulator_copper_pass' if passed else 'compact_routing_check_rejected','release_ready':False,
            'vendor':vendor,'stage':stage,'DRC_violations':len(d['violations']),'DRC_types':dict(Counter(v['type'] for v in d['violations'])),
            'unconnected_items':len(d['unconnected_items']),'nets':nets,'open_nets':[n['net'] for n in nets if not n['connected']],
            'USB_nets_connected':True,'USB_vias':0,'ground_reference_samples':samples,'ground_reference_misses':misses,
            'connector_to_module_lengths':lengths,'skew_target_mm':1.5,'skew_target_scope':'Engineering routing target; resistor body lengths excluded equally; no module-internal or connector propagation model',
            'local_regulator_groups':groups,'preserved_seed_copper':preserved,'pad_parity_with_seed':True,
            'trace_segments_by_layer':dict(counts),'vias':sum(t.Type()==pcb.PCB_VIA_T for t in board.GetTracks()),
            'limitations':['No factory stackup/impedance acceptance or physical electrical/USB/thermal/RF test','Ground sampling at 0.1 mm is not continuous-area reference validation','R10 and R11 differ from enclosure placement export; integrated mechanical recheck remains required'],
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [target,source,Path(__file__),target.with_suffix('.kicad_pro'),target.with_suffix('.kicad_dru'),ROOT/'rev-f/tools/check_routes.py',ROOT/'rev-f/tools/check_route_candidate.py',ROOT/'rev-f/tools/check_usb_routes.py']},
            'output_hashes':{str(drcpath.relative_to(ROOT)):sha(drcpath)}}
    (WORK/(vendor+'-'+stage+'-check.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','vendor','stage','DRC_violations','DRC_types','unconnected_items','connector_to_module_lengths','trace_segments_by_layer','vias']},indent=2),flush=True)
    assert passed,('DRC/ground/skew failed',len(d['violations']),len(misses),lengths)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stage',default='usb');p.add_argument('--vendor',choices=['jlc','pcbway','both'],default='both');a=p.parse_args()
    for v in ['jlc','pcbway'] if a.vendor=='both' else [a.vendor]:check(v,a.stage)
