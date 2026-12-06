#!/usr/bin/env python3
"""Route remaining compact nets around fixed power/USB; never release by router status."""
import argparse,copy,hashlib,json,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'routing'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def checkproof(vendor):
    path=WORK/(vendor+'-usb-check.json');d=json.loads(path.read_text())
    assert d['status']=='compact_USB_and_regulator_copper_pass'
    for group in ['input_hashes','output_hashes']:
        for p,h in d[group].items():assert sha(ROOT/p)==h,('Stale USB proof',p)
    return path
def prepare():
    import pcbnew as pcb
    from route_remaining import dump_dsn,USB,POWER,LOADS
    from sexpr import Atom as A,parse,child,children,form as f
    source=EDA/'Pager-Compact-usb-jlc.kicad_pcb';proof=checkproof('jlc');checkproof('pcbway')
    board=pcb.LoadBoard(str(source))
    for t in board.GetTracks():t.SetLocked(True)
    raw=WORK/'compact-fixed-raw.dsn';assert pcb.ExportSpecctraDSN(board,str(raw))
    dsn=parse(raw.read_text().replace('(string_quote ")','(string_quote DQUOTE)'))
    structure=child(dsn,'structure');keepouts=children(structure,'via_keepout');assert len(keepouts)>=4
    rule=child(structure,'rule');rule[:]=f('rule',f('width',200),f('clearance',200),f('clearance',150,f('type',A('smd_smd'))))
    network=child(dsn,'network');old=children(network,'class');assert len(old)==1;old=old[0];network.remove(old)
    nets={n[1] for n in children(network,'net')}
    for name,selected,width in [('USB_Manual',USB,200),('Power',POWER,500),('Loads',LOADS,300),('Default',nets-USB-POWER-LOADS,200)]:
        assert selected<=nets
        network.append(f('class',A(name),*sorted(selected),copy.deepcopy(child(old,'circuit')),f('rule',f('width',width),f('clearance',200))))
    for kind in ['wire','via']:assert all(child(x,'type')[1]=='fix' for x in children(child(dsn,'wiring'),kind))
    rendered=dump_dsn(dsn);assert child(parse(rendered),'library')==child(dsn,'library')
    assert children(child(parse(rendered),'structure'),'via_keepout')==keepouts
    target=WORK/'compact-fixed.dsn';target.write_text(rendered.replace('(string_quote DQUOTE)','(string_quote ")')+'\n')
    files=[source,source.with_suffix('.kicad_pro'),source.with_suffix('.kicad_dru'),proof,Path(__file__),ROOT/'rev-f/tools/route_remaining.py',ROOT/'rev-f/tools/sexpr.py',ROOT/'.tools/freerouting/source.json']
    report={'status':'compact_full_routing_input_prepared','fixed_track_items':len(list(board.GetTracks())),
            'reserved_ground_layer':'In1.Cu','dsn_sha256':sha(target),'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    write(WORK/'autoroute-input.json',report);print(json.dumps({k:v for k,v in report.items() if k!='input_hashes'},indent=2))
def run(name,passes):
    assert name.replace('-','').isalnum() and 1<=passes<=50
    proof=json.loads((WORK/'autoroute-input.json').read_text());dsn=WORK/'compact-fixed.dsn'
    assert sha(dsn)==proof['dsn_sha256']
    for p,h in proof['input_hashes'].items():assert sha(ROOT/p)==h,('Stale routing input',p)
    session,log,state=[WORK/(name+s) for s in ['.ses','.log','-run.json']]
    assert not any(p.exists() for p in [session,log,state]),'Use a distinct run name'
    command=[str(ROOT/'.tools/freerouting/freerouting-cli'),'-de',str(dsn),'-do',str(session),
        '--user_data_path='+str(ROOT/'.tools/freerouting'/('settings-compact-'+name)),
        '--usage_and_diagnostic_data.disable_analytics=true','--api_server.enabled=false','--gui.enabled=false',
        '--router.autorouter.ignore_net_classes=USB_Manual','--router.layers.routable=true,false,true,true',
        '--router.autorouter.max_passes='+str(passes),'--router.max_threads=2',
        '--router.autorouter.fallback_strategies=none','--router.optimizer.enabled=false',
        '--router.neck_width_um=150','--router.copper_to_edge_clearance_um=300']
    report={'command':command,'input_proof':proof,'started_at':datetime.now(timezone.utc).isoformat()}
    with log.open('w') as output:
        process=subprocess.Popen(command,stdout=output,stderr=subprocess.STDOUT)
        report.update(status='running',pid=process.pid);write(state,report)
        print('Routing PID '+str(process.pid)+'; log '+str(log.relative_to(ROOT)),flush=True);code=process.wait()
    report.update(status='completed' if code==0 else 'failed',exit_code=code,finished_at=datetime.now(timezone.utc).isoformat(),session_written=session.is_file())
    write(state,report);print(log.read_text()[-2400:]);assert code==0 and session.is_file()
def import_session(name):
    import pcbnew as pcb
    from check_routes import pad_snapshot
    from check_route_candidate import protected_copper
    session=WORK/(name+'.ses');runpath=WORK/(name+'-run.json');r=json.loads(runpath.read_text())
    assert r['status']=='completed' and r['exit_code']==0 and r['session_written']
    for p,h in r['input_proof']['input_hashes'].items():assert sha(ROOT/p)==h,('Changed routing input',p)
    for vendor in ['jlc','pcbway']:
        proof=checkproof(vendor);source=EDA/('Pager-Compact-usb-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-full-'+vendor+'.kicad_pcb')
        board=pcb.LoadBoard(str(source));original=pcb.LoadBoard(str(source))
        for t in board.GetTracks():t.SetLocked(True)
        assert pcb.ImportSpecctraSES(board,str(session));assert pad_snapshot(board)==pad_snapshot(original)
        preserved=protected_copper(original,board);pcb.ZONE_FILLER(board).Fill(board.Zones());pcb.SaveBoard(str(target),board)
        for suffix in ['.kicad_pro','.kicad_dru']:shutil.copyfile(source.with_suffix(suffix),target.with_suffix(suffix))
        report={'status':'compact_full_candidate_native_checks_required','release_ready':False,'vendor':vendor,
                'output_sha256':sha(target),'preserved_fixed_copper':preserved,
                'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,proof,session,runpath,Path(__file__)]}}
        write(WORK/(vendor+'-full-import.json'),report);print(json.dumps({'vendor':vendor,'track_items':len(list(board.GetTracks())),'preserved':preserved}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','run','import']);p.add_argument('--name',default='compact1');p.add_argument('--passes',type=int,default=12);a=p.parse_args()
    if a.action=='prepare':prepare()
    elif a.action=='run':run(a.name,a.passes)
    else:import_session(a.name)
