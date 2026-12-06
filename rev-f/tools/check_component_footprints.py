#!/usr/bin/env python3
"""Compare actual footprints with independently retained manufacturer drawings.

The DXF is read directly; this does not import the footprint generator. PDF
dimensions below were separately transcribed from the indicated drawing pages.
This is dimensional verification, not solder/process or RF qualification.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
from sexpr import parse, child, children

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
SOURCES = ROOT / 'references/shortlist'


def dxf_entities(path):
    lines = path.read_text().splitlines()
    pairs = [(int(a), b.strip()) for a, b in zip(lines[::2], lines[1::2])]
    entities = []
    for pair in pairs[pairs.index((2, 'ENTITIES')) + 1:]:
        if pair == (0, 'ENDSEC'):
            break
        if pair[0] == 0:
            entities.append([])
        entities[-1].append(pair)
    return entities


def bounds(points):
    return [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]


def midpoint(points):
    x1, y1, x2, y2 = bounds(points)
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def polygon_area(points):
    return abs(sum(a[0]*b[1]-b[0]*a[1]
                   for a, b in zip(points, points[1:]+points[:1]))) / 2


def manufacturer_mcu():
    entities = dxf_entities(SOURCES / 'ESP32-S3-MINI-1-footprint.dxf')
    outline, pads, antenna = [], [], []
    for e in entities:
        kind, attrs = e[0][1], dict(e)
        if kind == 'LINE' and attrs[8] == '图框':
            outline.extend([(float(attrs[10]), float(attrs[20])),
                            (float(attrs[11]), float(attrs[21]))])
        if kind == 'LINE' and attrs[8] == 'DELETE':
            antenna.append((float(attrs[10]), float(attrs[20])))
        if kind == 'LWPOLYLINE' and attrs[8] == 'DELETE':
            points = []
            for k, value in e:
                if k == 10:
                    points.append([float(value)])
                elif k == 20:
                    points[-1].append(float(value))
            pads.append(points)
    assert len(pads) == 73 and len(outline) == 8 and len(antenna) == 1
    cx, cy = midpoint(outline)
    convert = lambda ps: [(x-cx, cy-y) for x, y in ps]
    return convert(outline), [convert(p) for p in pads], convert(antenna)[0][1]


def pad_polygon(pad):
    x, y, *angle = map(float, child(pad, 'at')[1:])
    w, h = map(float, child(pad, 'size')[1:])
    shape = pad[3]
    corners = [(-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)]
    if shape == 'roundrect':
        assert float(child(pad, 'roundrect_rratio')[1]) == 0, 'Unexpected rounded MCU land'
        assert child(pad, 'chamfer')[1:] == ['top_left'], 'Wrong chamfer corner'
        cut = min(w, h)*float(child(pad, 'chamfer_ratio')[1])
        corners = [(-w/2+cut, -h/2), *corners[1:], (-w/2, -h/2+cut)]
    else:
        assert shape == 'rect', shape
    a = -math.radians(angle[0] if angle else 0)
    return [(x+u*math.cos(a)-v*math.sin(a), y+u*math.sin(a)+v*math.cos(a)) for u, v in corners]


def mcu_check(root, reference):
    outline, polygons, antenna = reference
    pads = children(root, 'pad')
    assert len(pads) == 73 and {p[1] for p in pads} == {str(n) for n in range(1, 66)}
    # Physical numbering independently follows Espressif MINI datasheet v1.7 p45.
    expected = {str(n): (-7, -3.4+.85*(n-1)) for n in range(1, 16)}
    expected.update({str(n): (-5.95+.85*(n-16), 9.55) for n in range(16, 31)})
    expected.update({str(n): (7, 8.5-.85*(n-31)) for n in range(31, 46)})
    expected.update({str(n): (5.95-.85*(n-46), -4.45) for n in range(46, 61)})
    expected.update({'62': (-7, -4.45), '63': (-7, 9.55), '64': (7, 9.55), '65': (7, -4.45)})
    remaining = list(range(len(polygons)))
    errors, sizes, areas = [], [], []
    for pad in pads:
        actual = pad_polygon(pad)
        center = midpoint(actual)
        if pad[1] != '61':
            assert math.dist(center, expected[pad[1]]) < 1e-6, (pad[1], 'number/position mismatch')
        i = min(remaining, key=lambda j: math.dist(center, midpoint(polygons[j])))
        target = polygons[i]
        err = math.dist(center, midpoint(target))
        assert err < .02, (pad[1], 'DXF position mismatch', err)
        ab, tb = bounds(actual), bounds(target)
        size_error = max(abs((ab[2]-ab[0])-(tb[2]-tb[0])), abs((ab[3]-ab[1])-(tb[3]-tb[1])))
        assert size_error < .001, (pad[1], 'DXF land size mismatch', size_error)
        assert len(actual) == len(target), (pad[1], 'DXF polygon/chamfer mismatch')
        vertex_error = max(min(math.dist(a, b) for b in target) for a in actual)
        assert vertex_error < .02, (pad[1], 'DXF land shape mismatch', vertex_error)
        remaining.remove(i)
        errors.append(err); sizes.append(size_error); areas.append(polygon_area(actual))
    fabs = [r for r in children(root, 'fp_rect') if child(r, 'layer')[1] == 'F.Fab']
    assert any(max(abs(x-y) for x, y in zip(bounds([list(map(float, child(r, k)[1:])) for k in ('start', 'end')]), bounds(outline))) < 1e-5 for r in fabs), 'Body outline mismatch'
    assert any(abs(float(child(r, 'end')[2])-antenna) < .01 for r in fabs), 'Antenna boundary mismatch'
    return {'lands': len(pads), 'distinct_pins': 65, 'max_DXF_center_error_mm': max(errors),
            'max_DXF_dimension_error_mm': max(sizes), 'body_mm': [15.4, 20.5],
            'central_ground_copper_area_mm2': sum(a for p, a in zip(pads, areas) if p[1] == '61'),
            'comparison_tolerances_mm': {'center_and_vertices': .02, 'dimensions': .001},
            'tolerance_reason': 'DXF center grid is offset ~0.012 mm from PDF nominal; these are CAD comparison tolerances, not manufacturing allowances.'}


def inductor_check(root):
    pads = children(root, 'pad')
    assert len(pads) == 2
    for pad, x in zip(sorted(pads, key=lambda p: p[1]), [-1.185, 1.185]):
        assert list(map(float, child(pad, 'at')[1:])) == [x, 0]
        assert list(map(float, child(pad, 'size')[1:])) == [.98, 3.4]
    return {'lands': 2, 'land_size_mm': [.98, 3.4], 'center_spacing_mm': 2.37,
            'source': 'Coilcraft document 745-3, 2026-03-10, page 3',
            'height_max_mm': 2.10, 'source_ratings_25C': {'Isat_10pct_drop_A': 3.1, 'DCR_max_ohm': .0235},
            'remaining': 'Winding-start assembly orientation, actual current/temperature, solder process and both-factory sourcing'}


def connector_check(path, family):
    root = parse(path.read_text())
    pads = children(root, 'pad')
    assert sorted(p[1] for p in pads) == ['1', '2', 'MP', 'MP']
    # Mounting-side views, rotated as a complete part to put entry at +Y.
    # PH ePH-new p1: 2mm pitch, signal width >=1, MP 1.5x3.4,
    # 1.6 from outer signal center to inner MP edge, overall span >=9.
    # SH eSH p1: 1mm pitch, signal .6x1.55, MP 1.2x1.8,
    # .7 from outer signal center to inner MP edge, overall span 5.55.
    if family == 'PH':
        expected = [('1', -1, -2.85, 1, 3.5), ('2', 1, -2.85, 1, 3.5),
                    ('MP', -3.35, 2.9, 1.5, 3.4), ('MP', 3.35, 2.9, 1.5, 3.4)]
        source = 'JST ePH-new, page 1, SM4 side-entry mounting-side land pattern'
    else:
        expected = [('1', -.5, -2, .6, 1.55), ('2', .5, -2, .6, 1.55),
                    ('MP', -1.8, 1.875, 1.2, 1.8), ('MP', 1.8, 1.875, 1.2, 1.8)]
        source = 'JST eSH, page 1, side-entry mounting-side land pattern'
    actual = sorted((p[1], *map(float, child(p, 'at')[1:3]), *map(float, child(p, 'size')[1:])) for p in pads)
    for a, e in zip(actual, sorted(expected)):
        assert a[0] == e[0] and max(abs(x-y) for x, y in zip(a[1:], e[1:])) < 1e-6, (family, 'land mismatch', a, e)
    return {'lands': 4, 'source': source, 'pin_1_mapping': 'Pin 1 left when cable entry faces +Y; viewed from mounting side',
            'scope': 'Land bounding boxes, spacing, numbering and two metal hold-downs; KiCad rounded corners retained. Does not establish cable polarity or mating-harness qualification.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stock-footprints', type=Path, required=True)
    a = p.parse_args()
    local = EDA / 'footprints/Pager.pretty'
    mcu = local / 'ESP32-S3-MINI-1_ManufacturerLand.kicad_mod'
    inductor = local / 'Coilcraft_XFL4020_4x4mm.kicad_mod'
    root = parse(mcu.read_text())
    reference = manufacturer_mcu()
    checked = mcu_check(root, reference)
    faults = []
    for title, change in [('oversized center land', 'size'), ('missing chamfer', 'shape'), ('wrong pin number', 'number')]:
        broken = copy.deepcopy(root)
        pad = next(p for p in children(broken, 'pad') if p[1] == ('1' if change == 'number' else '61'))
        if change == 'size': child(pad, 'size')[1:] = [1.3, 1.3]
        elif change == 'shape': pad[3] = 'rect'
        else: pad[1] = '2'
        try: mcu_check(broken, reference)
        except AssertionError: faults.append(title)
        else: raise AssertionError('Fault not detected: '+title)
    stock = a.stock_footprints / 'RF_Module.pretty/ESP32-S2-MINI-1.kicad_mod'
    try: mcu_check(parse(stock.read_text()), reference)
    except AssertionError as e: stock_result = {'matches_complete_manufacturer_drawing': False, 'first_mismatch': str(e)}
    else: stock_result = {'matches_complete_manufacturer_drawing': True}
    ph = a.stock_footprints/'Connector_JST.pretty/JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal.kicad_mod'
    sh = a.stock_footprints/'Connector_JST.pretty/JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal.kicad_mod'
    inputs = [Path(__file__), mcu, inductor, stock, ph, sh, SOURCES/'ESP32-S3-MINI-1-footprint.dxf',
              SOURCES/'ESP32-S3-MINI.pdf', SOURCES/'XFL4020.pdf', SOURCES/'JST-PH.pdf', SOURCES/'JST-SH.pdf']
    report = {'status': 'pass', 'release_ready': False, 'scope': 'MCU, inductor and battery/thermistor connector footprint dimensions',
              'MCU': checked, 'inductor': inductor_check(parse(inductor.read_text())),
              'connectors': {'J1': connector_check(ph, 'PH'), 'J2': connector_check(sh, 'SH')},
              'fault_injections_detected': faults, 'stock_comparison': stock_result,
              'remaining': ['RF clearance and performance', 'Stencil/thermal-via/process qualification', 'Loaded PCBA and case fit', 'Live availability at both factories'],
              'input_hashes': {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}}
    (EDA/'component-footprints-check.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ('status', 'MCU', 'fault_injections_detected', 'stock_comparison')}))


if __name__ == '__main__':
    main()
