#!/usr/bin/env python3
"""Connector broad-phase screening and a separately identified NTC fit candidate.

This is NOT a completed harness/assembly check or a print release. Connector
rectangular envelopes deliberately cover unknown detail; an overlap means the
exact mating geometry needs review, not that a real part necessarily collides.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
R2 = HERE.parent / 'assembly-r2'
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('r2', R2 / 'build.py')
r2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r2)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    native = json.loads((HERE / 'native-connectors.json').read_text())
    for b in native['boards'].values():
        assert digest(ROOT / b['path']) == b['sha256']
    parts, hardware, springs, env, config = r2.build()
    connectors = native['boards']['jlc']['connectors']
    expected_nets = {'J1': {'1': 'VBAT', '2': 'GND'}, 'J2': {'1': 'BAT_TS', '2': 'GND'}}
    for vendor, board in native['boards'].items():
        for ref, nets in expected_nets.items():
            pads = {p['number']: p['net'] for p in board['connectors'][ref]['pads']}
            assert {p: pads[p] for p in nets} == nets

    # Drawings: PH catalog p1/p2 (SMT assembly 9.6; housing length 6.85,
    # width 5.8); SH catalog p1/p2 (assembly 6.25; housing length 5;
    # width 3 without ears or 5 with ears). Global axes follow native F.Fab.
    # PCB front is Z=11.45; components extend toward decreasing Z.
    # Full board-to-header-height boxes are intentionally conservative. The
    # precise housing lower surface, latch shape and tolerances are unresolved.
    front_x = max(max(g['start'][0], g['end'][0]) for g in connectors['J1']['graphics'] if g['layer'] == 'F.Fab')
    rear_x = min(min(g['start'][0], g['end'][0]) for g in connectors['J1']['graphics'] if g['layer'] == 'F.Fab')
    front_y = max(max(g['start'][1], g['end'][1]) for g in connectors['J2']['graphics'] if g['layer'] == 'F.Fab')
    rear_y = min(min(g['start'][1], g['end'][1]) for g in connectors['J2']['graphics'] if g['layer'] == 'F.Fab')
    assert abs((front_x - rear_x) - 7.6) < 1e-6
    assert abs((front_y - rear_y) - 4.25) < 1e-6
    j1_exit = rear_x + 9.6
    j2_exit = rear_y + 6.25
    j1_y = connectors['J1']['position'][1]
    j2_x = connectors['J2']['position'][0]
    plugs = {
        'PHR-2': {'ref': 'J1', 'bounds': [j1_exit-6.85, j1_y-2.9, r2.PCB_Z-5.5, j1_exit, j1_y+2.9, r2.PCB_Z],
                  'axis': [1, 0, 0], 'screen_travel_mm': 5.0, 'nominal_mating_depth_mm': 4.85},
        'SHR-02V-S': {'ref': 'J2', 'bounds': [j2_x-1.5, j2_exit-5, r2.PCB_Z-2.95, j2_x+1.5, j2_exit, r2.PCB_Z],
                     'axis': [0, 1, 0], 'screen_travel_mm': 3.1, 'nominal_mating_depth_mm': 3.0},
        'SHR-02V-S-B': {'ref': 'J2', 'bounds': [j2_x-2.5, j2_exit-5, r2.PCB_Z-2.95, j2_x+2.5, j2_exit, r2.PCB_Z],
                       'axis': [0, 1, 0], 'screen_travel_mm': 3.1, 'nominal_mating_depth_mm': 3.0},
    }
    obstacles = {**parts, **hardware, **springs, **env}
    tested = 0
    for name, item in plugs.items():
        a, b, c, d, e, f = item['bounds']
        solid = r2.box(a, b, c, d-a, e-b, f-c)
        hits = {}
        for step in range(round(item['screen_travel_mm'] / .05) + 1):
            travel = step * .05
            moved = solid.translate(tuple(v * travel for v in item['axis']))
            for ref, other in obstacles.items():
                # The own mating header necessarily intersects a full housing
                # envelope. PCB contact at its surface has zero volume.
                if ref == item['ref']:
                    continue
                tested += 1
                volume = (moved ^ other).volume()
                if volume > 1e-6:
                    hit = hits.setdefault(ref, {'first_travel_mm': travel, 'last_travel_mm': travel,
                                                'maximum_overlap_mm3': 0, 'at_mated_mm3': 0})
                    hit['last_travel_mm'] = travel
                    hit['maximum_overlap_mm3'] = max(hit['maximum_overlap_mm3'], volume)
                    if step == 0:
                        hit['at_mated_mm3'] = volume
        item['broad_phase_overlaps'] = hits
        item['result'] = 'EXACT_GEOMETRY_REVIEW_REQUIRED' if hits else 'NO_ENVELOPE_OVERLAP_IN_SCREEN'

    # Separate candidate: retain the real sensor on the front pouch face,
    # between the two bars, instead of the old 3x3x3 cube behind the pack.
    # Whole 103AT-2 drawing envelope includes the preformed leads: 18.5 long,
    # 3.8 wide (0.1 above the local drawing's 3.7 max), 2.4 thick. No trimming assumed.
    # 0.132 film is a space reservation ONLY; thermal/bond compatibility is
    # not qualified. Body follows the pouch's front face as thickness grows.
    ntc_checks = []
    inspection = HERE / 'inspection'
    inspection.mkdir(exist_ok=True)
    for label, thickness in [('thin', 4.7), ('drawing_max', 5.3), ('growth_reservation', 6.36)]:
        battery_front = 22.5 - thickness
        z = battery_front - .132 - 2.4
        body = r2.box(33.35, 15.0, z, 3.8, 18.5, 2.4)
        film = r2.box(33.35, 24.0, battery_front-.132, 3.8, 9.5, .132)
        battery = r2.box(3.8 if label == 'growth_reservation' else 4,
                         8.8 if label == 'growth_reservation' else 9,
                         battery_front, 62.7 if label == 'growth_reservation' else 62.3,
                         35.7 if label == 'growth_reservation' else 35.3, thickness)
        # Include an engineering 0.2mm allowance around the body. This is NOT
        # a manufacturing tolerance or a measured placement capability.
        allowance = r2.box(33.15, 14.8, z-.2, 4.2, 18.9, 2.8)
        allowed = {'battery', 'battery-growth', 'thermistor'}
        hits = []
        for ref, other in obstacles.items():
            if ref in allowed:
                continue
            tested += 1
            volume = (allowance ^ other).volume()
            if volume > 1e-6:
                hits.append({'ref': ref, 'volume_mm3': volume})
        assert not hits, (label, hits)
        assert (body ^ battery).volume() < 1e-6
        assert abs((film ^ battery).volume()) < 1e-6
        entry = {'case': label, 'battery_front_z_mm': battery_front,
                 'body_bounds_mm': list(body.bounding_box()),
                 'pcb_gap_mm': z - (r2.PCB_Z+1.2),
                 'pcb_gap_after_0_2_allowance_mm': z-.2-(r2.PCB_Z+1.2),
                 'overlaps': hits}
        ntc_checks.append(entry)
        r2.mesh(body).export(inspection / f'NOT-FOR-PRINT-ntc-{label}.stl')

    sources = ['references/shortlist/JST-PH.pdf', 'references/shortlist/JST-SH.pdf',
               'references/shortlist/SEMITEC-103AT-table.pdf',
               'design-studies/compact-enclosure/assembly-r2/build.py',
               'design-studies/compact-enclosure/assembly-r2/native-pcb-envelopes.json',
               'design-studies/compact-enclosure/harness-review/native-connectors.json',
               'design-studies/compact-enclosure/build.py', 'rev-f/mechanical/enclosure.py',
               'rev-f/mechanical/layout.py', 'design-studies/compact-radio/mechanical-layout.json',
               'design-studies/compact-radio/mechanical-inputs.json',
               'design-studies/compact-radio/placement-export.json']
    report = {
        'status': 'INCOMPLETE_NOT_RELEASED', 'no_pcb_or_r2_geometry_edits': True,
        'read_only_connector_parity': True, 'net_assignments': expected_nets,
        'pcb_hashes': {v: b['sha256'] for v, b in native['boards'].items()},
        'connector_screen': {'scope': 'Nominal rectangular mated/withdrawal envelopes against R2 conservative geometry',
                             'limitations': ['Not exact housing solids, placement tolerances or physical collision proof',
                                             'No force, connector tilt, tool/finger access or routed-wire check',
                                             'A mated envelope alone cannot validate assembly or removal'],
                             'cases': plugs},
        'ntc_front_mount_candidate': {'geometry_only': True, 'selected_part': False,
            'drawing_part': 'SEMITEC 103AT-2', 'whole_part_envelope_mm': [3.8,18.5,2.4],
            'film_reservation_mm': .132, 'engineering_clearance_allowance_mm': .2,
            'cases': ntc_checks,
            'remaining': ['Exact supplied sensor revision and insulated lead/splice dimensions',
                          'Electrically insulating thermal attachment and anti-peel retention',
                          'Harness routing, strain relief, service loop, assembly/removal path',
                          'Actual protected pack selection, growth bound and surface compatibility',
                          'Thermal lag/contact and charging cutoff with actual hardware']},
        'screen_pair_checks': tested,
        'source_hashes': {p: digest(ROOT/p) for p in sources},
        'audit_script_sha256': digest(Path(__file__)),
    }
    (HERE / 'interface-audit.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'pair_checks': tested,
                      'connector_flags': {n:list(c['broad_phase_overlaps']) for n,c in plugs.items()},
                      'ntc_smallest_pcb_gap_after_allowance': min(c['pcb_gap_after_0_2_allowance_mm'] for c in ntc_checks)}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        (HERE / 'interface-audit.json').write_text(json.dumps({'status': 'ERROR', 'error': repr(error)}, indent=2)+'\n')
        raise
