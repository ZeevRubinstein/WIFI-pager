#!/usr/bin/env python3
"""Build a complete draft purchasing inventory from the verified native netlist.

No vendor upload files are emitted while part numbers and qualification remain
open. Stock observations never become an assertion of factory acceptance.
"""
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
OUT = ROOT / 'rev-f/assembly'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def natural(value):
    return [int(s) if s.isdigit() else s for s in re.split(r'(\d+)', value)]


def requirements(ref, value, footprint, mpn):
    if ref.startswith('R'):
        return {'kind': 'resistor', 'nominal': value,
                'initial_tolerance_percent_max': 0.1 if ref == 'R80' else 1,
                'open': 'Exact MPN, rated power/voltage, TCR and total error across the operating range; initial tolerance alone is not the full analysis envelope'}
    if ref.startswith('C'):
        return {'kind': 'capacitor', 'nominal': value,
                'dielectric_target': 'C0G/NP0' if value == '3.9p' else 'X7R',
                'open': 'Exact MPN, voltage/tolerance, DC-bias and temperature/aging capacitance, leakage and circuit-specific minimum effective capacitance'}
    return {'kind': 'discrete_semiconductor', 'nominal': value,
            'open': 'Exact manufacturer/MPN, footprint, polarity, current, reverse voltage, leakage and thermal review'}


def main():
    selected = json.loads((OUT / 'selected-parts.json').read_text())
    passives = json.loads((OUT / 'passive-selections.json').read_text())
    for part in passives['parts']:
        selected['manufacturers'][part['mpn']] = part['manufacturer']
    observations = json.loads((OUT / 'procurement-evidence.json').read_text())
    completion = json.loads((OUT / 'completion-items.json').read_text())
    proof = json.loads((EDA / 'display-check.json').read_text())
    # Use a verified export only; do not silently reuse a stale netlist after CAD edits.
    for name, expected in proof['input_hashes'].items():
        assert digest(ROOT / name) == expected, ('stale native schematic evidence', name)
    root = ET.parse(EDA / 'display-integrated.net.xml').getroot()
    groups, excluded, seen = {}, [], set()
    observed = {o['mpn']: o for o in observations['observations']}
    assert len(observed) == len(observations['observations']), 'Duplicate catalog observation'
    for component in root.findall('./components/comp'):
        ref = component.get('ref')
        assert ref.upper() not in seen, ('duplicate/case-conflicting reference', ref)
        seen.add(ref.upper())
        props = {p.get('name'): p.get('value') for p in component.findall('property')}
        value, footprint = component.findtext('value'), component.findtext('footprint')
        mpn = props.get('MPN') or None
        if 'exclude_from_board' in props:
            assert ref in selected['schematic_only_references']
            excluded.append({'ref': ref, 'reason': 'schematic interface, no physical component'})
            continue
        if ref in selected['copper_only_references']:
            assert mpn == 'PCB copper test pad' and footprint.startswith('TestPoint:')
            excluded.append({'ref': ref, 'reason': 'fabricated copper test pad, no purchased component'})
            continue
        assert footprint, ('missing footprint', ref)
        scope = 'final_installation' if 'dnp' in props else 'pcba'
        assert (scope == 'final_installation') == (ref == 'M1'), ('unreviewed DNP', ref)
        pending = not mpn or mpn.startswith('PENDING:')
        spec = requirements(ref, value, footprint, mpn) if pending else None
        # Identical exact parts group even if their displayed roles differ (the six keys).
        # Unselected parts group only when package, value and requirements agree.
        key = (scope, footprint, json.dumps(spec, sort_keys=True) if pending else mpn)
        if key not in groups:
            if not pending:
                assert mpn in selected['manufacturers'], ('manufacturer not reviewed', ref, mpn)
            groups[key] = {
                'scope': scope, 'designators': [], 'values': [], 'footprint': footprint,
                'manufacturer': None if pending else selected['manufacturers'][mpn],
                'mpn': None if pending else mpn, 'selection_requirements': spec,
                'selection_status': 'exact_MPN_missing' if pending else 'specified_in_schematic_qualification_open',
                'jlcpcb': observed.get(mpn, {'status': 'current_catalog_and_stock_check_pending'}),
                'pcbway': {'status': 'exact_procurement_and_assembly_acceptance_pending'},
                'assembly_notes': [],
            }
        row = groups[key]
        row['designators'].append(ref)
        if value not in row['values']:
            row['values'].append(value)
        if ref in selected['assembly_notes']:
            row['assembly_notes'].append(ref + ': ' + selected['assembly_notes'][ref])
    rows = sorted(groups.values(), key=lambda row: (row['scope'], natural(min(row['designators'], key=natural))))
    for index, row in enumerate(rows, 1):
        row['id'] = f'PART-{index:03d}'
        row['designators'].sort(key=natural)
        row['quantity_per_pager'] = len(row['designators'])
        row['quantity_for_five'] = 5 * row['quantity_per_pager']
    for item in completion['items']:
        item['quantity_for_five'] = 5 * item['quantity_per_pager']
    physical = sum(len(row['designators']) for row in rows)
    pcba = [row for row in rows if row['scope'] == 'pcba']
    unresolved = [row for row in pcba if not row['mpn']]
    inputs = [Path(__file__), EDA / 'display-integrated.net.xml', EDA / 'display-check.json',
              OUT / 'selected-parts.json', OUT / 'passive-selections.json', OUT / 'procurement-evidence.json', OUT / 'completion-items.json']
    result = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'status': 'draft_inventory_selection_and_quotes_incomplete', 'release_ready': False,
        'order': {'fabricated_pcbs': 5, 'assembled_pcbs': 5, 'complete_pagers': 5,
                  'destination_country': 'Israel', 'target_delivered_usd': 200, 'target_is_flexible': True,
                  'confirmed_delivered_total_usd': None},
        'counts': {'schematic_components': len(seen), 'purchased_pcb_associated_parts_per_pager': physical,
                   'pcba_placements_per_board': sum(row['quantity_per_pager'] for row in pcba),
                   'pcba_placements_for_five': sum(row['quantity_for_five'] for row in pcba),
                   'pcba_line_items': len(pcba), 'unselected_pcba_line_items': len(unresolved),
                   'unselected_pcba_placements': sum(row['quantity_per_pager'] for row in unresolved)},
        'parts': rows, 'passive_selections': passives, 'excluded_from_purchasing': excluded,
        'mechanical_board_features': selected['mechanical_board_references'],
        'completion': completion, 'procurement_observations': observations,
        'remaining': ['Resolve all missing exact MPNs and qualify effective values/ratings',
                      'Reconcile approved MPNs with native CAD and both vendor sourcing paths',
                      'Complete PCB routing/CAM, component placement files and assembly drawings',
                      'Finish the off-board parts, enclosure, assembly and acceptance procedure',
                      'Obtain complete matched five-PCBA quotes and all-in delivery totals'],
        'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in inputs},
    }
    (OUT / 'bom-draft.json').write_text(json.dumps(result, indent=2) + '\n')
    lines = ['# Rev F purchasing inventory', '', '**Draft: exact part selections and both supplier quotes remain incomplete.**', '',
             'Scope: five fabricated PCBs, five assembled PCBs and five complete pagers delivered to Israel. '
             'The flexible $200 target is not a priced quote. Unknown costs have not been replaced with zero.', '',
             f"The native schematic contains {len(seen)} entries: {result['counts']['pcba_placements_per_board']} factory-fitted components, "
             'one case-installed motor, six copper test pads and two schematic-only interfaces. '
             'Three mounting holes are PCB features. Neither the test pads nor the holes are purchased parts.', '',
             f"**{len(unresolved)} line items / {result['counts']['unselected_pcba_placements']} factory placements still need exact MPNs.** "
             'Resistor TCR and total tolerance, capacitor effective capacitance and the motor diode remain part of selection.', '',
             '## PCB-associated parts', '', '| Scope | Designators | Per pager | Five pagers | MPN | Manufacturer | Value / role |',
             '|---|---|---:|---:|---|---|---|']
    for row in rows:
        lines.append('| ' + ' | '.join([row['scope'], ', '.join(row['designators']), str(row['quantity_per_pager']),
                     str(row['quantity_for_five']), row['mpn'] or '**UNSELECTED**', row['manufacturer'] or 'Pending',
                     ', '.join(row['values'])]) + ' |')
    lines += ['', 'The [machine-readable manifest](bom-draft.json) preserves footprints, selection requirements, catalog evidence '
              'and special assembly notes. M1 is purchased once per pager but excluded from PCBA reflow. J1/J2 are PCB connectors; '
              'they do not include a battery, probe or mating harness.', '', '## Complete-device additions', '',
              '| Item | Per pager | Five pagers | Status / remaining work |', '|---|---:|---:|---|']
    for item in completion['items']:
        lines.append(f"| {item['description']} | {item['quantity_per_pager']} | {item['quantity_for_five']} | {item['status']}: {item['open']} |")
    lines += ['', '## Current JLCPCB observations', '',
              'These are catalog observations on 3–4 December 2026; the JSON records each date. Displayed prices have an unconfirmed quantity tier '
              'and exclude production fees, attrition, freight and tax. No stock is reserved. PCBWay exact procurement is still pending.', '',
              '| Exact part | JLC code | Observed stock | Displayed USD | Assembly class |', '|---|---|---:|---:|---|']
    for item in observations['observations']:
        stock = str(item.get('stock')) if item.get('stock') is not None else 'Not confirmed'
        price = f"${item.get('display_price_usd'):.4f}" if item.get('display_price_usd') is not None else 'Not confirmed'
        lines.append(f"| [{item['mpn']}]({item['url']}) | {item['part_code']} | {stock} | {price} | {item.get('assembly', 'Quote confirmation pending')} |")
    lines += ['', 'TPS22950YBHR is now confirmed in the catalog; its direct page supersedes the earlier search-only no-match result. '
              'It requires Standard assembly and X-ray inspection. Catalog presence is not stock or order acceptance.', '',
              '## Assembly and quoting scope', '']
    lines += [f'- {operation}' for operation in completion['operations']]
    lines += ['', 'Validation equipment is unpriced and separate from the five-pager target. '
              'The exact kit and the owner’s assembly capabilities remain to be settled.', '',
              'Regenerate with `python3 rev-f/tools/build_bom.py`; verify against the saved native board with '
              '`python3 verify/with_tools.py pcb-python rev-f/tools/check_bom.py`. These files are an engineering inventory, not an upload-ready factory BOM.', '']
    (OUT / 'BOM-DRAFT.md').write_text('\n'.join(lines))
    print(json.dumps(result['counts'], indent=2))


if __name__ == '__main__':
    main()
