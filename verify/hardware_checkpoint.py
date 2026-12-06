#!/usr/bin/env python3
"""Verify that saved check results still match the current design and firmware."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDA = ROOT/'rev-f/electronics'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--firmware-run', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if (EDA/'component-integration/jlc-check.json').exists():
        from component_checkpoint import build
        build(a.firmware_run,a.output)
        return
    records, evidence = {}, []
    for name in ['power', 'control', 'usb', 'display', 'component-footprints', 'placement', 'placement-geometry', 'usb-budget', 'routing']:
        path = EDA/(name+'-check.json')
        report = json.loads(path.read_text())
        hashes = report.get('input_hashes', report.get('inputs_sha256'))
        assert hashes, (name, 'missing input provenance')
        stale = [f for f, h in hashes.items() if not (ROOT/f).is_file() or digest(ROOT/f) != h]
        assert not stale, (name, 'stale evidence', stale)
        if name == 'placement-geometry':
            assert report['status'] == 'placement_screen_pass', 'Unresolved placement screening findings'
        if name == 'routing':
            assert report['status'] == 'local_regulator_copper_connectivity_pass'
            assert report['DRC_violations'] == 0
        for f, h in report.get('output_hashes', {}).items():
            assert digest(ROOT/f) == h, (name, 'output changed', f)
        records[name] = {'status': report['status'], 'inputs_current': True,
                         'faults_detected': len(report.get('fault_injections_detected', []))}
        evidence.append(path)
    assembly = ROOT/'rev-f/assembly'
    bom = json.loads((assembly/'bom-draft.json').read_text())
    bom_check = json.loads((assembly/'bom-check.json').read_text())
    assert bom['release_ready'] is False and bom_check['release_ready'] is False
    assert bom_check['status'] == 'inventory_parity_pass_part_selection_and_quotes_incomplete'
    for name, report in [('bom', bom), ('bom-check', bom_check)]:
        assert report['input_hashes'], (name, 'missing provenance')
        for f, h in report['input_hashes'].items():
            assert digest(ROOT/f) == h, (name, 'stale input', f)
    records['BOM'] = {'status': bom_check['status'], 'inputs_current': True,
        'fabricated_pcbs': bom['order']['fabricated_pcbs'], 'assembled_pcbs': bom['order']['assembled_pcbs'],
        **bom['counts'], 'faults_detected': len(bom_check['fault_injections_detected']),
        'accepted_supplier_quotes': 0, 'confirmed_delivered_total_usd': None}
    evidence += [assembly/'bom-draft.json', assembly/'bom-check.json', assembly/'BOM-DRAFT.md']
    capacitor_path = assembly/'capacitor-screen.json'
    if capacitor_path.exists():
        capacitor = json.loads(capacitor_path.read_text())
        assert capacitor['status'] == 'conditional_component_screen_pass_not_applied_to_CAD'
        assert capacitor['release_ready'] is False
        for f, h in capacitor['input_hashes'].items():
            assert digest(ROOT/f) == h, ('Capacitor candidate screening', 'stale', f)
        records['capacitor-candidates'] = {
            'status': capacitor['status'], 'inputs_current': True,
            'capacitor_count': capacitor['capacitor_count'], 'screened_count': capacitor['screened_count'],
            'unresolved': capacitor['unresolved'],
            'proposed_value_changes': [r['ref'] for r in capacitor['proposed_value_changes']],
            'faults_detected': len(capacitor['fault_injections_detected']),
            'applied_to_CAD': False, 'supplier_accepted': False, 'physical_validation': False}
        evidence += [capacitor_path, assembly/'capacitor-candidates.json', assembly/'CAPACITOR-SCREEN.md']
    resistor_path = assembly/'resistor-screen.json'
    if resistor_path.exists():
        resistor = json.loads(resistor_path.read_text())
        assert resistor['status'] == 'resistor_screen_complete_regulator_and_procurement_resolution_required'
        assert resistor['release_ready'] is False and resistor['applied_to_CAD'] is False
        for f, h in resistor['input_hashes'].items():
            assert digest(ROOT/f) == h, ('Resistor candidate screening', 'stale', f)
        records['resistor-candidates'] = {
            'status': resistor['status'], 'inputs_current': True,
            'references_checked': resistor['references_checked'], 'exact_MPN_groups': resistor['exact_MPN_groups'],
            'faults_detected': len(resistor['fault_injections_detected']),
            'backlight_3p2V_characterization_assumption_met': resistor['calculations']['backlight_3p2V_characterization_assumption_met'],
            'applied_to_CAD': False, 'supplier_accepted': False, 'physical_validation': False}
        evidence += [resistor_path, assembly/'resistor-candidates.json']
    placement = json.loads((EDA/'placement-check.json').read_text())
    assert digest(EDA/placement['board']) == placement['board_sha256']
    assert not placement['unmodeled_footprint_pads']
    assert {v['ref'] for v in placement['omitted_components']} == {'J90', 'J91'}
    for part in placement['placements']:
        lib, name = part['footprint'].split(':')
        folder = EDA/'footprints' if lib == 'Pager' else ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/footprints'
        assert digest(folder/(lib+'.pretty')/(name+'.kicad_mod')) == part['footprint_sha256'], (part['ref'], 'footprint changed after placement')
    routing = json.loads((EDA/'routing-build.json').read_text())
    assert digest(EDA/routing['board']) == routing['board_sha256']
    assert all(digest(ROOT/f) == h for f, h in routing['input_hashes'].items()), 'Routing generator inputs changed'
    drc = json.loads((EDA/'routing-drc.json').read_text())
    records['PCB'] = {'status': 'partially_routed_draft_not_released', 'components': placement['components'],
        'functionally_placed': placement['functionally_placed_components'],
        'staged': placement['staged_components'], 'net_assignments_checked': placement['physical_net_assignments_checked'],
        'track_segments': routing['track_segments'], 'added_vias': routing['added_vias'],
        'DRC_violations': len(drc['violations']), 'DRC_categories': dict(Counter(v['type'] for v in drc['violations'])),
        'unconnected_items': len(drc['unconnected_items'])}
    candidate_path=EDA/'route-candidate-check.json'
    if candidate_path.exists():
        candidate=json.loads(candidate_path.read_text())
        assert candidate['status'].startswith('candidate_native_checks_pass_')
        assert candidate['DRC_violations']==0 and candidate['release_ready'] is False
        assert candidate['pad_parity'] and candidate['protected_copper']['preserved']
        for category in ['input_hashes','output_hashes']:
            for f,h in candidate[category].items():
                assert digest(ROOT/f)==h,('PCB candidate',category,'stale',f)
        records['PCB-routing-candidate']={k:candidate[k] for k in [
            'status','DRC_violations','DRC_unconnected_items','native_nets_checked',
            'open_nets','open_non_USB_nets','track_segments_by_layer','vias','protected_copper']}
        records['PCB-routing-candidate']['faults_detected']=len(candidate['fault_injections_detected'])
        records['PCB-routing-candidate']['current_and_independently_checked']=True
        records['PCB-routing-candidate']['power_signal_integrity_and_physical_acceptance']=False
        width_path=EDA/'route-width-review.json'
        width_review=json.loads(width_path.read_text())
        for f,h in width_review['input_hashes'].items():
            assert digest(ROOT/f)==h,('Supply route review','stale',f)
        records['PCB-routing-candidate']['supply_width_review_status']=width_review['status']
        records['PCB-routing-candidate']['supply_segments_flagged_for_review']=len(width_review['flagged_segments'])
        artwork_path=EDA/'route-candidate-artwork.json'
        artwork=json.loads(artwork_path.read_text())
        assert artwork['visual_review']['four_layers_inspected']
        for f,h in artwork['hashes'].items():
            assert digest(ROOT/f)==h,('Candidate artwork','stale',f)
        evidence += [candidate_path,EDA/'Pager-F-route-candidate.kicad_pcb',
                     EDA/'routing-work/import-check.json',EDA/'routing-work/candidate-drc.json',
                     EDA/'stackup-evidence.json',width_path,artwork_path]
    power_route_path = EDA/'power-route-check.json'
    if power_route_path.exists():
        power_route = json.loads(power_route_path.read_text())
        assert power_route['status'] == 'power_width_candidate_native_pass'
        assert power_route['DRC_violations'] == 0 and power_route['release_ready'] is False
        assert power_route['pad_parity'] and power_route['all_source_copper_preserved']['preserved']
        for category in ['input_hashes', 'output_hashes']:
            for f, h in power_route[category].items():
                assert digest(ROOT/f) == h, ('Power route candidate', category, 'stale', f)
        artwork_path = EDA/'power-route-artwork.json'
        artwork = json.loads(artwork_path.read_text())
        assert artwork['visual_review']['four_layers_inspected']
        for f, h in artwork['hashes'].items():
            assert digest(ROOT/f) == h, ('Power route artwork', 'stale', f)
        records['PCB-power-candidate'] = {k: power_route[k] for k in [
            'status', 'DRC_violations', 'DRC_unconnected_items', 'native_nets_checked',
            'open_nets', 'all_source_copper_preserved', 'track_segments_by_layer']}
        records['PCB-power-candidate']['remaining_long_narrow_segments'] = len(power_route['remaining_long_narrow_segments'])
        records['PCB-power-candidate']['power_signal_integrity_and_physical_acceptance'] = False
        records['PCB-power-candidate']['current_and_independently_checked'] = True
        evidence += [power_route_path, EDA/'Pager-F-power-candidate.kicad_pcb',
                     EDA/'routing-work/power/build.json', EDA/'routing-work/power/drc.json', artwork_path]
    usb_work = EDA/'routing-work/usb'
    complete_work = usb_work/'full/complete'
    if (complete_work/'jlc-check.json').exists():
        current_boards = {}
        for vendor in ['jlc', 'pcbway']:
            manifests = [usb_work/'input.json', usb_work/(vendor+'-plan.json'), usb_work/(vendor+'-build.json'),
                usb_work/(vendor+'-check.json'), usb_work/'full/input-check.json',
                usb_work/'full'/(vendor+'-import.json'), usb_work/'full'/(vendor+'-check.json'),
                complete_work/(vendor+'-build.json'), complete_work/(vendor+'-check.json'),
                complete_work/(vendor+'-supply-review.json')]
            for path in manifests:
                manifest = json.loads(path.read_text())
                for category in ['input_hashes', 'output_hashes']:
                    for f, h in manifest.get(category, {}).items():
                        assert digest(ROOT/f) == h, ('USB-first complete candidate', path.name, 'stale', f)
            complete = json.loads((complete_work/(vendor+'-check.json')).read_text())
            assert complete['status'] == 'full_native_connectivity_and_DRC_pass_review_pending'
            assert complete['DRC_violations'] == complete['DRC_unconnected_items'] == 0
            assert not complete['open_nets'] and not complete['USB_reference_misses']
            assert complete['pad_parity'] and complete['fixed_USB_and_regulator_copper']['preserved']
            artwork_path = complete_work/(vendor+'-artwork.json')
            artwork = json.loads(artwork_path.read_text())
            assert artwork['visual_review']['four_layers_inspected']
            for f, h in artwork['hashes'].items(): assert digest(ROOT/f) == h, ('Complete artwork stale', f)
            supply = json.loads((complete_work/(vendor+'-supply-review.json')).read_text())
            current_boards[vendor] = {k: complete[k] for k in ['status', 'DRC_violations', 'DRC_unconnected_items',
                'native_nets_checked', 'track_segments_by_layer', 'vias', 'USB_vias', 'USB_lengths', 'USB_reference_samples']}
            current_boards[vendor].update(supply_segments_flagged_for_review=len(supply['flagged_segments']),
                power_SI_factory_and_physical_acceptance=False, current_and_independently_checked=True)
            evidence += manifests+[artwork_path, EDA/('Pager-F-complete-'+vendor+'-candidate.kicad_pcb')]
        records['PCB-current-connected-candidates'] = current_boards
    for name in ['layout', 'enclosure']:
        path = ROOT/'rev-f/mechanical'/(name+'-check.json')
        report = json.loads(path.read_text())
        assert 'pass' in report['status'] and report['release_ready'] is False
        for category in ['input_hashes', 'output_hashes']:
            for f, h in report.get(category, {}).items():
                assert digest(ROOT/f) == h, (name, category, 'stale', f)
        records['mechanical-'+name] = {'status': report['status'], 'inputs_current': True,
                                      'physical_fit_qualified': False}
        evidence.append(path)
        evidence.extend(ROOT/f for f in report.get('output_hashes', {}))
    run = a.firmware_run.resolve()
    build = json.loads((run/'report.json').read_text())
    assert build['status'] == 'pass' and build['source_unchanged']
    code = {f: h for f, h in build['source_hashes_after'].items() if not f.endswith('.md')}
    assert all(digest(ROOT/f) == h for f, h in code.items()), 'Firmware code changed since target build'
    for f, info in build['artifacts'].items():
        assert digest(run/f) == info['sha256'], f
    assert json.loads((run/'image-validation.json').read_text())['status'] == 'pass'
    host = json.loads((run/'host-clock-check.json').read_text())
    assert host['status'] == 'pass'
    assert all(digest(ROOT/f) == h for f, h in host['source_hashes'].items())
    for name in ['host-power-check', 'host-off-check', 'host-sleep-check', 'host-key-check']:
        path = run/(name+'.json')
        check = json.loads(path.read_text())
        assert check['status'] == 'pass'
        assert all(digest(ROOT/f) == h for f, h in check['source_hashes'].items()), (name, 'stale firmware evidence')
        evidence.append(path)
    records['firmware'] = {'status': 'build_image_host_clock_USB_policy_off_control_and_LCD_sleep_pass', 'current_code_and_binary': True,
                          'application_bytes': build['artifacts']['firmware.bin']['bytes'], 'hardware_run': False}
    evidence += [EDA/placement['board'], EDA/'placement-drc.json', EDA/'placement-review.pdf', EDA/'Pager-F.pdf',
                 EDA/routing['board'], EDA/'routing-build.json', EDA/'routing-drc.json', EDA/'routing-review.pdf',
                 EDA/'routing-review.png', EDA/'ground-plane-review.pdf', EDA/'ground-plane-review.png',
                 EDA/'fabrication.json', ROOT/'verify/geometry-requirements.txt',
                 ROOT/'rev-f/mechanical/layout-section.png', ROOT/'rev-f/mechanical/shell-preview.png',
                 run/'report.json', run/'image-validation.json', run/'host-clock-check.json', Path(__file__)]
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'status': 'evidence_current_release_incomplete',
        'release_ready': False, 'checks': records,
        'scope': 'Evidence freshness, dimensions, saved copper connectivity and draft meshes; remaining PCB connections and physical-system acceptance are explicit open items',
        'evidence_hashes': {str(path.relative_to(ROOT)): digest(path) for path in evidence}}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'checks': records}, indent=2))

if __name__ == '__main__':
    main()
