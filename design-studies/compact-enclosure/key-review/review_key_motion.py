"""Read-only off-axis audit of R2 keys, exported STLs and exact PCB datums.

Rigid contact geometry only. Does not model elastic PLA, switch force curves,
friction, spring buckling or predict a physical failure load.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import sys
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'assembly-r2'
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('r2_key_geometry', BASE / 'build.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def volume(a, c):
    aa = np.array(a.bounding_box()).reshape(2, 3)
    bb = np.array(c.bounding_box()).reshape(2, 3)
    if np.any(np.minimum(aa[1], bb[1])-np.maximum(aa[0], bb[0]) <= 1e-9):
        return 0.
    return max(0., float((a ^ c).volume()))


def main():
    protected = json.loads((BASE / 'evidence-manifest.json').read_text())
    # Preserve original R2 files rather than rewriting its historical report.
    before = {str(p.relative_to(ROOT)): sha(p) for p in BASE.rglob('*')
              if p.is_file() and '__pycache__' not in p.parts}
    p, h, s, e, cfg = b.build()
    fixed = p['front-shell'] + p['retaining-frame']
    native = json.loads((BASE / 'native-pcb-envelopes.json').read_text())
    entries = {}
    for vendor, board in native['boards'].items():
        assert sha(ROOT / board['path']) == board['sha256']
        entries[vendor] = {v['ref']: v for v in board['entries'] if v['ref'].startswith(('H', 'K'))}
    assert entries['jlc'] == entries['pcbway']
    for i in range(1, 5):
        assert entries['jlc'][f'K{i}']['at'][:2] == cfg['anchors'][f'K{i}']['xy']
    drills = [v['pads'][0]['drill_mm'][0] for k, v in entries['jlc'].items() if k.startswith('H')]
    assert drills == [2.4]*3

    results = []
    for i in range(1, 5):
        x, y = cfg['anchors'][f'K{i}']['xy']
        key = p[f'key-{i}'] + h[f'key-wear-pad-{i}'] + h[f'key-pad-film-{i}']
        # Independent check that the delivered mesh is the source being audited.
        mesh = trimesh.load(BASE / 'stl' / f'key-{i}-assembly.stl', force='mesh')
        assert mesh.is_watertight and abs(mesh.volume-p[f'key-{i}'].volume()) < .05
        screw = h[f'stop-screw-{i}']
        pivot = np.array([x, y, 8.0])

        def transform(solid, stroke, ax, ay, dx=0., dy=0.):
            return solid.translate(tuple(-pivot)).rotate((ax, ay, 0)).translate(tuple(pivot+[dx, dy, stroke]))

        candidates = []
        for ax in np.arange(-2.5, 2.51, .25):
            for dy in [-.1, 0., .1]:
                # Locate first contact with the actual nominal stop cylinder.
                # Thin planar contact is not counted as positive solid volume.
                bracket = None
                for z in np.arange(0., 1.751, .05):
                    if volume(transform(key, z, ax, 0, 0, dy), screw) > 1e-7:
                        bracket = [max(0., z-.05), z]
                        break
                if bracket is None:
                    continue
                low, high = bracket
                for _ in range(16):
                    mid = (low+high)/2
                    if volume(transform(key, mid, ax, 0, 0, dy), screw) > 1e-7:
                        high = mid
                    else:
                        low = mid
                stroke = low-.0001
                pose = transform(key, stroke, ax, 0, 0, dy)
                fixed_overlap = volume(pose, fixed)
                if fixed_overlap > 1e-6:
                    continue
                theta = math.radians(ax)
                tip = pivot+np.array([0., dy-1.4*math.sin(theta), stroke+1.4*math.cos(theta)])
                candidates.append(dict(key=i, tilt_x_deg=float(ax), shift_y_mm=dy,
                                       stroke_mm=stroke, tip_xyz_mm=tip.tolist(),
                                       additional_tip_axis_travel_mm=float(tip[2]-(9.4+.8)),
                                       deepest_tip_z_mm=float(pose.bounding_box()[5]),
                                       additional_deepest_tip_travel_mm=float(pose.bounding_box()[5]-(9.4+.8)),
                                       frame_overlap_mm3=fixed_overlap,
                                       stop_overlap_mm3=volume(pose, screw)))
        assert candidates
        upright = min((c for c in candidates if c['tilt_x_deg'] == 0 and c['shift_y_mm'] == 0),
                      key=lambda c: abs(c['stroke_mm']-.8))
        assert abs(upright['stroke_mm']-.8) < .001
        worst = max(candidates, key=lambda c: c['additional_deepest_tip_travel_mm'])
        # Demonstrate a sampled unobstructed approach, not merely one free pose.
        path = []
        for t in np.linspace(0., 1., 101):
            pose = transform(key, worst['stroke_mm']*t, worst['tilt_x_deg']*t, 0,
                             0, worst['shift_y_mm']*t)
            path.append(dict(fraction=float(t), frame_mm3=volume(pose, fixed),
                             stop_mm3=volume(pose, screw)))
        worst['approach_samples'] = len(path)
        worst['approach_frame_max_mm3'] = max(q['frame_mm3'] for q in path)
        worst['approach_stop_max_mm3'] = max(q['stop_mm3'] for q in path)
        worst['sampled_approach_clear'] = all(q['frame_mm3'] < 1e-6 and q['stop_mm3'] < 1e-6 for q in path)
        results.append(dict(key=i, upright=upright, greatest_free_stop_pose=worst,
                            admitted_pose_count=len(candidates), candidates=candidates, approach=path))
        print(json.dumps(worst), flush=True)

    # Source-independent dimensional consequences of the declared spring.
    # No unverified catalogue tolerance is promoted to a guaranteed limit.
    spring = dict(free_mm=5.4, installed_mm=4., solid_mm=1.3,
                  nominal_rate_n_per_mm=.252, prior_catalogue_rate_n_per_mm=.19,
                  force_at_rest_n=.252*(5.4-4.), force_at_nominal_stop_n=.252*(5.4-3.2),
                  force_at_max_stop_n=.252*(5.4-2.25),
                  nominal_solid_margin_at_max_stop_mm=2.25-1.3,
                  shortest_length_with_assumed_03mm_stack_loss=2.25-.3,
                  solid_margin_with_assumed_03mm_stack_loss_and_5pct_solid_increase=(2.25-.3)-1.3*1.05,
                  scope='Nominal dimensions plus stated sensitivity; actual spring specification/tolerance/order not qualified')
    after = {str(path.relative_to(ROOT)): sha(path) for path in BASE.rglob('*')
             if path.is_file() and '__pycache__' not in path.parts}
    assert before == after
    report = dict(status='R2 KEY MECHANISM NOT QUALIFIED',
                  scope='Actual R2 rigid solids, four key stems, wear pads, stop screws, front and frame; no PCB edit',
                  pcb_geometry_parity=True, native_mount_hole_diameter_mm=drills,
                  nominal_m2_shank_diameter_mm=2., nominal_radial_mount_play_mm=.2,
                  keys=results, spring=spring,
                  limitations=['No switch elastic or force-displacement model; no permissible overtravel is established.',
                               'Rigid clearance is not a dynamic/friction/spring-buckling or printed-strength test.',
                               'Sampled approach is not a proof over all continuous poses.',
                               'Full PCB sliding/rotation against components and wiring is not modeled by nominal screw-hole play.',
                               'Printing and switch assembly XY/Z tolerances remain unmeasured.',
                               'The remote tail stop permits a different tip height under key tilt; it does not independently limit switch travel.'],
                  unchanged_r2_files=len(before), source_sha256=before,
                  current_pcb_sha256={v:r['sha256'] for v,r in native['boards'].items()})
    (HERE / 'key-motion-review.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Saved review; unchanged R2 files:', len(before), flush=True)


if __name__ == '__main__':
    main()
