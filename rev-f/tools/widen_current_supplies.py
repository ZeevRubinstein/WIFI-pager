#!/usr/bin/env python3
"""Widen current component-integrated supply copper; preserve quotation uploads.

Native KiCad exports pad/keepout/hole geometry. Shapely proposes wider segments;
native DRC and physical-net checks must independently accept the resulting board.
No current rating or thermal acceptance is inferred from the chosen widths.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
VENDOR = None
SOURCE = TARGET = WORK = None
POWER = {'VBAT', 'VSYS', '+3V3', 'VBUS', 'VBUS_RAW'}
LOADS = {'LCD_2V8', 'LCD_LEDA', 'MOTOR_N', 'BL_C1P', 'BL_C1N', 'BL_C2P', 'BL_C2N'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def native_build():
    import pcbnew as pcb
    from check_routes import uid, pad_snapshot

    proof_path = EDA / f'component-integration/{VENDOR}-check.json'
    proof = json.loads(proof_path.read_text())
    assert proof['DRC_violations'] == proof['DRC_unconnected_items'] == 0
    assert proof['connected_nets'] == 107
    for name, value in proof['input_hashes'].items():
        assert digest(ROOT / name) == value, ('Stale source verification', name)
    report_path = WORK / 'build.json'
    if TARGET.exists():
        assert report_path.exists() and digest(TARGET) == json.loads(report_path.read_text())['output_sha256'], 'External target edits'
    WORK.mkdir(parents=True, exist_ok=True)
    board = pcb.LoadBoard(str(SOURCE))
    layers = [pcb.F_Cu, pcb.In2_Cu, pcb.B_Cu]

    def xy(v):
        return [pcb.ToMM(v.x), pcb.ToMM(v.y)]

    def polys(shape):
        def ring(line):
            return [xy(line.CPoint(i)) for i in range(line.PointCount())]
        return [{'shell': ring(shape.Outline(i)),
                 'holes': [ring(shape.Hole(i, j)) for j in range(shape.HoleCount(i))]}
                for i in range(shape.OutlineCount())]

    geometry = {'source_sha256': digest(SOURCE), 'obstacles': [], 'traces': [], 'keepouts': []}
    outline = pcb.SHAPE_POLY_SET()
    assert board.GetBoardPolygonOutlines(outline)
    geometry['outline'] = polys(outline)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            for layer in layers:
                if pad.IsOnLayer(layer):
                    geometry['obstacles'].append({'id': uid(pad), 'net': pad.GetNetname(), 'layer': layer,
                        'polys': polys(pad.GetEffectivePolygon(layer, pcb.ERROR_OUTSIDE)), 'clearance': .2})
            if pad.GetDrillSize().x:
                holes = pcb.SHAPE_POLY_SET()
                pad.TransformHoleToPolygon(holes, 0, pcb.FromMM(.001), pcb.ERROR_OUTSIDE)
                for layer in layers:
                    geometry['obstacles'].append({'id': uid(pad), 'net': pad.GetNetname(), 'layer': layer,
                        'polys': polys(holes), 'clearance': .3})
    for track in board.GetTracks():
        if track.Type() == pcb.PCB_TRACE_T:
            row = {'id': uid(track), 'net': track.GetNetname(), 'layer': track.GetLayer(),
                   'start': xy(track.GetStart()), 'end': xy(track.GetEnd()),
                   'width': pcb.ToMM(track.GetWidth()), 'locked': track.IsLocked()}
            geometry['traces'].append(row)
            geometry['obstacles'].append(dict(row, clearance=.2))
        else:
            assert track.Type() == pcb.PCB_VIA_T
            for layer in layers:
                geometry['obstacles'].append({'id': uid(track), 'net': track.GetNetname(), 'layer': layer,
                    'center': xy(track.GetPosition()), 'radius': pcb.ToMM(track.GetWidth(layer)) / 2,
                    'clearance': .2})
                geometry['obstacles'].append({'id': uid(track), 'net': track.GetNetname(), 'layer': layer,
                    'center': xy(track.GetPosition()), 'radius': pcb.ToMM(track.GetDrillValue()) / 2,
                    'clearance': .3})
    for zone in board.Zones():
        if zone.GetIsRuleArea() and zone.GetDoNotAllowTracks():
            geometry['keepouts'].append({'layers': list(zone.GetLayerSet().Seq()), 'polys': polys(zone.Outline())})
    write(WORK / 'geometry.json', geometry)
    subprocess.run([str(ROOT / '.tools/geometry/bin/python'), str(Path(__file__)), 'plan', '--vendor', VENDOR], check=True)
    plan = json.loads((WORK / 'width-plan.json').read_text())
    assert plan['geometry_sha256'] == digest(WORK / 'geometry.json')
    tracks = {uid(t): t for t in board.GetTracks()}
    removed = []  # Keep native SWIG owners alive until the process exits.
    for change in plan['changes']:
        original = tracks[change['id']]
        assert original.Type() == pcb.PCB_TRACE_T and not original.IsLocked()
        for section in change['sections']:
            t = pcb.PCB_TRACK(board)
            t.SetStart(pcb.VECTOR2I(*(pcb.FromMM(v) for v in section['start'])))
            t.SetEnd(pcb.VECTOR2I(*(pcb.FromMM(v) for v in section['end'])))
            t.SetWidth(pcb.FromMM(section['width']))
            t.SetLayer(original.GetLayer())
            t.SetNetCode(original.GetNetCode())
            board.Add(t)
        board.Remove(original)
        removed.append(original)
    assert pad_snapshot(board) == pad_snapshot(pcb.LoadBoard(str(SOURCE)))
    pcb.ZONE_FILLER(board).Fill(board.Zones())
    pcb.SaveBoard(str(TARGET), board)
    for suffix in ['.kicad_pro', '.kicad_dru']:
        shutil.copyfile(SOURCE.with_suffix(suffix), TARGET.with_suffix(suffix))
    files = [SOURCE, SOURCE.with_suffix('.kicad_pro'), SOURCE.with_suffix('.kicad_dru'), proof_path,
             Path(__file__), ROOT / 'rev-f/tools/check_routes.py', WORK / 'geometry.json', WORK / 'width-plan.json']
    report = {'status': 'width_candidate_saved_independent_checks_required', 'release_ready': False,
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in files},
              'output_sha256': digest(TARGET), 'changed_original_segments': len(removed),
              'added_segments': sum(len(c['sections']) for c in plan['changes']),
              'notes': ['All original locked regulator copper preserved',
                        'No component movement, via changes, layer changes or centerline rerouting',
                        'Chosen widths are routing targets; no current or thermal rating is implied']}
    write(report_path, report)
    print(json.dumps({k: report[k] for k in ['status', 'changed_original_segments', 'added_segments']}))


def plan_widths():
    from shapely.geometry import Polygon, LineString, Point
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    geometry = json.loads((WORK / 'geometry.json').read_text())

    def polygon_list(data):
        return unary_union([Polygon(p['shell'], p['holes']) for p in data])

    def shape(row):
        if 'polys' in row:
            return polygon_list(row['polys'])
        if 'center' in row:
            # Circumscribe the circular obstacle despite polygon approximation.
            return Point(row['center']).buffer(row['radius'] + .001, quad_segs=64)
        return LineString([row['start'], row['end']]).buffer(row['width'] / 2 + .001, quad_segs=32)

    boundary = polygon_list(geometry['outline'])
    records = list(geometry['obstacles'])
    shapes = [shape(o) for o in records]
    keepouts = [(o['layers'], polygon_list(o['polys'])) for o in geometry['keepouts']]
    candidates = [t for t in geometry['traces'] if not t['locked'] and t['net'] in POWER | LOADS]
    candidates.sort(key=lambda t: (t['net'] not in POWER, -math.dist(t['start'], t['end']), t['id']))
    changes = []
    # Each proposal considers already-widened other nets as obstacles.
    for original in candidates:
        target = .8 if original['net'] in POWER else .4
        if original['width'] >= target:
            continue
        tree = STRtree(shapes)
        a, b = original['start'], original['end']
        count = max(1, math.ceil(math.dist(a, b) / .5))
        points = [[round(a[j] + (b[j] - a[j]) * i / count, 6) for j in [0, 1]] for i in range(count + 1)]
        points[0], points[-1] = a, b
        sections = []
        for start, end in zip(points, points[1:]):
            line = LineString([start, end])
            capacity = 2 * (line.distance(boundary.boundary) - .303) if boundary.covers(line) else 0
            for layers, keepout in keepouts:
                if original['layer'] in layers:
                    capacity = min(capacity, 2 * (line.distance(keepout) - .003))
            for idx in tree.query(line.buffer(target / 2 + .31)):
                row = records[idx]
                if row['layer'] == original['layer'] and row['net'] != original['net']:
                    capacity = min(capacity, 2 * (line.distance(shapes[idx]) - row['clearance'] - .003))
            allowed = [w for w in [.2, .25, .3, .4, .5, .6, .8] if original['width'] < w <= min(capacity, target)]
            width = max(allowed, default=original['width'])
            if sections and sections[-1]['width'] == width:
                sections[-1]['end'] = end
            else:
                sections.append({'start': start, 'end': end, 'width': width})
        if any(s['width'] > original['width'] for s in sections):
            changes.append({'id': original['id'], 'net': original['net'], 'layer': original['layer'],
                            'old_width': original['width'], 'sections': sections})
            # Keep original copper in the index and add expanded sections.
            for section in sections:
                if section['width'] > original['width']:
                    row = dict(section, net=original['net'], layer=original['layer'], clearance=.2)
                    records.append(row)
                    shapes.append(shape(row))
    write(WORK / 'width-plan.json', {'geometry_sha256': digest(WORK / 'geometry.json'),
          'method': 'Sample original centerline at <=0.5 mm; entire subsegment clearance, 3 um margin; discrete widening only',
          'changes': changes, 'release_ready': False})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['build', 'plan'])
    parser.add_argument('--vendor', choices=['jlc', 'pcbway'], required=True)
    args = parser.parse_args()
    VENDOR = args.vendor
    SOURCE = EDA / f'Pager-F-components-{VENDOR}-candidate.kicad_pcb'
    TARGET = EDA / f'Pager-F-supply-{VENDOR}-candidate.kicad_pcb'
    WORK = EDA / f'routing-work/current-supply/{VENDOR}'
    if args.mode == 'build':
        native_build()
    else:
        plan_widths()
