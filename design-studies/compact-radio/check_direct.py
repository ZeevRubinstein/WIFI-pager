#!/usr/bin/env python3
"""Verify the wide feed plus one explicit VSYS width change; preserve all else."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'supply'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import pad_snapshot,uid
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def signature(t):
    if t.Type()==pcb.PCB_TRACE_T:return (t.Type(),t.GetNetname(),t.GetLayer(),t.GetStart().x,t.GetStart().y,t.GetEnd().x,t.GetEnd().y,t.GetWidth(),t.IsLocked())
    assert t.Type()==pcb.PCB_VIA_T
    return (t.Type(),t.GetNetname(),t.GetPosition().x,t.GetPosition().y,t.GetDrillValue(),tuple(t.GetWidth(l) for l in [pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu]),t.TopLayer(),t.BottomLayer(),t.IsLocked())
def main():
    for vendor in ['jlc','pcbway']:
        source=EDA/('Pager-Compact-supply-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-direct-'+vendor+'.kicad_pcb')
        pp=WORK/'direct-plan.json';plan=json.loads(pp.read_text());bp=WORK/vendor/'direct-build.json';build=json.loads(bp.read_text())
        cp=HERE/'routing'/(vendor+'-direct-check.json');c=json.loads(cp.read_text());assert c['DRC_violations']==c['unconnected_items']==0 and not c['open_nets']
        assert sha(target)==build['output_sha256']
        for d in [build,c]:
            for group in ['input_hashes','output_hashes']:
                for p,h in d.get(group,{}).items():assert sha(ROOT/p)==h,('Stale direct-feed evidence',p)
        before=pcb.LoadBoard(str(source));after=pcb.LoadBoard(str(target));assert pad_snapshot(before)==pad_snapshot(after)
        old={uid(t):signature(t) for t in before.GetTracks()};new={uid(t):signature(t) for t in after.GetTracks()}
        bridge='759a8b48-7a2e-43ea-bf63-80d6896532ea'
        assert build['VSYS_bridge_uuid']==bridge and build['VSYS_bridge_width_change_mm']==[.2,.35]
        expected=list(old[bridge]);assert expected[1]=='VSYS' and expected[-2]==pcb.FromMM(.2);expected[-2]=pcb.FromMM(.35)
        assert new[bridge]==tuple(expected),'Unexpected VSYS bridge change'
        assert all(new.get(k)==v for k,v in old.items() if k!=bridge),'Existing trace/via changed'
        additions=[t for t in after.GetTracks() if uid(t) not in old]
        assert all(t.GetNetname()=='+3V3' and t.IsLocked() for t in additions)
        vias=[t for t in additions if t.Type()==pcb.PCB_VIA_T];traces=[t for t in additions if t.Type()==pcb.PCB_TRACE_T]
        assert len(vias)==len(plan['vias'])==2
        assert all(t.GetWidth()==pcb.FromMM(.8) and t.GetLayer() in [pcb.F_Cu,pcb.B_Cu] for t in traces)
        expected_traces=Counter((r['layer'],tuple(pcb.FromMM(x) for x in a),tuple(pcb.FromMM(x) for x in b)) for r in plan['routes'] for a,b in zip(r['points'],r['points'][1:]))
        actual_traces=Counter((t.GetLayer(),(t.GetStart().x,t.GetStart().y),(t.GetEnd().x,t.GetEnd().y)) for t in traces)
        assert actual_traces==expected_traces,'Native feed differs from planned endpoints'
        assert all(t.GetWidth(pcb.F_Cu)==pcb.FromMM(.6) and t.GetDrillValue()==pcb.FromMM(.3) for t in vias)
        assert sorted((t.GetPosition().x,t.GetPosition().y) for t in vias)==sorted(tuple(pcb.FromMM(x) for x in p) for p in plan['vias'])
        def edges(b):return sorted((d.GetStart().x,d.GetStart().y,d.GetEnd().x,d.GetEnd().y,d.GetWidth()) for d in b.GetDrawings() if d.GetLayer()==pcb.Edge_Cuts)
        assert edges(before)==edges(after)
        result={'status':'wide_feed_native_addition_and_preservation_pass','release_ready':False,'vendor':vendor,
            'connected_nets':len(c['nets']),'DRC_violations':0,'open_connections':0,'previous_trace_via_items_preserved_exactly':len(old)-1,
            'VSYS_bridge_width_only_change':{'uuid':bridge,'old_width_mm':.2,'new_width_mm':.35,'length_mm':3.8,'centreline_and_prior_copper_preserved':True},
            'new_3V3_trace_segments':len(traces),'new_3V3_vias':len(vias),'pad_placement_and_outline_unchanged':True,
            'mechanical_scope':'No component/outline changes; two additional 0.3 mm through holes with 0.6 mm copper lands. Physical assembly/process qualification pending.',
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,target,pp,bp,cp,Path(__file__),ROOT/'rev-f/tools/check_routes.py']}}
        (WORK/vendor/'direct-check.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='input_hashes'},indent=2))
if __name__=='__main__':main()
