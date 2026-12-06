#!/usr/bin/env python3
"""Independently check widened copper and report the remaining narrow supply paths.

Path lengths count complete native track items along a shortest connected-item
path. They can overcount pad/track overlaps and are screening metrics, not an
extracted resistance network, current/thermal simulation or bypass-loop proof.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import heapq
import json
from pathlib import Path
import subprocess
import pcbnew as pcb
from check_routes import physical_graph, uid, pads, pad_snapshot, check_groups
from check_route_candidate import protected_copper, connectivity

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
SOURCE = EDA / 'Pager-F-route-candidate.kicad_pcb'
TARGET = EDA / 'Pager-F-power-candidate.kicad_pcb'
WORK = EDA / 'routing-work/power'
NETS = {'+3V3', 'VSYS', 'VBAT', 'VBUS', 'VBUS_RAW', 'LCD_2V8', 'LCD_LEDA',
        'MOTOR_N', 'BL_C1P', 'BL_C1N', 'BL_C2P', 'BL_C2N'}
# Physical pin functions independently checked in check_power/control/usb/display.
PATHS = [('VBUS_RAW', 'J3.A4', 'U10.B1'), ('VBUS', 'U10.B2', 'U2.13'),
         ('VBAT', 'J1.1', 'U2.2'), ('VSYS', 'U2.10', 'U3.5'),
         ('+3V3', 'C32.1', 'U1.3'), ('+3V3', 'C32.1', 'U7.1'),
         ('+3V3', 'C32.1', 'U9.13'), ('+3V3', 'C32.1', 'M1.1'),
         ('+3V3', 'C3.1', 'U1.3'), ('VBUS', 'C20.1', 'U2.13'),
         ('VBAT', 'C21.1', 'U2.2'), ('VSYS', 'C22.1', 'U2.10'),
         ('+3V3', 'C64.1', 'U9.13'), ('BL_C1N', 'C66.2', 'U9.11')]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def path_metrics(board):
    items, graph, _ = physical_graph(board)
    results = []
    for net, source, target in PATHS:
        first, last = pads(board, source)[0], pads(board, target)[0]
        assert first.GetNetname() == last.GetNetname() == net
        queue = [(0, uid(first), [])]
        seen = set()
        found = None
        while queue:
            cost, key, path = heapq.heappop(queue)
            if key in seen:
                continue
            seen.add(key)
            path = path + [key]
            if key == uid(last):
                found = path
                break
            for other in graph[key] - seen:
                item = items[other]
                weight = pcb.ToMM(item.GetLength()) if item.Type() == pcb.PCB_TRACE_T else .01
                heapq.heappush(queue, (cost + weight, other, path))
        assert found, ('Supply path disconnected', source, target)
        traces = [items[k] for k in found if items[k].Type() == pcb.PCB_TRACE_T]
        results.append({'net': net, 'from': source, 'to': target,
                        'summed_trace_length_mm': sum(pcb.ToMM(t.GetLength()) for t in traces),
                        'length_below_0_3_mm': sum(pcb.ToMM(t.GetLength()) for t in traces if t.GetWidth() < pcb.FromMM(.3)),
                        'minimum_width_mm': min(pcb.ToMM(t.GetWidth()) for t in traces),
                        'via_count': sum(items[k].Type() == pcb.PCB_VIA_T for k in found),
                        'trace_uuids': [uid(t) for t in traces]})
    return results


def width_inventory(board):
    lengths = defaultdict(lambda: defaultdict(float))
    flagged = []
    for track in board.GetTracks():
        if track.Type() != pcb.PCB_TRACE_T or track.GetNetname() not in NETS:
            continue
        width, length = pcb.ToMM(track.GetWidth()), pcb.ToMM(track.GetLength())
        lengths[track.GetNetname()][round(width, 6)] += length
        if width < .3 and length > 2:
            flagged.append({'net': track.GetNetname(), 'layer': board.GetLayerName(track.GetLayer()),
                            'width_mm': width, 'length_mm': length, 'uuid': uid(track)})
    return ({net: [{'width_mm': w, 'summed_length_mm': length} for w, length in sorted(values.items())]
             for net, values in lengths.items()}, sorted(flagged, key=lambda t: -t['length_mm']))


def main():
    build_path = WORK / 'build.json'
    build = json.loads(build_path.read_text())
    assert digest(TARGET) == build['output_sha256']
    for name, value in build['input_hashes'].items():
        assert digest(ROOT / name) == value, ('Stale power-route input', name)
    for suffix in ['.kicad_pro', '.kicad_dru']:
        assert digest(TARGET.with_suffix(suffix)) == digest(SOURCE.with_suffix(suffix)), 'Design rules changed'
    drc_path = WORK / 'drc.json'
    command = [str(ROOT / '.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'),
               'pcb', 'drc', '--format', 'json', '-o', str(drc_path), str(TARGET)]
    subprocess.run(command, check=True, capture_output=True, text=True)
    drc = json.loads(drc_path.read_text())
    before, after = pcb.LoadBoard(str(SOURCE)), pcb.LoadBoard(str(TARGET))
    assert pad_snapshot(before) == pad_snapshot(after), 'Placed component/pad/net changed'
    copper = protected_copper(before, after)  # Every old trace and via, not only regulator copper.
    groups, _ = check_groups(after)
    nets, planes = connectivity(after)
    assert {n['net'] for n in nets if not n['connected']} == {'USB_DM', 'USB_DP', 'USB_DM_MCU', 'USB_DP_MCU'}
    counts = Counter(after.GetLayerName(t.GetLayer()) for t in after.GetTracks() if t.Type() == pcb.PCB_TRACE_T)
    assert 'In1.Cu' not in counts
    before_widths, _ = width_inventory(before)
    after_widths, flagged = width_inventory(after)
    paths_before, paths_after = path_metrics(before), path_metrics(after)
    for section in flagged:
        section['selected_paths'] = [row['from'] + ' -> ' + row['to'] for row in paths_after
                                     if section['uuid'] in row['trace_uuids']]
        section['classification'] = ('On a selected supply path; review load and bottleneck' if section['selected_paths']
                                      else 'Outside selected paths; branch current still needs review')
    reports = [build_path, TARGET, SOURCE, TARGET.with_suffix('.kicad_pro'), TARGET.with_suffix('.kicad_dru'),
               Path(__file__), ROOT / 'rev-f/tools/check_routes.py', ROOT / 'rev-f/tools/check_route_candidate.py',
               *(ROOT / name for name in build['input_hashes'])]
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'status': 'power_width_candidate_native_pass' if not drc['violations'] else 'power_width_candidate_DRC_rejected',
              'release_ready': False, 'DRC_violations': len(drc['violations']),
              'DRC_types': dict(Counter(v['type'] for v in drc['violations'])),
              'DRC_unconnected_items': len(drc['unconnected_items']), 'native_nets_checked': len(nets),
              'open_nets': [n['net'] for n in nets if not n['connected']],
              'all_source_copper_preserved': copper, 'pad_parity': True, 'local_regulator_groups': len(groups),
              'ground_planes': planes, 'track_segments_by_layer': dict(counts),
              'widths_before': before_widths, 'widths_after': after_widths,
              'path_metric_scope': __doc__, 'paths_before': paths_before, 'paths_after': paths_after,
              'remaining_long_narrow_segments': flagged,
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in reports},
              'output_hashes': {str(drc_path.relative_to(ROOT)): digest(drc_path)},
              'remaining': ['Review residual bottlenecks and routed bypass/charge-pump loops',
                            'Assign measured/design load envelopes; calculate trace/via drops and thermal limits',
                            'Route USB; qualify both supplier stackups and fabrication process',
                            'Mechanical/parts/CAM/quote integration and physical first-article acceptance']}
    (EDA / 'power-route-check.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ['status', 'DRC_violations', 'DRC_types', 'DRC_unconnected_items',
                     'all_source_copper_preserved', 'track_segments_by_layer']}, indent=2))
    print(json.dumps({'paths': [{k: v for k, v in row.items() if k != 'trace_uuids'} for row in paths_after],
                      'remaining_long_narrow_segments': len(flagged)}, indent=2))
    assert not drc['violations'], 'Native DRC rejected widened copper'


if __name__ == '__main__':
    main()
