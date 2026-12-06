#!/usr/bin/env python3
"""Independent triangulated-solid checks for the limited SH housing study.

This verifies numerical results, not connector suitability. The header datum,
permitted motion and complete assembly tolerances still require qualification.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIVATE = HERE / 'private-jst-cad'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    review = json.loads((HERE / 'sh-solid-review.json').read_text())
    native = json.loads((HERE / 'native-connectors.json').read_text())
    checks = []

    def check(name, passed, **details):
        checks.append(dict(name=name, passed=bool(passed), **details))

    for vendor, board in native['boards'].items():
        check(vendor + ' PCB unchanged', sha(ROOT / board['path']) == board['sha256'])
    for ref, expected in [('J2', [31, 5.5]), ('U4', [32, 12]), ('C4', [28.25, 10.5])]:
        part = native['boards']['jlc']['connectors'][ref]
        # Read the extractor's actual schema; do not replace absent fields.
        position = part['position']
        check(ref + ' coordinate datum', np.allclose(position, expected), actual=position)

    meshes = {}
    for name in ['housing-pose-A', 'housing-pose-B', 'U4-maximum-envelope', 'C4-maximum-envelope']:
        mesh = trimesh.load_mesh(PRIVATE / (name + '.stl'), process=True)
        meshes[name] = mesh
        check(name + ' closed positive solid', mesh.is_volume, volume_mm3=float(mesh.volume))

    samples = []
    for pose in ('A', 'B'):
        mesh = meshes['housing-pose-' + pose]
        check(pose + ' volume preserved', abs(mesh.volume - review['housing_source_volume_mm3']) < .005)
        check(pose + ' nominal bounds', np.allclose(mesh.bounds, [[29.5, 5.075, .15], [32.5, 10.075, 2.95]], atol=2e-6))
        for travel in (0, .3, .325, 1, 3.1):
            moving = mesh.copy()
            moving.apply_translation([0, travel, 0])
            for component in ('U4', 'C4'):
                common = trimesh.boolean.intersection(
                    [moving, meshes[component + '-maximum-envelope']], engine='manifold')
                v = float(common.volume) if not common.is_empty else 0.0
                samples.append(dict(pose=pose, travel_mm=travel, component=component,
                                    overlap_mm3=v))
                expected_hit = component == 'U4' and travel >= .325
                check(f'{pose} {component} travel {travel:g} intersection classification',
                      (v > 1e-7) == expected_hit, overlap_mm3=v)
                if component == 'U4' and travel == 3.1:
                    brep = review['results'][pose]['travel_screens']['0.025']['U4_solder_0.1']['max_overlap_mm3']
                    check(pose + ' BRep/mesh maximum intersection agreement', abs(v-brep) < .005,
                          brep_mm3=brep, mesh_mm3=v)

    # A disjoint negative control must remain empty; an enclosed reference box
    # checks the intersection operator independently of the connector geometry.
    a = trimesh.creation.box([1, 1, 1])
    b = trimesh.creation.box([2, 2, 2])
    positive = trimesh.boolean.intersection([a, b], engine='manifold')
    check('Boolean enclosed unit-volume control', abs(positive.volume-1) < 1e-7)
    b.apply_translation([10, 10, 10])
    negative = trimesh.boolean.intersection([a, b], engine='manifold')
    check('Boolean separated negative control', negative.is_empty)

    result = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'status': 'NUMERICAL_CHECKS_ONLY_NOT_A_FIT_RELEASE',
        'passed': sum(c['passed'] for c in checks), 'total': len(checks),
        'checks': checks, 'samples': samples,
        'drawing': {
            'path': 'private-jst-cad/SHR-02V-S.pdf',
            'sha256': sha(PRIVATE / 'SHR-02V-S.pdf'),
            'drawing_number': 'KRD-19864-3', 'revision': 'R0',
            'date': '2024-03-19',
            'nominal_width_height_length_mm': [3.0, 2.8, 5.0],
            'unspecified_dimension_tolerance_mm': .3,
            'STEP_and_drawing_nominal_outer_dimensions_agree': True,
            'STEP_date': '2012-02-09',
            'internal_detail_revision_equivalence_established': False,
        },
        'inferences': {
            'nominal_exit_to_U4_max_body_gap_mm': .3,
            'length_tolerance_consumes_nominal_gap_if_front_datum_fixed': True,
            'this_is_a_complete_tolerance_stack': False,
            'first_overlapping_sample_mm': .325,
            'last_nonoverlapping_sample_mm': .3,
            'continuous_motion_collision_free_proved': False,
        },
        'limits': [
            'Same tentative nominal registration as the BRep study; independent numerical method is not independent datum qualification.',
            'SH header is still KiCad reference geometry and overlaps both housing poses when nominally mated.',
            'Maximum component envelopes cannot prove collision with every physical component.',
            'Neither permissible tilt nor header contact/latch interference has been qualified.',
            'Drawing dimensions are toleranced; the STEP model is nominal and simplified.',
            'Both PCB designs and the R2 printable parts remain unchanged.',
        ],
        'script_sha256': sha(Path(__file__)),
        'input_report_sha256': sha(HERE / 'sh-solid-review.json'),
    }
    (HERE / 'sh-solid-verification.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({k: result[k] for k in ('status', 'passed', 'total', 'inferences')}, indent=2))
    if result['passed'] != result['total']:
        raise SystemExit('Numerical check failed; review sh-solid-verification.json')


if __name__ == '__main__':
    main()
