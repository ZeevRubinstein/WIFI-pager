#!/usr/bin/env python3
"""Check native USB connectivity, clearance, path lengths and ground-reference samples.

This is a PCB geometry check, not a field solver, eye diagram or USB compliance
test. Factory stackup approval and actual enumeration/ESD testing remain open.
"""
from collections import defaultdict, Counter
import hashlib
import heapq
import json
import math
from pathlib import Path
import subprocess
import pcbnew as pcb
from check_routes import pad_snapshot, pads, check_groups
from check_route_candidate import protected_copper, connectivity

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb'
USB = {'USB_DM', 'USB_DP', 'USB_DM_MCU', 'USB_DP_MCU'}


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def point(p): return (p.x, p.y)


def path_length(board, net, start, end):
    """Centerline graph between physical pad centers, splitting segment junctions."""
    traces = [t for t in board.GetTracks() if t.GetNetname() == net]
    assert all(t.Type() == pcb.PCB_TRACE_T for t in traces)
    vertices = {point(p) for t in traces for p in [t.GetStart(), t.GetEnd()]}
    graph = defaultdict(list)
    for track in traces:
        a, b = point(track.GetStart()), point(track.GetEnd())
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy)
        cuts = []
        for v in vertices:
            position = ((v[0]-a[0])*dx+(v[1]-a[1])*dy)/length
            distance = abs((v[0]-a[0])*dy-(v[1]-a[1])*dx)/length
            if distance < 2 and -1 <= position <= length+1:
                cuts.append((position, v))
        for (_, u), (_, v) in zip(sorted(cuts), sorted(cuts)[1:]):
            distance = pcb.ToMM(math.dist(u, v))
            graph[u].append((v, distance)); graph[v].append((u, distance))
    first, last = pads(board, start)[0], pads(board, end)[0]
    assert first.GetNetname() == last.GetNetname() == net
    queue = [(0, point(first.GetPosition()))]; seen = set()
    while queue:
        cost, vertex = heapq.heappop(queue)
        if vertex in seen: continue
        seen.add(vertex)
        if vertex == point(last.GetPosition()): return cost
        for other, weight in graph[vertex]:
            if other not in seen: heapq.heappush(queue, (cost+weight, other))
    raise AssertionError(('No geometric USB path', net, start, end))


def check(vendor):
    source = EDA/'Pager-F-routed.kicad_pcb'
    target = EDA/('Pager-F-usb-'+vendor+'-candidate.kicad_pcb')
    build_path = WORK/(vendor+'-build.json')
    build = json.loads(build_path.read_text())
    assert digest(target) == build['output_sha256']
    for name, value in build['input_hashes'].items(): assert digest(ROOT/name) == value, ('Stale USB build', name)
    plan_path = WORK/(vendor+'-plan.json')
    plan = json.loads(plan_path.read_text())
    for name, value in plan['input_hashes'].items(): assert digest(ROOT/name) == value, ('Stale USB plan', name)
    drc_path = WORK/(vendor+'-drc.json')
    cli = ROOT/'.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'
    command = [str(cli), 'pcb', 'drc', '--format', 'json', '-o', str(drc_path), str(target)]
    subprocess.run(command, check=True, capture_output=True, text=True)
    drc = json.loads(drc_path.read_text())
    before, board = pcb.LoadBoard(str(source)), pcb.LoadBoard(str(target))
    assert pad_snapshot(before) == pad_snapshot(board)
    preserved = protected_copper(before, board)
    groups, _ = check_groups(board)
    nets, _ = connectivity(board)
    usb_nets = [n for n in nets if n['net'] in USB]
    assert len(usb_nets) == 4 and all(n['connected'] for n in usb_nets)
    usb = [t for t in board.GetTracks() if t.GetNetname() in USB]
    assert all(t.Type() == pcb.PCB_TRACE_T and t.GetLayer() == pcb.F_Cu for t in usb), 'USB via or layer transition'
    expected = pcb.FromMM(.2906 if vendor == 'jlc' else .254)
    assert all(t.GetWidth() == (pcb.FromMM(.2) if t.GetNetname().endswith('_MCU') else expected) for t in usb)
    zone = next(z for z in board.Zones() if not z.GetIsRuleArea())
    shape = zone.GetFilledPolysList(pcb.In1_Cu)
    assert shape.OutlineCount() == 1
    samples, misses = 0, []
    for track in usb:
        a, b = track.GetStart(), track.GetEnd()
        length = math.hypot(b.x-a.x, b.y-a.y)
        nx, ny = -(b.y-a.y)/length, (b.x-a.x)/length
        steps = math.ceil(pcb.ToMM(length)/.1)
        for i in range(steps+1):
            for side in [-1, 0, 1]:
                x = round(a.x+(b.x-a.x)*i/steps+side*nx*track.GetWidth()/2)
                y = round(a.y+(b.y-a.y)*i/steps+side*ny*track.GetWidth()/2)
                samples += 1
                if not shape.Contains(pcb.VECTOR2I(x, y)):
                    misses.append({'net': track.GetNetname(), 'xy_mm': [pcb.ToMM(x), pcb.ToMM(y)]})
    mcu = {'DM': path_length(board, 'USB_DM_MCU', 'R10.2', 'U1.23'),
           'DP': path_length(board, 'USB_DP_MCU', 'R11.2', 'U1.24')}
    lengths = []
    for orientation, dm, dp in [('A', 'J3.A7', 'J3.A6'), ('B', 'J3.B7', 'J3.B6')]:
        dm_length = path_length(board, 'USB_DM', dm, 'R10.1')+mcu['DM']
        dp_length = path_length(board, 'USB_DP', dp, 'R11.1')+mcu['DP']
        lengths.append({'connector_orientation': orientation, 'DM_centerline_mm': dm_length,
                        'DP_centerline_mm': dp_length, 'DP_minus_DM_mm': dp_length-dm_length})
    length_screen = all(abs(row['DP_minus_DM_mm']) <= 1.5 for row in lengths)
    report = {'vendor': vendor, 'status': 'USB_first_geometry_and_length_screen_pass' if not drc['violations'] and not misses and length_screen else 'USB_geometry_rejected',
              'release_ready': False, 'DRC_violations': len(drc['violations']),
              'DRC_types': dict(Counter(v['type'] for v in drc['violations'])), 'remaining_non_USB_connections': len(drc['unconnected_items']),
              'USB_nets': usb_nets, 'USB_trace_segments': len(usb), 'USB_vias': 0, 'signal_layer': 'F.Cu',
              'preserved_regulator_copper': preserved, 'local_regulator_groups': len(groups), 'pad_parity': True,
              'ground_reference_native_samples': samples, 'ground_reference_misses': misses,
              'connector_to_module_lengths': lengths, 'length_scope': 'Copper centerlines to pad centers, resistor bodies excluded equally; no module-internal routing or connector pin delay',
              'whole_copper_skew_screen_mm': 1.5, 'length_screen_pass': length_screen,
              'length_screen_scope': 'Engineering routing target, not a device guarantee or USB compliance limit',
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [source, target, build_path, plan_path, Path(__file__),
                  ROOT/'rev-f/tools/check_routes.py', ROOT/'rev-f/tools/check_route_candidate.py', target.with_suffix('.kicad_pro'), target.with_suffix('.kicad_dru')]},
              'output_hashes': {str(drc_path.relative_to(ROOT)): digest(drc_path)},
              'limitations': ['Centerline/edge sampling is not a continuous-area field or SI solution',
                  'Short escapes and connector branches differ from the coupled trunk; residual skew is explicit',
                  'Remaining nets must be routed around this USB-first layout',
                  'Factory stackup/impedance approval and physical USB/ESD operation remain untested']}
    (WORK/(vendor+'-check.json')).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ['vendor', 'status', 'DRC_violations', 'DRC_types', 'remaining_non_USB_connections',
                       'USB_trace_segments', 'ground_reference_native_samples', 'connector_to_module_lengths']}, indent=2))
    assert not drc['violations'] and not misses and length_screen, ('USB geometry failed', len(drc['violations']), len(misses), lengths)


if __name__ == '__main__':
    for vendor in ['jlc', 'pcbway']: check(vendor)
