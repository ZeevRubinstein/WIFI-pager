#!/usr/bin/env python3
"""Independent native checks for the supply-width-only successor candidates."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import pcbnew as pcb
from check_routes import pad_snapshot, check_groups
from check_route_candidate import protected_copper, connectivity
from check_component_boards import native_parity
from check_bom import validate as validate_bom
from check_power_routes import width_inventory

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
ALLOWED = {'VBAT', 'VSYS', '+3V3', 'VBUS', 'VBUS_RAW', 'LCD_2V8', 'LCD_LEDA',
           'MOTOR_N', 'BL_C1P', 'BL_C1N', 'BL_C2P', 'BL_C2N'}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def unchanged_tracks(board):
    return sorted((t.GetNetname(), t.GetLayer(), t.GetStart().x, t.GetStart().y,
                   t.GetEnd().x, t.GetEnd().y, t.GetWidth(), t.IsLocked())
                  for t in board.GetTracks() if t.Type() == pcb.PCB_TRACE_T and
                  (t.GetNetname() not in ALLOWED or t.IsLocked()))


def main(vendor):
    work = EDA / f'routing-work/current-supply/{vendor}'
    source = EDA / f'Pager-F-components-{vendor}-candidate.kicad_pcb'
    target = EDA / f'Pager-F-supply-{vendor}-candidate.kicad_pcb'
    build_path = work / 'build.json'
    build = json.loads(build_path.read_text())
    assert sha(target) == build['output_sha256']
    for name, h in build['input_hashes'].items():
        assert sha(ROOT / name) == h, ('Stale width-generation input', name)
    for suffix in ['.kicad_pro', '.kicad_dru']:
        assert sha(source.with_suffix(suffix)) == sha(target.with_suffix(suffix))
    before, board = pcb.LoadBoard(str(source)), pcb.LoadBoard(str(target))
    assert pad_snapshot(before) == pad_snapshot(board), 'Component/pad geometry changed'
    assert unchanged_tracks(before) == unchanged_tracks(board), 'Signal or locked copper changed'
    copper = protected_copper(before, board)
    groups, _ = check_groups(board)
    nets, planes = connectivity(board)
    assert len(nets) == 107 and all(n['connected'] for n in nets)
    netlist = EDA / 'display-integrated.net.xml'
    parity = native_parity(ET.fromstring(netlist.read_text()), board)
    bom_path = ROOT / 'rev-f/assembly/bom-draft.json'
    purchasing = validate_bom(json.loads(bom_path.read_text()), board)
    drc_path = work / 'drc.json'
    command = [str(ROOT / '.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'),
               'pcb', 'drc', '--format', 'json', '-o', str(drc_path), str(target)]
    completed = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60)
    drc = json.loads(drc_path.read_text())
    widths, flagged = width_inventory(board)
    report = {'status': 'native_pass' if not drc['violations'] and not drc['unconnected_items'] else 'native_rejected',
              'release_ready': False, 'vendor': vendor, 'DRC_violations': len(drc['violations']),
              'DRC_unconnected_items': len(drc['unconnected_items']), 'connected_nets': len(nets),
              'all_source_copper_preserved': copper, 'pads_unchanged': True,
              'signal_and_locked_copper_unchanged': True, 'regulator_groups': groups,
              'ground_planes': planes, 'native_parity': parity, 'purchasing': purchasing,
              'widths': widths, 'flagged_long_narrow_segments': flagged,
              'trace_count': sum(t.Type() == pcb.PCB_TRACE_T for t in board.GetTracks()),
              'via_count': sum(t.Type() == pcb.PCB_VIA_T for t in board.GetTracks()),
              'command': command, 'command_stdout': completed.stdout,
              'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in [source, target, build_path,
                  target.with_suffix('.kicad_pro'), target.with_suffix('.kicad_dru'), netlist, bom_path,
                  Path(__file__), ROOT/'rev-f/tools/check_routes.py', ROOT/'rev-f/tools/check_route_candidate.py',
                  ROOT/'rev-f/tools/check_component_boards.py', ROOT/'rev-f/tools/check_bom.py',
                  ROOT/'rev-f/tools/check_power_routes.py']},
              'output_hashes': {str(drc_path.relative_to(ROOT)): sha(drc_path)},
              'limits': ['Width-only change; no component positions, signal geometry or vias changed',
                         'No assertion of current/thermal rating, transient performance or ground-return drop',
                         'This board is not the preliminary CAM uploaded to either supplier',
                         'Compact populated enclosure and final factory/physical acceptance remain open']}
    (work / 'check.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ['status','vendor','DRC_violations','DRC_unconnected_items',
        'connected_nets','trace_count','via_count','all_source_copper_preserved']},indent=2))
    print('Remaining long narrow segments:', len(flagged))
    assert report['status'] == 'native_pass', 'Native DRC rejected candidate'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor', choices=['jlc', 'pcbway'], required=True)
    main(parser.parse_args().vendor)
