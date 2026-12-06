#!/usr/bin/env python3
"""Add a wide regulator-to-MCU feed; plan against native geometry, then check natively."""
import argparse,hashlib,json,shutil,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'supply';EDA=HERE/'electronics'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def build(vendor):
    import pcbnew as pcb
    from route import add_track,v
    source=EDA/('Pager-Compact-supply-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-direct-'+vendor+'.kicad_pcb')
    pp=WORK/'direct-plan.json';p=json.loads(pp.read_text())
    for path,h in p['input_hashes'].items():assert sha(ROOT/path)==h,('Stale feed plan',path)
    proof=WORK/vendor/'check.json';c=json.loads(proof.read_text());assert c['status']=='compact_supply_widths_native_pass'
    for path,h in c['input_hashes'].items():assert sha(ROOT/path)==h,('Stale width candidate',path)
    board=pcb.LoadBoard(str(source))
    # Explicit exception to locked-copper preservation: increase only this
    # 3.8 mm main VSYS bridge, keeping its centreline and all prior copper.
    bridge=next(t for t in board.GetTracks() if str(t.m_Uuid.AsString())=='759a8b48-7a2e-43ea-bf63-80d6896532ea')
    assert bridge.GetNetname()=='VSYS' and bridge.GetLayer()==pcb.F_Cu and bridge.IsLocked()
    assert bridge.GetWidth()==pcb.FromMM(.2) and bridge.GetStart()==v([34.825,32.375]) and bridge.GetEnd()==v([38.625,32.375])
    bridge.SetWidth(pcb.FromMM(.35))
    for points,layer in [(r['points'],r['layer']) for r in p['routes']]:
        for a,b in zip(points,points[1:]):add_track(board,'+3V3',a,b,p['width_mm'],layer)
    for q in p['vias']:
        via=pcb.PCB_VIA(board);via.SetPosition(v(q));via.SetWidth(pcb.FromMM(p['via_diameter_mm']));via.SetDrill(pcb.FromMM(p['via_drill_mm']))
        via.SetViaType(pcb.VIATYPE_THROUGH);via.SetLayerPair(pcb.F_Cu,pcb.B_Cu);via.SetNet(board.FindNet('+3V3'));via.SetLocked(True);board.Add(via)
    pcb.ZONE_FILLER(board).Fill(board.Zones());pcb.SaveBoard(str(target),board)
    for suffix in ['.kicad_pro','.kicad_dru']:shutil.copyfile(source.with_suffix(suffix),target.with_suffix(suffix))
    result={'status':'direct_feed_added_native_checks_required','release_ready':False,'vendor':vendor,'new_vias':len(p['vias']),'output_sha256':sha(target),
            'VSYS_bridge_width_change_mm':[.2,.35],'VSYS_bridge_uuid':str(bridge.m_Uuid.AsString()),
            'input_hashes':{str(q.relative_to(ROOT)):sha(q) for q in [source,proof,pp,Path(__file__),HERE/'route.py']}}
    write(WORK/vendor/'direct-build.json',result);print(json.dumps({'vendor':vendor,'new_vias':len(p['vias']),'feed_width_mm':p['width_mm']}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['plan','build']);p.add_argument('--vendor',choices=['jlc','pcbway']);a=p.parse_args()
    if a.action=='plan':subprocess.run([str(ROOT/'.tools/geometry/bin/python'),str(HERE/'plan_direct_feed.py')],check=True)
    else:assert a.vendor;build(a.vendor)
