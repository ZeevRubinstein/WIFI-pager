#!/usr/bin/env python3
"""Widen compact supply traces in separate boards; preserve fixed regulator/USB copper."""
import argparse,hashlib,json,math,shutil,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'supply'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def build(vendor):
    import pcbnew as pcb
    from check_routes import pad_snapshot,uid
    source=EDA/('Pager-Compact-full-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-supply-'+vendor+'.kicad_pcb');out=WORK/vendor
    out.mkdir(parents=True,exist_ok=True)
    proofpath=HERE/'routing'/(vendor+'-full-check.json');proof=json.loads(proofpath.read_text())
    assert proof['DRC_violations']==proof['unconnected_items']==0 and not proof['open_nets']
    for p,h in proof['input_hashes'].items():assert sha(ROOT/p)==h,('Stale routing check',p)
    if target.exists():assert sha(target)==json.loads((out/'build.json').read_text())['output_sha256'],'External candidate edits'
    board=pcb.LoadBoard(str(source));tracks={uid(t):t for t in board.GetTracks()};before=pad_snapshot(board)
    geometrypath=HERE/'routing'/('Pager-Compact-full-'+vendor+'-geometry.json');g=json.loads(geometrypath.read_text());assert sha(source)==g['source_sha256']
    for t in g['traces']:t['locked']=tracks[t['id']].IsLocked() or math.dist(t['start'],t['end'])<1e-6
    # Via-only reference areas do not prohibit tracks; fixed USB copper remains
    # a normal other-net clearance obstacle. Do not turn these into track bans.
    assert all(not z.GetDoNotAllowTracks() for z in board.Zones() if z.GetIsRuleArea())
    g['keepouts']=[];write(out/'geometry.json',g)
    subprocess.run([str(ROOT/'.tools/geometry/bin/python'),str(Path(__file__)),'plan','--vendor',vendor],check=True)
    plan=json.loads((out/'width-plan.json').read_text());assert sha(out/'geometry.json')==plan['geometry_sha256']
    removed=[]
    for change in plan['changes']:
        old=tracks[change['id']];assert old.Type()==pcb.PCB_TRACE_T and not old.IsLocked()
        for section in change['sections']:
            t=pcb.PCB_TRACK(board);t.SetStart(pcb.VECTOR2I(*(pcb.FromMM(x) for x in section['start'])))
            t.SetEnd(pcb.VECTOR2I(*(pcb.FromMM(x) for x in section['end'])));t.SetWidth(pcb.FromMM(section['width']))
            t.SetLayer(old.GetLayer());t.SetNetCode(old.GetNetCode());board.Add(t)
        board.Remove(old);removed.append(old)
    assert pad_snapshot(board)==before;pcb.ZONE_FILLER(board).Fill(board.Zones());pcb.SaveBoard(str(target),board)
    for s in ['.kicad_pro','.kicad_dru']:shutil.copyfile(source.with_suffix(s),target.with_suffix(s))
    files=[source,source.with_suffix('.kicad_pro'),source.with_suffix('.kicad_dru'),proofpath,geometrypath,Path(__file__),ROOT/'rev-f/tools/widen_current_supplies.py',out/'geometry.json',out/'width-plan.json']
    report={'status':'compact_supply_width_candidate_native_checks_required','release_ready':False,'vendor':vendor,
            'changed_original_segments':len(removed),'added_segments':sum(len(c['sections']) for c in plan['changes']),
            'output_sha256':sha(target),'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    write(out/'build.json',report);print(json.dumps({k:v for k,v in report.items() if k!='input_hashes'},indent=2),flush=True)
def plan(vendor):
    import widen_current_supplies as engine
    engine.WORK=WORK/vendor;engine.plan_widths()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['build','plan']);p.add_argument('--vendor',choices=['jlc','pcbway'],required=True);a=p.parse_args()
    if a.mode=='build':build(a.vendor)
    else:plan(a.vendor)
