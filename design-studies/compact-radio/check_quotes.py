#!/usr/bin/env python3
"""Independent upload readback: all BOM cells, CPL, native outline and CAM."""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / 'quotes/2026-12-04-direct'
sys.path.insert(0, str(ROOT / 'rev-f/tools'))
from check_quote_package import read_xlsx
from sexpr import parse, child, children


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def edge_key(a, b):
    return tuple(sorted((tuple(round(float(v), 5) for v in a), tuple(round(float(v), 5) for v in b))))


def check_outline(text, native):
    assert '%FSLAX46Y46*%' in text and '%MOMM*%' in text
    actual, last = [], None
    for x, y, code in re.findall(r'^X(-?\d+)Y(-?\d+)D0([12])\*$', text, re.M):
        p = [int(x) / 1e6, -int(y) / 1e6]
        if code == '1':
            assert last is not None
            actual.append(edge_key(last, p))
        last = p
    expected = [edge_key(child(g, 'start')[1:3], child(g, 'end')[1:3]) for g in children(native, 'gr_line') if child(g, 'layer')[1] == 'Edge.Cuts']
    assert Counter(actual) == Counter(expected), 'CAM outline differs from native PCB'
    assert len(actual) == 34
    return len(actual)


def check_rows(cells, parts, vendor):
    refs = []
    for i, p in enumerate(parts):
        row = i + (2 if vendor == 'jlc' else 7)
        if vendor == 'jlc':
            expected = [' / '.join(p['values']), ','.join(p['designators']), p['footprint'].split(':')[1], p['quote_jlc_code'], p['mpn'], str(p['quantity_per_pager']), p['manufacturer']]
        else:
            expected = [str(i + 1), ','.join(p['designators']), str(p['quantity_per_pager']), p['manufacturer'], p['mpn'], ' / '.join(p['values']), p['footprint'].split(':')[1], 'SMD', ' '.join(p['assembly_notes'])]
        for col, value in enumerate(expected):
            address = f'{chr(65 + col)}{row}'
            assert cells.get(address, '') == value, (vendor, address, cells.get(address), value)
        refs.extend(cells[f'B{row}'].split(','))
    assert len(refs) == len(set(refs)) == 105
    return refs


def requirements(vendor):
    stackup = ('JLC04121H-7628: nominal ordering option 1.2 mm; published finished 1.12 mm +/-10%; 1 oz outer / 0.5 oz inner; outer dielectric 0.2104 mm; USB top-layer width 0.2906 mm, gap 0.20 mm.' if vendor == 'jlc' else
               'PCBWay construction 17: nominal ordering option 1.2 mm; published finished 1.21 mm +/-10%; 1 oz outer / 1 oz inner; outer dielectric 0.1855 mm at 70% inner copper; USB top-layer width 0.254 mm, gap 0.20 mm.')
    return f'''WI-FI PAGER COMPACT DIRECT / {vendor.upper()} / QUOTATION ONLY / 2026-12-04
NOT RELEASED FOR MANUFACTURE. No production authorization.

Quote FIVE fabricated and FIVE fully assembled boards. Exact-MPN turnkey sourcing.
49 BOM line items; 105 top-side placements per board; 525 placements for five.
BOM quantities are PER BOARD. Quote attrition and minimum purchase quantities separately.
Report unavailable parts. Do not silently omit, replace or change package/variant.

PCB: 4-layer FR-4, 66.5 x 52.0 mm outer extents, green mask, white silkscreen, ENIG.
Layer order: F.Cu / In1.Cu (GND reference) / In2.Cu / B.Cu.
{stackup}
Confirm this construction, finished thickness and 90-ohm differential USB target.
Quote impedance control/coupon and offered tolerance. Stackup/material/etch/mask acceptance remains open.
Profile includes two top-edge cable notches: 1.30 mm and 3.80 mm wide, nominal rounded-root radii 0.65 and 1.90 mm (faceted in CAM). Confirm routability and +/-0.10 mm outline tolerance, including panel/tooling cost.
All Gerbers and drill files share native absolute origin. Do not offset one layer independently.
Native generic .gbrjob metadata and drill-map PDFs are excluded from the upload archive because its generic stackup is not the specified vendor construction.

U1: exact ESP32-S3-WROOM-1U-N8 external-antenna module, 8 MB flash, no PSRAM.
JLCPCB catalog C2980297: Standard Assembly only, MSL3, X-ray required. Listing is not a stock reservation.
PCBWay procurement and package/process acceptance are not yet confirmed.
Local land pattern has nine center ground lands and twelve 0.25 mm thermal holes; review solder paste, solder wicking, via fill/plug/tent process and X-ray. Do not substitute MINI or the PCB-antenna WROOM-1 variant.
U10: exact TPS22950YBHR, six-ball 0.4 mm pitch, 0.20 mm NSMD lands. TPS22950C is not approved.
Confirm ENIG, X-ray, stencil and assembly capability. TI 0.075 mm stencil is a review reference, not final stencil authorization.
Review exposed-pad and thermal-via solder process for U2/U3 and all other exposed pads; identify process costs.

CPL: KiCad absolute origin, X right/Y up, millimetres, TOP side, unmodified native rotation.
Factory must review body centroid, pin 1, diode polarity and connector orientation against assembly drawing and exact component datasheets.
M1 is DNP for PCBA; spring-contact motor installs in enclosure, no reflow. H1-H3 and TP1-TP6 require no purchased parts.
LCD, external antenna/coax, protected battery, NTC/harness, motor, plastics, screws and final fitting are outside this PCBA quote and must be budgeted separately for FIVE COMPLETE PAGERS.
Quote PCB, all components, setup/stencil, assembly, X-ray/inspection, shipping to Israel, lead time and tax treatment separately. List every exclusion.
Programming and functional testing are not included in this upload; no firmware or Wi-Fi credentials are supplied to the factory.

Engineering status: native DRC and connectivity pass for both compact board variants. Power/thermal, antenna, battery, mechanical key details and physical unit/integration acceptance remain open. These are engineering quotation files only.
Sourcing: exact JLC codes for unchanged components are retained from the earlier quotation dataset; all availability must be rechecked for this quotation. U4 TLV7042DDFR / C2867856 had a prior shortage.
Module source: https://jlcpcb.com/partdetail/3401549-ESP32_S3_WROOM_1UN8/C2980297 (identity checked 2026-12-04).
'''


def main():
    data = json.loads((OUT / 'quote-data.json').read_text())
    parts = data['parts']
    for rel, h in data['input_hashes'].items():
        assert sha(ROOT / rel) == h, ('stale input', rel)
    for rel, h in data['preserved_previous_uploads'].items():
        assert sha(ROOT / rel) == h, ('old upload changed', rel)
    sheets = json.loads((OUT / 'spreadsheet-check.json').read_text())
    assert sheets['source_sha256'] == sha(OUT / 'quote-data.json')
    assert sheets['builder_sha256'] == sha(HERE / 'quote_bom.mjs')
    drawing_check = json.loads((OUT / 'assembly-drawing-check.json').read_text())
    for rel, h in drawing_check['input_hashes'].items():
        assert sha(ROOT / rel) == h, ('stale assembly drawing input', rel)
    results, faults = {}, []
    for vendor in ['jlc', 'pcbway']:
        dest = OUT / vendor
        prefix = 'Pager-Compact-' + vendor.upper()
        v = data['variants'][vendor]
        native = parse((ROOT / v['native_board']).read_text())
        assert sha(ROOT / v['native_board']) == v['native_board_sha256']
        book = dest / (prefix + '-BOM-QUOTE-ONLY.xlsx')
        cells = read_xlsx(book)
        refs = check_rows(cells, parts, vendor)
        wrong = dict(cells)
        u1row = next(i for i, p in enumerate(parts) if p['designators'] == ['U1']) + (2 if vendor == 'jlc' else 7)
        wrong[f'E{u1row}'] = 'ESP32-S3-MINI-1-N8'
        try: check_rows(wrong, parts, vendor)
        except AssertionError: faults.append(vendor + ': old module rejected after XLSX readback')
        else: raise AssertionError('Fault not detected')
        cpl = dest / (prefix + '-CPL-QUOTE-ONLY.csv')
        with cpl.open(newline='') as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 105 and {r['Designator'] for r in rows} == set(refs)
        assert [[r['Designator'], *[float(r[k]) for k in ['Mid X', 'Mid Y', 'Rotation']], r['Layer']] for r in rows] == v['positions']
        archive = ROOT / v['Gerber_archive']
        assert sha(archive) == v['Gerber_archive_sha256']
        with ZipFile(archive) as z:
            names = z.namelist()
            assert len(names) == 13 and len(set(names)) == 13
            assert all('/' not in n and '..' not in n for n in names)
            for n in names:
                assert z.read(n) == (dest / 'CAM-QUOTE-ONLY' / n).read_bytes()
            edge = z.read(next(n for n in names if n.endswith('.gm1'))).decode()
            edges = check_outline(edge, native)
            changed = edge.replace('X2000000Y-54000000', 'X3000000Y-54000000', 1)
            try: check_outline(changed, native)
            except AssertionError: faults.append(vendor + ': shifted Gerber outline rejected')
            else: raise AssertionError('Outline fault not detected')
            for suffix, function in [('.gtl', 'Copper,L1,Top'), ('.g1', 'Copper,L2,Inr'), ('.g2', 'Copper,L3,Inr'), ('.gbl', 'Copper,L4,Bot')]:
                text = z.read(next(n for n in names if n.endswith(suffix))).decode()
                assert f'%TF.FileFunction,{function}*%' in text and text.rstrip().endswith('M02*')
            drills = [z.read(n).decode() for n in names if n.endswith('.drl')]
            assert len(drills) == 2 and all('METRIC' in d and d.rstrip().endswith('M30') for d in drills)
            assert sum('NonPlated' in d for d in drills) == 1
        notes = dest / 'QUOTE-REQUIREMENTS.txt'
        # Packages have been uploaded. Verification must never rewrite supplier
        # bytes (even identical ZIP contents can have different timestamps).
        assert notes.read_text() == requirements(vendor), 'Quotation requirements changed'
        upload = archive
        if vendor == 'pcbway':
            upload = dest / (prefix + '-FABRICATION-QUOTE-ONLY.zip')
            with ZipFile(archive) as source, ZipFile(upload) as target:
                assert len(target.namelist()) == 14 and target.read(notes.name) == notes.read_bytes()
                for n in source.namelist():
                    assert target.read(n) == source.read(n), ('Fabrication archive differs', n)
        assert sha(ROOT / v['assembly_drawing']) == v['assembly_drawing_sha256']
        drawing_info = drawing_check['vendors'][vendor]
        drawing = ROOT / drawing_info['output']
        assert sha(drawing) == drawing_info['sha256']
        assert drawing_info['labels'] == 115 and drawing_info['index_placements'] == 105
        files = [upload, book, cpl, notes, drawing]
        if vendor == 'jlc':
            # JLC's assembly-remark upload accepts ZIP/PDF, not plain TXT.
            attachment = dest / (prefix + '-REQUIREMENTS-QUOTE-ONLY.zip')
            with ZipFile(attachment) as z:
                assert z.namelist() == [notes.name] and z.read(notes.name) == notes.read_bytes()
            files.append(attachment)
        results[vendor] = {'BOM_line_items': 49, 'placements_per_board': 105, 'placements_for_five': 525,
                           'CAM_files': 13, 'native_outline_segments_checked': edges,
                           'native_board_sha256': v['native_board_sha256'],
                           'files': {str(p.relative_to(ROOT)): sha(p) for p in files}}
    result = {'status': 'compact_quote_package_readback_pass', 'release_ready': False, 'quotes_received': False,
              'scope': 'Quotation artifact integrity, native BOM/CPL parity and CAM outline/layer checks; not physical or manufacturing acceptance.',
              'reports': results, 'faults_detected': faults, 'previous_uploads_preserved': len(data['preserved_previous_uploads']),
              'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__), ROOT / 'rev-f/tools/check_quote_package.py', OUT / 'quote-data.json', OUT / 'spreadsheet-check.json', OUT / 'assembly-drawing-check.json']}}
    (OUT / 'package-check.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'vendors': list(results), 'faults_detected': len(faults)}))


if __name__ == '__main__':
    main()
