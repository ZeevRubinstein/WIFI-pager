#!/usr/bin/env python3
"""Independently inspect each USB-first full-board routing candidate."""
from collections import Counter
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import pcbnew as pcb
from check_routes import pad_snapshot, check_groups
from check_route_candidate import protected_copper, connectivity
from check_usb_routes import path_length, USB
from check_bom import validate as validate_bom

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb/full'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def point_mm(p): return (round(pcb.ToMM(p.x), 6), round(pcb.ToMM(p.y), 6))


def check(vendor, complete=False):
    source = EDA/('Pager-F-'+('full' if complete else 'usb')+'-'+vendor+'-candidate.kicad_pcb')
    target = EDA/('Pager-F-'+('complete' if complete else 'full')+'-'+vendor+'-candidate.kicad_pcb')
    work = WORK/'complete' if complete else WORK
    import_path = work/(vendor+('-build.json' if complete else '-import.json'))
    imported = json.loads(import_path.read_text())
    assert digest(target) == imported['output_sha256']
    for f, h in imported['input_hashes'].items(): assert digest(ROOT/f) == h, ('Stale full-board import', f)
    drc_path = work/(vendor+'-drc.json')
    command = [str(ROOT/'.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'), 'pcb', 'drc',
               '--format', 'json', '-o', str(drc_path), str(target)]
    subprocess.run(command, check=True, capture_output=True, text=True)
    drc = json.loads(drc_path.read_text())
    before, board = pcb.LoadBoard(str(source)), pcb.LoadBoard(str(target))
    assert pad_snapshot(before) == pad_snapshot(board)
    preserved = protected_copper(before, board)
    groups, _ = check_groups(board)
    nets, planes = connectivity(board)
    open_nets = [n for n in nets if not n['connected']]
    assert not [n for n in open_nets if n['net'] in USB], 'Fixed USB connectivity was lost'
    counts = Counter(board.GetLayerName(t.GetLayer()) for t in board.GetTracks() if t.Type() == pcb.PCB_TRACE_T)
    assert 'In1.Cu' not in counts
    usb_tracks = [t for t in board.GetTracks() if t.GetNetname() in USB]
    assert all(t.Type() == pcb.PCB_TRACE_T and t.GetLayer() == pcb.F_Cu for t in usb_tracks)
    assert len(usb_tracks) == len([t for t in before.GetTracks() if t.GetNetname() in USB]), 'USB copper altered by router'
    keepouts = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith('USB reference corridor')]
    assert len(keepouts) == 2 and all(z.GetDoNotAllowVias() and not z.GetDoNotAllowTracks() for z in keepouts)
    holes = [z.Outline().Hole(0, i) for z in keepouts for i in range(z.Outline().HoleCount(0))]
    if complete:
        assert len(holes) == 1 and holes[0].PointCount() == 64, 'Unexpected reference-reservation opening'
        ground_via = [t for t in board.GetTracks() if t.Type() == pcb.PCB_VIA_T and t.GetNetname() == 'GND'
                      and point_mm(t.GetPosition()) == (52.05, 42.7)]
        assert len(ground_via) == 1 and ground_via[0].GetWidth(pcb.F_Cu) == pcb.FromMM(.5)
        assert ground_via[0].GetDrillValue() == pcb.FromMM(.2)
        assert all(abs(math.dist(point_mm(holes[0].CPoint(i)), (52.05, 42.7))-.26) < .00001 for i in range(64))
    else:
        assert not holes
    plane = next(z for z in board.Zones() if not z.GetIsRuleArea())
    shape = plane.GetFilledPolysList(pcb.In1_Cu)
    samples, misses = 0, []
    for t in usb_tracks:
        a, b = t.GetStart(), t.GetEnd(); length = math.hypot(b.x-a.x, b.y-a.y)
        nx, ny = -(b.y-a.y)/length, (b.x-a.x)/length
        steps = math.ceil(pcb.ToMM(length)/.1)
        for i in range(steps+1):
            for side in [-1, 0, 1]:
                x = round(a.x+(b.x-a.x)*i/steps+side*nx*t.GetWidth()/2)
                y = round(a.y+(b.y-a.y)*i/steps+side*ny*t.GetWidth()/2)
                samples += 1
                if not shape.Contains(pcb.VECTOR2I(x, y)):
                    misses.append({'net': t.GetNetname(), 'xy_mm': [pcb.ToMM(x), pcb.ToMM(y)]})
    assert not misses, ('New routing interrupted USB reference samples', misses[:5])
    lengths = []
    for orientation, dm, dp in [('A', 'J3.A7', 'J3.A6'), ('B', 'J3.B7', 'J3.B6')]:
        minus = path_length(board, 'USB_DM', dm, 'R10.1')+path_length(board, 'USB_DM_MCU', 'R10.2', 'U1.23')
        plus = path_length(board, 'USB_DP', dp, 'R11.1')+path_length(board, 'USB_DP_MCU', 'R11.2', 'U1.24')
        assert abs(plus-minus) <= 1.5
        lengths.append({'orientation': orientation, 'DM_mm': minus, 'DP_mm': plus, 'DP_minus_DM_mm': plus-minus})
    bom_path = ROOT/'rev-f/assembly/bom-draft.json'; bom = json.loads(bom_path.read_text())
    for f, h in bom['input_hashes'].items(): assert digest(ROOT/f) == h, ('Stale BOM', f)
    bom_result = validate_bom(bom, board)
    status = ('full_native_connectivity_and_DRC_pass_review_pending' if not drc['violations'] and not open_nets
              else 'full_candidate_remaining_connections' if not drc['violations'] else 'full_candidate_DRC_rejected')
    files = [source, target, import_path, target.with_suffix('.kicad_pro'), target.with_suffix('.kicad_dru'),
             Path(__file__), ROOT/'rev-f/tools/check_routes.py', ROOT/'rev-f/tools/check_route_candidate.py',
             ROOT/'rev-f/tools/check_usb_routes.py', ROOT/'rev-f/tools/check_bom.py', bom_path]
    report = {'vendor': vendor, 'status': status, 'release_ready': False,
              'DRC_violations': len(drc['violations']), 'DRC_types': dict(Counter(v['type'] for v in drc['violations'])),
              'DRC_unconnected_items': len(drc['unconnected_items']), 'native_nets_checked': len(nets),
              'open_nets': [n['net'] for n in open_nets], 'open_non_USB_nets': [n['net'] for n in open_nets if n['net'] not in USB],
              'net_partitions': open_nets, 'fixed_USB_and_regulator_copper': preserved, 'pad_parity': True,
              'local_regulator_groups': len(groups), 'ground_planes': planes, 'BOM_parity': bom_result,
              'track_segments_by_layer': dict(counts), 'vias': sum(t.Type() == pcb.PCB_VIA_T for t in board.GetTracks()),
              'USB_reference_samples': samples, 'USB_reference_misses': misses, 'USB_vias': 0,
              'occupied_GND_via_openings': len(holes),
              'USB_lengths': lengths, 'USB_length_screen_mm': 1.5,
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in files},
              'output_hashes': {str(drc_path.relative_to(ROOT)): digest(drc_path)},
              'remaining': ['Power widths/current, bypass loops, thermal layout and full ground-return review',
                  'Exact parts and full populated enclosure fit; final CAM and both supplier quotes',
                  'Factory acceptance of supplier-specific USB geometry and fabrication process',
                  'Physical first-article and five-device system verification']}
    (work/(vendor+'-check.json')).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ['vendor', 'status', 'DRC_violations', 'DRC_types',
         'DRC_unconnected_items', 'open_nets', 'track_segments_by_layer', 'vias', 'USB_reference_samples']}, indent=2))
    assert not drc['violations']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--complete', action='store_true')
    args = parser.parse_args()
    for vendor in ['jlc', 'pcbway']: check(vendor, args.complete)
