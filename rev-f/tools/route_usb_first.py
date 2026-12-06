#!/usr/bin/env python3
"""Route remaining nets around fixed USB/regulator copper; retain both vendor variants."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
USB_WORK = EDA/'routing-work/usb'
WORK = USB_WORK/'full'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p, value): p.write_text(json.dumps(value, indent=2)+'\n')


def verify_usb(vendor):
    path = USB_WORK/(vendor+'-check.json')
    proof = json.loads(path.read_text())
    assert proof['status'] == 'USB_first_geometry_and_length_screen_pass'
    for category in ['input_hashes', 'output_hashes']:
        for f, h in proof[category].items(): assert digest(ROOT/f) == h, ('Stale USB check', f)
    return path


def prepare():
    import pcbnew as pcb
    from route_remaining import dump_dsn, USB, POWER, LOADS
    from sexpr import Atom as A, parse, dump, child, children, form as f
    source = EDA/'Pager-F-usb-jlc-candidate.kicad_pcb'
    proof = verify_usb('jlc')
    WORK.mkdir(parents=True, exist_ok=True)
    board = pcb.LoadBoard(str(source))
    for track in board.GetTracks(): track.SetLocked(True)
    raw = WORK/'USB-fixed-raw.dsn'
    assert pcb.ExportSpecctraDSN(board, str(raw))
    dsn = parse(raw.read_text().replace('(string_quote ")', '(string_quote DQUOTE)'))
    structure = child(dsn, 'structure')
    keepouts = children(structure, 'via_keepout')
    assert len(keepouts) >= 4, 'Reference corridor was lost during DSN export'
    rule = child(structure, 'rule')
    rule[:] = f('rule', f('width', 200), f('clearance', 200), f('clearance', 150, f('type', A('smd_smd'))))
    network = child(dsn, 'network'); classes = children(network, 'class')
    assert len(classes) == 1
    old = classes[0]; network.remove(old)
    nets = {n[1] for n in children(network, 'net')}
    for name, selected, width in [('USB_Manual', USB, 200), ('Power', POWER, 500),
                                  ('Loads', LOADS, 300), ('Default', nets-USB-POWER-LOADS, 200)]:
        network.append(f('class', A(name), *sorted(selected), copy.deepcopy(child(old, 'circuit')),
                         f('rule', f('width', width), f('clearance', 200))))
    for kind in ['wire', 'via']:
        assert all(child(x, 'type')[1] == 'fix' for x in children(child(dsn, 'wiring'), kind))
    rendered = dump_dsn(dsn)
    assert child(parse(rendered), 'library') == child(dsn, 'library')
    assert children(child(parse(rendered), 'structure'), 'via_keepout') == keepouts
    target = WORK/'USB-fixed.dsn'
    target.write_text(rendered.replace('(string_quote DQUOTE)', '(string_quote ")')+'\n')
    inputs = [source, proof, source.with_suffix('.kicad_pro'), source.with_suffix('.kicad_dru'),
              Path(__file__), ROOT/'rev-f/tools/route_remaining.py', ROOT/'rev-f/tools/sexpr.py', ROOT/'.tools/freerouting/source.json']
    report = {'status': 'USB_first_full_routing_input_prepared', 'source': str(source.relative_to(ROOT)),
              'fixed_track_items': len(list(board.GetTracks())), 'via_keepout_layer_polygons': len(keepouts),
              'reserved_ground_layer': 'In1.Cu', 'dsn_sha256': digest(target),
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in inputs}}
    write(WORK/'input-check.json', report)
    print(json.dumps({k: report[k] for k in ['status', 'fixed_track_items', 'via_keepout_layer_polygons']}))


def run(name, passes):
    assert name.replace('-', '').isalnum() and 1 <= passes <= 50
    proof = json.loads((WORK/'input-check.json').read_text())
    for path, h in proof['input_hashes'].items(): assert digest(ROOT/path) == h, ('Stale routing input', path)
    dsn = WORK/'USB-fixed.dsn'; assert digest(dsn) == proof['dsn_sha256']
    session, log, state = [WORK/(name+suffix) for suffix in ['.ses', '.log', '-run.json']]
    assert not any(p.exists() for p in [session, log, state]), 'Use a new run name'
    command = [str(ROOT/'.tools/freerouting/freerouting-cli'), '-de', str(dsn), '-do', str(session),
        '--user_data_path='+str(ROOT/'.tools/freerouting'/('settings-'+name)),
        '--usage_and_diagnostic_data.disable_analytics=true', '--api_server.enabled=false', '--gui.enabled=false',
        '--router.autorouter.ignore_net_classes=USB_Manual', '--router.layers.routable=true,false,true,true',
        '--router.autorouter.max_passes='+str(passes), '--router.max_threads=2',
        '--router.autorouter.fallback_strategies=none', '--router.optimizer.enabled=false',
        '--router.neck_width_um=150', '--router.copper_to_edge_clearance_um=300']
    report = {'command': command, 'input_proof': proof, 'started_at': datetime.now(timezone.utc).isoformat()}
    with log.open('w') as output:
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        report.update(status='running', pid=process.pid); write(state, report)
        print('Routing PID '+str(process.pid)+'; log '+str(log.relative_to(ROOT)), flush=True)
        code = process.wait()
    report.update(status='completed' if code == 0 else 'failed', exit_code=code,
                  finished_at=datetime.now(timezone.utc).isoformat(), session_written=session.is_file())
    write(state, report)
    print(log.read_text()[-2200:])
    assert code == 0 and session.is_file()


def import_session(name):
    import pcbnew as pcb
    from check_routes import pad_snapshot
    from check_route_candidate import protected_copper
    session = WORK/(name+'.ses'); run_path = WORK/(name+'-run.json')
    run = json.loads(run_path.read_text())
    assert run['status'] == 'completed' and run['exit_code'] == 0 and run['session_written']
    for f, h in run['input_proof']['input_hashes'].items(): assert digest(ROOT/f) == h, ('Changed router source', f)
    assert digest(WORK/'USB-fixed.dsn') == run['input_proof']['dsn_sha256']
    # SES contains only new non-USB copper. The wider JLC reservation governs
    # the common routing; PCBWay keeps its own fixed USB geometry. Both native
    # boards must be checked independently after this shared-delta import.
    for vendor in ['jlc', 'pcbway']:
        usb_proof = verify_usb(vendor)
        source = EDA/('Pager-F-usb-'+vendor+'-candidate.kicad_pcb')
        target = EDA/('Pager-F-full-'+vendor+'-candidate.kicad_pcb')
        report_path = WORK/(vendor+'-import.json')
        if target.exists(): assert digest(target) == json.loads(report_path.read_text())['output_sha256'], 'External candidate edits'
        board = pcb.LoadBoard(str(source)); original = pcb.LoadBoard(str(source))
        for track in board.GetTracks(): track.SetLocked(True)
        assert pcb.ImportSpecctraSES(board, str(session))
        assert pad_snapshot(board) == pad_snapshot(original)
        preserved = protected_copper(original, board)
        pcb.ZONE_FILLER(board).Fill(board.Zones())
        pcb.SaveBoard(str(target), board)
        for suffix in ['.kicad_pro', '.kicad_dru']: shutil.copyfile(source.with_suffix(suffix), target.with_suffix(suffix))
        report = {'status': 'full_candidate_imported_native_checks_required', 'release_ready': False,
                  'vendor': vendor, 'session_origin': 'JLC wider-USB reservation',
                  'preserved_fixed_copper': preserved, 'output_sha256': digest(target),
                  'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [source, usb_proof, session, run_path,
                       WORK/'input-check.json', WORK/'USB-fixed.dsn', Path(__file__)]}}
        write(report_path, report)
        print(json.dumps({'vendor': vendor, 'track_items': len(list(board.GetTracks())), 'preserved': preserved}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'run', 'import'])
    parser.add_argument('--name', default='usb1')
    parser.add_argument('--passes', type=int, default=12)
    args = parser.parse_args()
    if args.action == 'prepare': prepare()
    elif args.action == 'run': run(args.name, args.passes)
    else: import_session(args.name)
