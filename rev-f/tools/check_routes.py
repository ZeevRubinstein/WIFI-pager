#!/usr/bin/env python3
"""Check saved copper connectivity for the regulator's routed local circuits.

Uses KiCad's physical connectivity graph, not net-label equality or the routing
generator's segment list. A filled zone may join neighbours only when it has one
connected polygon; disconnected islands must never become a virtual short.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pcbnew as pcb

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
BOARD = EDA / 'Pager-F-routed.kicad_pcb'

# Electrical expectations are independent of local-routes.json.
GROUPS = {
    'SW1': ['U3.4', 'L1.1'],
    'SW2': ['U3.2', 'L1.2'],
    'REG_FB': ['U3.10', 'R31.2', 'R32.1', 'C34.2'],
    'VSYS_ANA': ['U3.8', 'R30.2', 'C31.1'],
    'VSYS': ['U3.5', 'U3.6', 'C30.1', 'R30.1'],
    '+3V3': ['U3.1', 'C32.1', 'C33.1', 'R31.1', 'C34.1'],
    'GND': ['U3.3', 'U3.7', 'U3.9', 'U3.11', 'C30.2', 'C31.2',
            'C32.2', 'C33.2', 'R32.2'],
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def uid(item):
    return item.m_Uuid.AsString()


def pads(board, label):
    ref, pin = label.split('.')
    fp = next(f for f in board.GetFootprints() if f.GetReference() == ref)
    result = [p for p in fp.Pads() if p.GetNumber() == pin]
    assert result, ('missing pad', label)
    return result


def physical_graph(board, include_planes=True):
    board.BuildConnectivity()
    connectivity = board.GetConnectivity()
    items = {uid(p): p for f in board.GetFootprints() for p in f.Pads()}
    items.update({uid(t): t for t in board.GetTracks()})
    graph = defaultdict(set)
    planes = []
    if include_planes:
        for zone in board.Zones():
            if zone.GetIsRuleArea():
                continue
            layers = list(zone.GetLayerSet().Seq())
            assert layers == [pcb.In1_Cu] and zone.GetNetname() == 'GND', 'Review new zone layer/net'
            polygons = zone.GetFilledPolysList(pcb.In1_Cu)
            assert zone.IsFilled() and polygons.OutlineCount() == 1, 'Ground fill absent or split into islands'
            planes.append({'net': 'GND', 'layer': board.GetLayerName(pcb.In1_Cu),
                           'filled_connected_polygons': polygons.OutlineCount()})
            items[uid(zone)] = zone
        assert len(planes) == 1, 'Expected one independently checked ground plane'
    for key, item in items.items():
        # Native methods return immediate physical neighbours, including plated
        # vias in TRACKS_VEC. Add reverse edges so zone contacts work both ways.
        for neighbour in list(connectivity.GetConnectedPads(item)) + list(connectivity.GetConnectedTracks(item)):
            other = uid(neighbour)
            assert other in items, 'Connectivity refers to an absent item'
            assert neighbour.GetNetCode() == item.GetNetCode(), 'Copper joins different nets'
            graph[key].add(other)
            graph[other].add(key)
    return items, graph, planes


def reachable(graph, start):
    seen, todo = set(), [start]
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        todo.extend(graph[key] - seen)
    return seen


def check_groups(board):
    items, graph, planes = physical_graph(board)
    results = []
    for net, labels in GROUPS.items():
        selected = [p for label in labels for p in pads(board, label)]
        assert all(p.GetNetname() == net for p in selected), (net, 'pad net differs from electrical expectation')
        connected = reachable(graph, uid(selected[0]))
        missing = [label for label in labels if any(uid(p) not in connected for p in pads(board, label))]
        assert not missing, (net, 'physical copper disconnected', missing)
        results.append({'net': net, 'expected_pad_groups': labels, 'physical_pads': len(selected),
                        'reachable_copper_items': len(connected), 'connected': True})
    return results, planes


def pad_snapshot(board):
    # A routing edit must not move, rotate or reassign a placed pad.
    return sorted((f.GetReference(), p.GetNumber(), p.GetPosition().x, p.GetPosition().y,
                   p.GetSize().x, p.GetSize().y, p.GetOrientationDegrees(),
                   p.GetNetname(), p.GetLayerSet().FmtHex())
                  for f in board.GetFootprints() for p in f.Pads())


def isolated_fault(case):
    broken = pcb.LoadBoard(str(BOARD))
    if case == 'switch_neck':
        label = 'Remove SW1 trace at U3 pin 4'
        broken.BuildConnectivity()
        candidates = list(broken.GetConnectivity().GetConnectedTracks(pads(broken, 'U3.4')[0]))
        assert len(candidates) == 1 and candidates[0].GetNetname() == 'SW1'
    elif case == 'ground_via':
        label = 'Remove analogue bypass ground-return via'
        items, graph, _ = physical_graph(broken, include_planes=False)
        path = reachable(graph, uid(pads(broken, 'C31.2')[0]))
        candidates = [items[key] for key in path if items[key].Type() == pcb.PCB_VIA_T]
        assert len(candidates) == 1, 'Identify the bypass return via independently'
    else:
        raise AssertionError(('unknown fault', case))
    # Keep the removed native object alive through the connectivity rebuild.
    # Each fault runs in its own process: repeated board creation/destruction
    # after Remove() produced invalid SWIG wrappers in KiCad 9.0.7 on this Mac.
    removed = next(t for t in broken.GetTracks() if uid(t) == uid(candidates[0]))
    broken.Remove(removed)
    try:
        check_groups(broken)
    except AssertionError as error:
        assert 'physical copper disconnected' in str(error), (label, 'wrong rejection', str(error))
        return {'fault': label, 'detected': str(error)}
    raise AssertionError(('fault was not detected', label))


def main():
    cli = ROOT / '.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'
    command = [str(cli), 'pcb', 'drc', '--format', 'json', '--output',
               str(EDA / 'routing-drc.json'), str(BOARD)]
    result = subprocess.run(command, text=True, capture_output=True, check=True)
    drc = json.loads((EDA / 'routing-drc.json').read_text())
    assert not drc['violations'], Counter(v['type'] for v in drc['violations'])
    board = pcb.LoadBoard(str(BOARD))
    placement = pcb.LoadBoard(str(EDA / 'Pager-F-placement.kicad_pcb'))
    assert pad_snapshot(board) == pad_snapshot(placement), 'Routing changed placed pads or pad nets'
    groups, planes = check_groups(board)

    faults = []
    for case in ['switch_neck', 'ground_via']:
        child = subprocess.run([sys.executable, str(Path(__file__)), '--fault', case],
                               text=True, capture_output=True)
        assert child.returncode == 0, (case, child.stdout, child.stderr)
        lines = [line.removeprefix('FAULT_RESULT=') for line in child.stdout.splitlines()
                 if line.startswith('FAULT_RESULT=')]
        assert len(lines) == 1, (case, 'missing fault evidence', child.stdout)
        faults.append(json.loads(lines[0]))
    inputs = [BOARD, EDA / 'Pager-F-placement.kicad_pcb', EDA / 'Pager-F-routed.kicad_pro',
              EDA / 'Pager-F-routed.kicad_dru', EDA / 'fabrication.json', Path(__file__)]
    report = {
        'status': 'local_regulator_copper_connectivity_pass', 'release_ready': False,
        'scope': __doc__.strip(), 'groups': groups, 'ground_planes': planes,
        'placement_pad_parity': True, 'fault_injections_detected': faults,
        'DRC_violations': len(drc['violations']), 'unconnected_items': len(drc['unconnected_items']),
        'drc_command': command, 'drc_output': result.stdout.strip(),
        'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in inputs},
        'output_hashes': {'rev-f/electronics/routing-drc.json': digest(EDA / 'routing-drc.json')},
        'limitations': ['Only the listed local regulator pad groups are routed and tested',
                       'No complete board connectivity, signal integrity, impedance or current/thermal qualification',
                       'No physical regulator startup, ripple, transient or EMI measurements'],
    }
    (EDA / 'routing-check.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ['status', 'DRC_violations', 'unconnected_items', 'fault_injections_detected']}, indent=2))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--fault':
        print('FAULT_RESULT=' + json.dumps(isolated_fault(sys.argv[2])))
    else:
        main()
