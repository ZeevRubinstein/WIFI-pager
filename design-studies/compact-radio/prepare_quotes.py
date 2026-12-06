#!/usr/bin/env python3
"""Export versioned compact quotation data; preserve checked boards/old uploads."""
import copy
import csv
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / 'quotes/2026-12-04-direct'
sys.path.insert(0, str(ROOT / 'rev-f/tools'))
from sexpr import parse, child, children


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def properties(fp):
    return {p[1]: p[2] for p in children(fp, 'property')}


def validate_component(part, props, footprint):
    assert props['MPN'] == part['mpn'], ('MPN', part['designators'])
    assert props['Value'] in part['values'], ('value', part['designators'])
    assert footprint == part['footprint'], ('footprint', part['designators'])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    old = ROOT / 'rev-f/assembly/quotes/2026-12-04-preliminary'
    base = old / 'quote-data.json'
    netpath = HERE / 'electronics/integrated.net.xml'
    checkpoint = ROOT / 'verify/runs/2026-12-04-compact-supply/report.json'
    proof = json.loads(checkpoint.read_text())
    for rel, h in proof['evidence_hashes'].items():
        assert sha(ROOT / rel) == h, ('stale compact evidence', rel)
    preserved = {}
    for v in json.loads((old / 'package-check.json').read_text())['reports'].values():
        for rel, h in v['files'].items():
            assert sha(ROOT / rel) == h
            preserved[rel] = h
    parts = copy.deepcopy(json.loads(base.read_text())['parts'])
    u1 = next(p for p in parts if p['designators'] == ['U1'])
    u1.update(mpn='ESP32-S3-WROOM-1U-N8', values=['ESP32-S3-WROOM-1U-N8'],
              footprint='Compact:ESP32-S3-WROOM-1U_ManufacturerLand',
              quote_jlc_code='C2980297',
              quote_jlc_mapping_source='https://jlcpcb.com/partdetail/3401549-ESP32_S3_WROOM_1UN8/C2980297; exact identity and Standard Assembly checked 2026-12-04; stock not reserved',
              jlcpcb={'part_code': 'C2980297', 'status': 'catalog_identity_verified_standard_only_MSL3_Xray_required_stock_not_reserved'},
              pcbway={'status': 'exact_procurement_and_assembly_acceptance_pending'},
              assembly_notes=['U1: Exact external-antenna WROOM-1U-N8, 8 MB flash, no PSRAM. No MINI, PCB-antenna or PSRAM substitute. MSL3 and X-ray/process review; antenna fitted at final assembly.'])
    byref = {r: p for p in parts for r in p['designators']}
    assert len(parts) == 49 and len(byref) == 105
    assert sum(p['quantity_for_five'] for p in parts) == 525
    for p in parts:
        assert p['quantity_per_pager'] == len(p['designators'])
        assert p['manufacturer'] and p['quote_jlc_code'].startswith('C')
    comps = {c.attrib['ref']: c for c in ET.parse(netpath).findall('./components/comp')}
    for ref, p in byref.items():
        c = comps[ref]
        attrs = {q.attrib['name']: q.attrib.get('value', '') for q in c.findall('property')}
        validate_component(p, {'MPN': attrs['MPN'], 'Value': c.findtext('value')}, c.findtext('footprint'))
        assert 'dnp' not in attrs and 'exclude_from_board' not in attrs
    commands, variants = [], {}
    inputs = [Path(__file__), ROOT / 'rev-f/tools/sexpr.py', base, old / 'package-check.json', netpath, checkpoint, HERE / 'source-review.json']
    for vendor in ['jlc', 'pcbway']:
        board = HERE / f'electronics/Pager-Compact-direct-{vendor}.kicad_pcb'
        checkpath = HERE / f'routing/{vendor}-direct-check.json'
        check = json.loads(checkpath.read_text())
        assert check['DRC_violations'] == check['unconnected_items'] == 0 and not check['open_nets']
        for group in ['input_hashes', 'output_hashes']:
            for rel, h in check[group].items():
                assert sha(ROOT / rel) == h, ('stale native routing check', rel)
        inputs += [checkpath, board]
        original = sha(board)
        dest = OUT / vendor
        cam = dest / 'CAM-QUOTE-ONLY'
        cam.mkdir(parents=True, exist_ok=True)

        def export(label, args):
            command = [sys.executable, 'verify/with_tools.py', 'kicad', 'pcb', 'export', *args, str(board)]
            result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
            (dest / (label + '.log')).write_text(result.stdout)
            commands.append({'vendor': vendor, 'command': command, 'exit_code': result.returncode})
            assert result.returncode == 0, (label, result.stdout[-2000:])

        export('gerbers', ['gerbers', '--layers', 'F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts', '--subtract-soldermask', '--output', str(cam)])
        export('drills', ['drill', '--excellon-separate-th', '--generate-map', '--map-format', 'pdf', '--output', str(cam)])
        rawpos = dest / 'native-positions.csv'
        export('positions', ['pos', '--format', 'csv', '--units', 'mm', '--exclude-dnp', '--output', str(rawpos)])
        assembly = dest / 'NATIVE-ASSEMBLY-QUOTE-ONLY.pdf'
        export('assembly', ['pdf', '--layers', 'F.Fab,Edge.Cuts', '--mode-single', '--exclude-value', '--sketch-pads-on-fab-layers', '--crossout-DNP-footprints-on-fab-layers', '--output', str(assembly)])
        assert sha(board) == original, 'Export must not alter PCB'
        native = parse(board.read_text())
        fps = {properties(f)['Reference']: f for f in children(native, 'footprint')}
        assert len(fps) == 115
        with rawpos.open(newline='') as f:
            raw = list(csv.DictReader(f))
        found = {r['Ref']: r for r in raw}
        assert len(raw) == len(found)
        positions = []
        for ref in sorted(byref):
            p, fp, row = byref[ref], fps[ref], found[ref]
            validate_component(p, properties(fp), str(fp[1]))
            assert child(fp, 'layer')[1] == 'F.Cu' and row['Side'] == 'top'
            at = child(fp, 'at')
            x, y, rot = (float(row[k]) for k in ['PosX', 'PosY', 'Rot'])
            assert abs(x - float(at[1])) < 1e-6 and abs(y + float(at[2])) < 1e-6
            expected = float(at[3]) if len(at) > 3 else 0
            assert abs((rot - expected + 180) % 360 - 180) < 1e-6
            positions.append([ref, x, y, rot, 'top'])
        assert set(fps) - set(byref) == {'M1', 'H1', 'H2', 'H3', 'TP1', 'TP2', 'TP3', 'TP4', 'TP5', 'TP6'}
        assert 'M1' not in found
        outline = [list(map(float, child(line, name)[1:3])) for line in children(native, 'gr_line') if child(line, 'layer')[1] == 'Edge.Cuts' for name in ['start', 'end']]
        bounds = [min(p[0] for p in outline), min(p[1] for p in outline), max(p[0] for p in outline), max(p[1] for p in outline)]
        assert bounds == [2., 2., 68.5, 54.]
        suffixes = {'.gtl', '.g1', '.g2', '.gbl', '.gts', '.gbs', '.gtp', '.gbp', '.gto', '.gbo', '.gm1', '.drl'}
        files = sorted(p for p in cam.iterdir() if p.suffix in suffixes)
        assert len(files) == 13 and len([p for p in files if p.suffix == '.drl']) == 2
        assert {p.suffix for p in files} == suffixes
        archive = dest / f'Pager-Compact-{vendor.upper()}-GERBERS-QUOTE-ONLY.zip'
        with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, p.name)
        variants[vendor] = {'native_board': str(board.relative_to(ROOT)), 'native_board_sha256': original,
                            'positions': positions, 'positions_checked_against_native': len(positions),
                            'outline_bounds_mm': bounds, 'PCB_extent_mm': [66.5, 52.],
                            'Gerber_archive': str(archive.relative_to(ROOT)), 'Gerber_archive_sha256': sha(archive),
                            'assembly_drawing': str(assembly.relative_to(ROOT)), 'assembly_drawing_sha256': sha(assembly),
                            'axis_convention': 'Native KiCad absolute origin; X right, Y up; mm, top side, native rotations. Factory centroid/pin-1/polarity review required.'}
    # A wrong old-module BOM must fail the same production check used above.
    rejected = []
    for field, wrong in [('MPN', 'ESP32-S3-MINI-1-N8'), ('Value', 'ESP32-S3-MINI-1-N8'), ('footprint', 'Pager:ESP32-S3-MINI-1_ManufacturerLand')]:
        props = {'MPN': u1['mpn'], 'Value': u1['values'][0]}
        footprint = u1['footprint']
        if field == 'footprint': footprint = wrong
        else: props[field] = wrong
        try: validate_component(u1, props, footprint)
        except AssertionError: rejected.append(field)
        else: raise AssertionError(('fault not detected', field))
    result = {'status': 'compact_quote_data_exported_not_released', 'release_ready': False, 'fabricated_boards': 5, 'assembled_boards': 5,
              'parts': parts, 'variants': variants, 'unmapped_JLC_MPNs': [], 'commands': commands,
              'schematic_PCBA_refs_checked': 105, 'wrong_module_faults_rejected': rejected,
              'preserved_previous_uploads': preserved, 'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in inputs}}
    (OUT / 'quote-data.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'line_items': len(parts), 'placements_per_board': len(byref), 'vendors': list(variants), 'module_faults_rejected': rejected}))


if __name__ == '__main__':
    main()
