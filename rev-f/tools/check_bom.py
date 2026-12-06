#!/usr/bin/env python3
"""Compare the purchasing inventory with the saved native PCB and order scope."""
import copy
import hashlib
import json
from pathlib import Path

import pcbnew as pcb

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
ASSEMBLY = ROOT / 'rev-f/assembly'
BOARD = EDA / 'Pager-F-components-jlc-candidate.kicad_pcb'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(manifest, board):
    order = manifest['order']
    assert order['fabricated_pcbs'] == order['assembled_pcbs'] == order['complete_pagers'] == 5, 'Quote must include five fabricated AND five assembled PCBs'
    assert order['destination_country'] == 'Israel'
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    copper = {'TP1', 'TP2', 'TP3', 'TP4', 'TP5', 'TP6'}
    holes = {'H1', 'H2', 'H3'}
    assert set(manifest['mechanical_board_features']) == holes
    assert {x['ref'] for x in manifest['excluded_from_purchasing']} == copper | {'J90', 'J91'}
    assert len(manifest['excluded_from_purchasing']) == 8
    expected = set(fps) - copper - holes
    actual, pcba_refs, final_refs, unresolved = set(), set(), set(), set()
    for row in manifest['parts']:
        refs = row['designators']
        assert refs and len(refs) == len(set(refs)), 'Empty or duplicated designators in a line item'
        assert not actual.intersection(refs), 'Reference appears in multiple purchasing rows'
        actual.update(refs)
        assert row['scope'] in ('pcba', 'final_installation')
        assert row['quantity_per_pager'] == len(refs) and row['quantity_for_five'] == 5 * len(refs), 'Purchasing quantity differs from physical placements'
        native_values = set()
        for ref in refs:
            assert ref in expected, ('Non-purchased PCB feature put in purchasing BOM', ref)
            footprint = fps[ref]
            is_dnp = bool(footprint.GetAttributes() & pcb.FP_DNP)
            assert (row['scope'] == 'final_installation') == is_dnp, ('DNP motor must not enter PCBA reflow', ref)
            (pcba_refs if row['scope'] == 'pcba' else final_refs).add(ref)
            ident = footprint.GetFPID()
            library_id = str(ident.GetLibNickname()) + ':' + str(ident.GetLibItemName())
            assert row['footprint'] == library_id, ('BOM footprint differs from native PCB', ref)
            native_mpn = footprint.GetFieldByName('MPN').GetText()
            if row['mpn'] is None:
                assert native_mpn.startswith('PENDING:') and row['selection_requirements'], ('Unexplained missing MPN', ref)
                unresolved.add(ref)
            else:
                assert row['mpn'] == native_mpn, ('MPN differs from native PCB', ref)
                assert row['manufacturer'], ('Missing manufacturer', ref)
                if row['jlcpcb'].get('catalog_present'):
                    assert row['jlcpcb']['mpn'] == row['mpn'], ('Catalog code belongs to another part', ref)
            native_values.add(footprint.GetValue())
        assert set(row['values']) == native_values, ('Values/roles differ from native PCB', refs)
    assert actual == expected, ('Purchasing inventory does not cover physical parts', sorted(expected - actual), sorted(actual - expected))
    assert final_refs == {'M1'}, 'Unexpected final-installation scope'
    for selection in manifest['passive_selections']['parts']:
        for ref in selection['designators']:
            assert ref in actual, ('Selected passive absent from PCB', ref)
            row = next(r for r in manifest['parts'] if ref in r['designators'])
            assert row['mpn'] == selection['mpn'] and row['footprint'] == selection['footprint']
            assert row['values'] == [selection['value']]
    assert all(not p.GetLayerSet().Contains(pcb.F_Paste) for p in fps['M1'].Pads()), 'Motor must not receive reflow paste'
    assert all(fps[ref].GetAttributes() & pcb.FP_EXCLUDE_FROM_BOM for ref in holes | copper), 'Copper/holes should be excluded from native BOM'
    counts = manifest['counts']
    assert counts['pcba_placements_per_board'] == len(pcba_refs)
    assert counts['pcba_placements_for_five'] == 5 * len(pcba_refs)
    assert counts['unselected_pcba_placements'] == len(unresolved)
    assert counts['purchased_pcb_associated_parts_per_pager'] == len(expected)
    additions = {item['id']: item for item in manifest['completion']['items']}
    assert len(additions) == len(manifest['completion']['items']) and 'M1' not in additions, 'Motor counted twice'
    for required in ['LCD1', 'BAT1', 'BAT-HARNESS', 'NTC1', 'NTC-HARNESS', 'CASE-FRONT', 'CASE-REAR', 'KEYCAPS', 'CASE-SCREWS', 'LCD-RETENTION', 'BAT-RETENTION', 'NTC-ATTACHMENT', 'MOTOR-RETENTION']:
        assert required in additions, ('Complete-pager item omitted', required)
    for item in additions.values():
        assert item['quantity_per_pager'] > 0 and item['quantity_for_five'] == 5 * item['quantity_per_pager']
        if item.get('artifact'):
            assert (ROOT / item['artifact']).is_file(), ('Missing claimed artifact', item['id'])
    assert additions['LCD1']['quantity_for_five'] == additions['BAT1']['quantity_for_five'] == 5
    assert additions['KEYCAPS']['quantity_for_five'] == 20
    return {'native_footprints_checked': len(fps), 'pcba_placements_per_board': len(pcba_refs),
            'pcba_placements_for_five': 5 * len(pcba_refs), 'final_installation_refs': sorted(final_refs),
            'unselected_pcba_placements': len(unresolved), 'complete_device_addition_rows': len(additions)}


def main():
    path = ASSEMBLY / 'bom-draft.json'
    manifest = json.loads(path.read_text())
    for name, expected in manifest['input_hashes'].items():
        assert digest(ROOT / name) == expected, ('stale BOM input', name)
    board = pcb.LoadBoard(str(BOARD))
    results = validate(manifest, board)
    faults = []
    def fault(label, edit, expected):
        broken = copy.deepcopy(manifest)
        edit(broken)
        try:
            validate(broken, board)
        except AssertionError as error:
            assert expected in str(error), (label, 'unexpected rejection', str(error))
            faults.append({'fault': label, 'detected': str(error)})
            return
        raise AssertionError(('fault not detected', label))
    fault('Five fabricated boards but only one assembled', lambda d: d['order'].update(assembled_pcbs=1), 'five fabricated AND five assembled')
    def motor_in_reflow(d):
        next(row for row in d['parts'] if 'M1' in row['designators'])['scope'] = 'pcba'
    fault('Spring-contact motor included in factory reflow', motor_in_reflow, 'DNP motor')
    def omit_part(d):
        d['parts'] = [row for row in d['parts'] if 'C20' not in row['designators']]
    fault('Charger input capacitor omitted from purchasing', omit_part, 'does not cover physical parts')
    report = {'status': 'inventory_parity_pass_part_selection_and_quotes_incomplete', 'release_ready': False,
              'scope': __doc__.strip(), 'results': results, 'fault_injections_detected': faults,
              'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [path, BOARD, Path(__file__)]},
              'limitations': [str(manifest['counts']['unselected_pcba_line_items']) + ' line items still lack exact part numbers; ratings and effective values remain open',
                              'Catalog entries and page stock are not reservations or accepted assembly quotes',
                              'Off-board materials, final assembly and test equipment remain partly unspecified and unpriced']}
    (ASSEMBLY / 'bom-check.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'status': report['status'], 'results': results, 'fault_injections_detected': faults}, indent=2))


if __name__ == '__main__':
    main()
