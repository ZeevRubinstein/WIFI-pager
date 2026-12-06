#!/usr/bin/env python3
"""Read connector pad nets and drawing datums from both immutable native PCBs.

Run with: python3 verify/with_tools.py pcb-python
          design-studies/compact-enclosure/harness-review/read_connectors.py
No board is saved.
"""
import hashlib
import json
from pathlib import Path
import pcbnew as pcb

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXPECTED = {
    'jlc': 'c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379',
    'pcbway': '7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d',
}


def xy(point):
    return [pcb.ToMM(point.x), pcb.ToMM(point.y)]


def main():
    report = {'scope': 'Read-only native pad nets, coordinates and footprint drawings', 'boards': {}}
    for vendor, expected in EXPECTED.items():
        path = ROOT / f'design-studies/compact-radio/electronics/Pager-Compact-direct-{vendor}.kicad_pcb'
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == expected, (vendor, digest)
        board = pcb.LoadBoard(str(path))
        connectors = {}
        for footprint in board.GetFootprints():
            ref = footprint.GetReference()
            if ref not in ('J1', 'J2', 'U1', 'C4', 'R70', 'R71', 'U4', 'J4', 'M1'):
                continue
            graphics = []
            for graphic in footprint.GraphicalItems():
                if hasattr(graphic, 'GetStart') and hasattr(graphic, 'GetEnd'):
                    polygons = []
                    if hasattr(graphic, 'GetShape') and graphic.GetShape() == pcb.SHAPE_T_POLY:
                        shape = graphic.GetPolyShape()
                        for index in range(shape.OutlineCount()):
                            ring = shape.Outline(index)
                            polygons.append([xy(ring.CPoint(i)) for i in range(ring.PointCount())])
                    graphics.append({'layer': board.GetLayerName(graphic.GetLayer()),
                                     'shape': int(graphic.GetShape()) if hasattr(graphic, 'GetShape') else None,
                                     'is_rectangle': hasattr(graphic, 'GetShape') and graphic.GetShape() == pcb.SHAPE_T_RECT,
                                     'polygons': polygons,
                                     'start': xy(graphic.GetStart()), 'end': xy(graphic.GetEnd())})
            connectors[ref] = {
                'value': footprint.GetValue(), 'footprint': str(footprint.GetFPID().GetLibItemName()),
                'position': xy(footprint.GetPosition()), 'angle_deg': footprint.GetOrientationDegrees(),
                'flipped': footprint.IsFlipped(), 'graphics': graphics,
                'pads': [{'number': pad.GetNumber(), 'net': pad.GetNetname(), 'xy': xy(pad.GetPosition())}
                         for pad in footprint.Pads()],
            }
        assert set(connectors) == {'J1', 'J2', 'U1', 'C4', 'R70', 'R71', 'U4', 'J4', 'M1'}
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        report['boards'][vendor] = {'path': str(path.relative_to(ROOT)), 'sha256': digest,
                                    'connectors': connectors}
    a, b = (report['boards'][v]['connectors'] for v in ('jlc', 'pcbway'))
    for ref in ('J1', 'J2'):
        assert a[ref] == b[ref], ref
    report['connector_geometry_and_net_parity'] = True
    (HERE / 'native-connectors.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({v: {r: {k: q[k] for k in ('value', 'position', 'angle_deg', 'pads')}
                          for r, q in d['connectors'].items() if r in ('J1', 'J2')}
                      for v, d in report['boards'].items()}, indent=2))


if __name__ == '__main__':
    main()
