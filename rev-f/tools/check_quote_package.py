#!/usr/bin/env python3
"""Read back supplier XLSX/CSV/CAM and record quotation-only upload manifests."""
import csv
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'rev-f/assembly/quotes/2026-12-04-preliminary'
NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_xlsx(p):
    with ZipFile(p) as z:
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = [''.join(x.itertext()) for x in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        doc = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        assert not doc.findall('.//s:f', NS), 'Upload BOM must contain literal data'
        cells = {}
        for c in doc.findall('.//s:sheetData/s:row/s:c', NS):
            v = c.find('s:v', NS)
            text = v.text if v is not None else ''
            if c.get('t') == 's':
                text = shared[int(text)]
            elif c.get('t') == 'inlineStr':
                text = ''.join(c.find('s:is', NS).itertext())
            cells[c.get('r')] = text or ''
        return cells


def main():
    data = json.loads((OUT / 'quote-data.json').read_text())
    bom = json.loads((ROOT / 'rev-f/assembly/bom-draft.json').read_text())
    parts = [p for p in bom['parts'] if p['scope'] == 'pcba']
    expected_refs = {r for p in parts for r in p['designators']}
    assert len(expected_refs) == 105 and len(parts) == 49
    for name, h in data['input_hashes'].items():
        assert sha(ROOT / name) == h, ('stale quote input', name)
    sheetcheck = json.loads((OUT / 'spreadsheet-check.json').read_text())
    assert sheetcheck['source_sha256'] == sha(OUT / 'quote-data.json')
    assert sheetcheck['builder_sha256'] == sha(ROOT / 'rev-f/assembly/quote_bom.mjs')
    reports = {}
    for vendor in ['jlc', 'pcbway']:
        dest = OUT / vendor
        prefix = 'Pager-F-' + vendor.upper()
        board = data['variants'][vendor]
        assert sha(ROOT / board['native_board']) == board['native_board_sha256']
        xlsx = dest / (prefix + '-BOM-QUOTE-ONLY.xlsx')
        cells = read_xlsx(xlsx)
        actual_refs = set()
        for i, p in enumerate(parts):
            row = i + (2 if vendor == 'jlc' else 7)
            refs = cells[f'B{row}'].split(',')
            qtycol, mpncol, makercol = ('F', 'E', 'G') if vendor == 'jlc' else ('C', 'E', 'D')
            assert set(refs) == set(p['designators'])
            assert not (actual_refs & set(refs)), ('duplicate ref', refs)
            actual_refs.update(refs)
            assert int(cells[f'{qtycol}{row}']) == len(refs)
            assert cells[f'{mpncol}{row}'] == p['mpn']
            assert cells[f'{makercol}{row}'] == p['manufacturer']
            if vendor == 'jlc':
                assert cells[f'D{row}'] == data['parts'][i]['quote_jlc_code']
                assert cells[f'D{row}'].startswith('C')
        assert actual_refs == expected_refs
        cpl = dest / (prefix + '-CPL-QUOTE-ONLY.csv')
        with cpl.open(newline='') as f:
            positions = list(csv.DictReader(f))
        assert len(positions) == 105
        assert {p['Designator'] for p in positions} == expected_refs
        expected_positions = {r[0]: r[1:] for r in board['positions']}
        for p in positions:
            actual = [float(p[k]) for k in ['Mid X', 'Mid Y', 'Rotation']] + [p['Layer']]
            assert actual == expected_positions[p['Designator']]
        archive = ROOT / board['Gerber_archive']
        assert sha(archive) == board['Gerber_archive_sha256']
        with ZipFile(archive) as z:
            names = z.namelist()
            assert len(names) == 13 and sum(n.endswith('.drl') for n in names) == 2
            assert all('..' not in n and '/' not in n for n in names)
            for n in names:
                assert z.read(n) == (dest / 'CAM-QUOTE-ONLY' / n).read_bytes()
            assert not any(n.endswith(('.gbrjob', '.pdf')) for n in names)
        construction = (
            'JLC04121H-7628: nominal 1.2 mm ordering option, published finished 1.12 mm +/-10%; '
            '1 oz outer / 0.5 oz inner copper; 0.2104 mm outer dielectric; '
            'USB pair width 0.2906 mm, spacing 0.20 mm.' if vendor == 'jlc' else
            'PCBWay construction 17: nominal 1.2 mm ordering option, published finished 1.21 mm +/-10%; '
            '1 oz outer / 1 oz inner copper; 0.1855 mm outer dielectric at 70% inner copper; '
            'USB pair bottom width 0.254 mm, spacing 0.20 mm.'
        )
        notes = dest / 'QUOTE-REQUIREMENTS.txt'
        notes.write_text(
            f'WI-FI PAGER REV F / {vendor.upper()} / PRELIMINARY QUOTATION ONLY / 2026-12-04\n'
            'NOT RELEASED FOR MANUFACTURE. No production authorization.\n\n'
            'Quote FIVE fabricated boards and FIVE fully assembled boards, not one assembled board.\n'
            'Turnkey exact-MPN procurement: 49 BOM line items, 105 top-side placements per board, '
            '525 total placements. BOM quantities are PER BOARD. Include attrition separately.\n'
            'Identify any unavailable part explicitly. Do not silently omit or substitute parts.\n\n'
            'PCB: 4 layers, FR-4, 87 x 50 mm nominal outline extents (stepped antenna edge), '
            'green soldermask, white silkscreen, ENIG. Panel/tooling may be added by factory.\n'
            + construction + '\n'
            'This construction and the 90 ohm differential USB target require factory confirmation. '
            'Quote impedance control/coupon and state offered tolerance. Factory approval of '
            'finished thickness, material, etch and mask model remains open.\n'
            'Critical antenna edge x=6.55 mm: request +/-0.10 mm routing tolerance. '
            'Nominal MCU copper-to-edge distance is 0.35 mm. Include tooling/precision-routing cost.\n'
            'U10: exact TPS22950YBHR, six-ball 0.4 mm pitch, 0.20 mm NSMD lands. '
            'TPS22950C is not an approved substitute. Confirm ENIG, X-ray, stencil and assembly process. '
            'TI 0.075 mm stencil is a review reference, not an accepted final stencil instruction.\n'
            'Review U2/U3 exposed-pad thermal via paste/tenting/plugging process and related costs.\n\n'
            'CPL uses native KiCad X-right / Y-up millimetres, top side and native rotation. '
            'Centroid, pin 1, diode polarity and connector orientation require factory review.\n'
            'M1 motor is DNP for PCBA, no reflow: spring-contact motor is installed with the enclosure. '
            'LCD, protected battery, NTC/harness, plastics, screws and final device assembly are excluded '
            'from this PCBA quote and must be budgeted separately for FIVE COMPLETE PAGERS.\n'
            'Quote setup/stencil, PCB, all parts, assembly, X-ray, inspection, shipping to Israel, '
            'lead time and tax treatment separately. Identify any other excluded work.\n'
            'Programming and functional device testing are not included in this preliminary upload.\n\n'
            'Engineering status: connected candidate boards pass native DRC; final compact layout, '
            'power/current/thermal review, complete enclosure fit and physical acceptance remain open. '
            'Raw KiCad generic .gbrjob metadata is intentionally excluded because it does not '
            'represent this supplier construction.\n'
        )
        # PCBWay's upload page explicitly requests the impedance requirements
        # inside the fabrication archive. Preserve the original 13-file CAM
        # archive and create a distinct upload wrapper with those notes.
        if vendor == 'pcbway':
            wrapper = dest / (prefix + '-FABRICATION-QUOTE-ONLY.zip')
            with ZipFile(archive) as source, ZipFile(wrapper, 'w', ZIP_DEFLATED) as target:
                for n in source.namelist():
                    target.writestr(n, source.read(n))
                target.write(notes, notes.name)
            with ZipFile(wrapper) as target, ZipFile(archive) as source:
                assert len(target.namelist()) == 14
                for n in source.namelist():
                    assert target.read(n) == source.read(n)
                assert target.read(notes.name) == notes.read_bytes()
            upload_archive = wrapper
        else:
            upload_archive = archive
        uploads = [upload_archive, xlsx, cpl, notes]
        reports[vendor] = {'verified_line_items': 49, 'verified_placements_per_board': 105,
                           'verified_placements_for_five': 525, 'verified_CAM_files': 13,
                           'files': {str(p.relative_to(ROOT)): sha(p) for p in uploads},
                           'native_board_sha256': board['native_board_sha256']}
    result = {'status': 'preliminary_quote_package_readback_pass', 'release_ready': False,
              'scope': 'Upload integrity and BOM/CPL parity; not manufacturing or physical acceptance',
              'quotes_received': False, 'reports': reports,
              'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in
                              [Path(__file__), OUT/'quote-data.json', OUT/'spreadsheet-check.json']}}
    (OUT / 'package-check.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({'status': result['status'], 'vendors': list(reports),
                      'placements_per_board': 105, 'exact_JLC_catalog_codes': 49}, indent=2))


if __name__ == '__main__':
    main()
