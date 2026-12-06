#!/usr/bin/env python3
"""Export verified native PCB geometry for USB-first route planning."""
import argparse
import hashlib
import json
from pathlib import Path
import pcbnew as pcb
from check_routes import uid

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb'
BOARD = EDA/'Pager-F-power-candidate.kicad_pcb'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def xy(p): return [pcb.ToMM(p.x), pcb.ToMM(p.y)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='store_true', help='Reserve USB before general autorouting')
    baseline = parser.parse_args().baseline
    source = EDA/'Pager-F-routed.kicad_pcb' if baseline else BOARD
    proof_path = EDA/('routing-check.json' if baseline else 'power-route-check.json')
    proof = json.loads(proof_path.read_text())
    assert proof['status'] == ('local_regulator_copper_connectivity_pass' if baseline else 'power_width_candidate_native_pass')
    for category in ['input_hashes', 'output_hashes']:
        for path, value in proof[category].items():
            assert digest(ROOT/path) == value, ('Stale power candidate', path)
    old_path = EDA/'routing-work/power/geometry.json'
    # Pad, hole, via, outline and keepout geometry is unchanged by widening.
    # Remove every exported old track and replace with the current native tracks.
    geometry = json.loads(old_path.read_text())
    geometry['obstacles'] = [o for o in geometry['obstacles'] if 'start' not in o]
    board = pcb.LoadBoard(str(source))
    via_ids = {uid(t) for t in board.GetTracks() if t.Type() == pcb.PCB_VIA_T}
    geometry['obstacles'] = [o for o in geometry['obstacles'] if 'center' not in o or o['id'] in via_ids]
    tracks = [t for t in board.GetTracks() if t.Type() == pcb.PCB_TRACE_T]
    assert len(via_ids) == (5 if baseline else 218)
    geometry['traces'] = []
    for track in tracks:
        item = {'id': uid(track), 'net': track.GetNetname(), 'layer': track.GetLayer(),
                'start': xy(track.GetStart()), 'end': xy(track.GetEnd()),
                'width': pcb.ToMM(track.GetWidth()), 'locked': track.IsLocked()}
        geometry['traces'].append(item)
        geometry['obstacles'].append(dict(item, clearance=.2))
    geometry['pads'] = [{'label': f.GetReference()+'.'+p.GetNumber(), 'net': p.GetNetname(),
                         'xy': xy(p.GetPosition()), 'size': xy(p.GetSize()), 'id': uid(p)}
                        for f in board.GetFootprints() for p in f.Pads()]
    plane = next(z for z in board.Zones() if not z.GetIsRuleArea())
    assert plane.GetNetname() == 'GND' and plane.GetLayer() == pcb.In1_Cu
    shape = plane.GetFilledPolysList(pcb.In1_Cu)
    def ring(line): return [xy(line.CPoint(i)) for i in range(line.PointCount())]
    geometry['ground_reference'] = [{'shell': ring(shape.Outline(i)),
        'holes': [ring(shape.Hole(i, j)) for j in range(shape.HoleCount(i))]}
        for i in range(shape.OutlineCount())]
    geometry['source'] = str(source.relative_to(ROOT))
    geometry['source_sha256'] = digest(source)
    geometry['input_hashes'] = {str(p.relative_to(ROOT)): digest(p) for p in [source, proof_path, old_path, Path(__file__)]}
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK/'input.json').write_text(json.dumps(geometry, indent=2)+'\n')
    print(json.dumps({'status': 'USB_planning_geometry_exported', 'current_tracks': len(tracks),
                      'pads': len(geometry['pads']), 'board_sha256': digest(source)}))


if __name__ == '__main__': main()
