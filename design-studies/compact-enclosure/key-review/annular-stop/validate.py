"""Actual assembly checks and rigid-body travel bound for the annular candidate.

Not FEA, switch simulation, spring buckling or print qualification.
"""
from pathlib import Path
import hashlib
import itertools
import json
import math
import numpy as np
import trimesh
import build as c

HERE = Path(__file__).resolve().parent


def vol(a, b):
    aa = np.array(a.bounding_box()).reshape(2, 3)
    bb = np.array(b.bounding_box()).reshape(2, 3)
    if np.any(np.minimum(aa[1], bb[1])-np.maximum(aa[0], bb[0]) <= 1e-8):
        return 0.
    value = float((a ^ b).volume())
    assert math.isfinite(value)
    return max(0., value)


def transform(solid, xy, stroke, tilt, azimuth, dx, dy):
    pivot = np.array([*xy, 8.])
    # Rotate about a horizontal axis, then rotate that axis to the given azimuth.
    return (solid.translate(tuple(-pivot)).rotate((0, 0, -azimuth))
            .rotate((tilt, 0, 0)).rotate((0, 0, azimuth))
            .translate(tuple(pivot+[dx, dy, stroke])))


def main():
    before = c.protected_hashes()
    parts, hardware, springs, env, cfg, rings = c.build()
    checks, failures, poses = [], [], []

    def clearance(label, a, b, intentional=False):
        v = vol(a, b)
        row = dict(label=label, overlap_mm3=v, intentional_contact=intentional)
        checks.append(row)
        if v > 1e-5 and not intentional:
            failures.append(row)
        return v

    # Full assembly envelopes are retained, including both native PCB courtyard
    # unions. These envelope checks do not replace exact connector-pair studies.
    for (an, a), (bn, b) in itertools.combinations(parts.items(), 2):
        clearance(f'{an}/{bn}', a, b)
    for name in ['retaining-frame', 'key-1', 'key-2', 'key-3', 'key-4']:
        for en, e in env.items():
            clearance(f'{name}/{en}', parts[name], e)
        for hn, h in hardware.items():
            clearance(f'{name}/{hn}', parts[name], h)
    for i in range(1, 5):
        xy = cfg['anchors'][f'K{i}']['xy']
        x, y = xy
        key = parts[f'key-{i}']
        ring = rings[f'stop-ring-{i}']
        fixed = parts['front-shell'] + parts['retaining-frame']
        assert clearance(f'key-{i} captive outward', key.translate((0, 0, -.05)),
                         parts['front-shell'], True) > .01
        # Retain the actual old failing pose as a regression, including the XY
        # shift and the full key. It must now be obstructed by the new ring.
        old = transform(key, xy, .9393134521, -2., 0., 0., .1)
        assert clearance(f'key-{i} old failure blocked', old, ring, True) > .01

        # Actual compression envelopes: same spring, seat, bore and guide.
        for stroke in np.linspace(0., .8, 17):
            moving = key.translate((0, 0, float(stroke)))
            spring = (c.b.post(x, y, 3.2+stroke, 1.35, 4.-stroke)
                      - c.b.post(x, y, 3.1+stroke, 1.15, 4.2-stroke))
            clearance(f'key-{i} straight {stroke:.2f}/fixed', moving, fixed)
            clearance(f'key-{i} spring {stroke:.2f}/frame', spring, parts['retaining-frame'])
            clearance(f'key-{i} spring {stroke:.2f}/key', spring, moving)
        # Frame lowers over key + uncompressed spring before PCB installation.
        for lift in np.linspace(0., 8., 33):
            frame = parts['retaining-frame'].translate((0, 0, float(lift)))
            clearance(f'key-{i} frame insertion +{lift:.2f}', key, frame)
            # Seat presses spring after lift <1.4 mm; then its envelope shortens.
            length = min(5.4, 4.+float(lift))
            staged = c.b.post(x, y, 3.2, 1.35, length)-c.b.post(x, y, 3.1, 1.15, length+.2)
            clearance(f'key-{i} spring assembly +{lift:.2f}', staged, frame)

        # Vary tilt direction and lateral guide position, rather than repeating
        # only straight translations. Contact with other guides may occur first.
        cases = [(0., 0., 0., 0.)]
        cases += [(angle, az, dx, dy) for angle in [1., 2., 4.]
                  for az in range(0, 360, 45)
                  for dx, dy in [(0., 0.), (-.1, -.1), (.1, .1), (-.2, .2), (.2, -.2)]]
        cases += [(-2., 0., 0., .1)]
        for angle, az, dx, dy in cases:
            def moved(z):
                return transform(key, xy, z, angle, az, dx, dy)
            # The dedicated annulus, not unrelated wall/guide contact, is the
            # object used to bound the deepest possible actuator-tip position.
            lo, hi = -.5, 1.5
            assert vol(moved(lo), ring) < 1e-7
            assert vol(moved(hi), ring) > 1e-5
            for _ in range(18):
                mid = (lo+hi)/2
                if vol(moved(mid), ring) > 1e-7:
                    hi = mid
                else:
                    lo = mid
            stroke = lo-.0001
            at_stop = moved(stroke)
            deepest = float(at_stop.bounding_box()[5])
            assert deepest <= 10.2001, (i, angle, az, dx, dy, deepest)
            assert vol(moved(stroke+.02), ring) > 1e-5
            blocked = vol(at_stop, fixed) > 1e-5
            poses.append(dict(key=i, angle_deg=angle, azimuth_deg=az,
                              dx_mm=dx, dy_mm=dy, stroke_mm=stroke,
                              deepest_tip_z_mm=deepest, guide_blocks_pose=blocked))
        print(json.dumps({'key': i, 'poses': len(cases),
                          'max_tip_z': max(p['deepest_tip_z_mm'] for p in poses if p['key']==i)}), flush=True)

    # Populated-PCB insertion remains in the actual assembly coordinate system.
    populated = env['PCB']
    for name in c.b.old.build()[2]['components']:
        populated += env[name]
    for lift in np.linspace(0., 25., 51):
        for name in ['retaining-frame', 'key-1', 'key-2', 'key-3', 'key-4']:
            clearance(f'PCB insertion +{lift:.1f}/{name}',
                      populated.translate((0, 0, float(lift))), parts[name])

    # A continuous, conservative planar-contact bound complements the samples.
    # A radius-2.2 circle lies within the fixed annulus and underneath the
    # flange's inscribed radius-3.3 disk throughout the declared pose domain.
    # The circle's high-side contact bounds the axis plane even when shifted.
    theta_max = math.radians(4.)
    eccentricity = 4.8*math.sin(theta_max)+math.hypot(.2, .2)
    witness_r = 2.2
    coverage_margin = 3.3 - (eccentricity+witness_r)/math.cos(theta_max)
    lever_margin = witness_r-eccentricity-.5
    assert coverage_margin > 0 and lever_margin > 0
    # For theta>=0: -(r-e)*tan(theta)+6.2*(cos(theta)-1)+.5*sin(theta)<=0
    # because r-e>.5, tan(theta)>=sin(theta), and cos(theta)<=1.
    analytic = dict(max_tilt_deg=4., max_dx_dy_mm=.2,
                    flange_plane_z_mm=3.2, pivot_z_mm=8., tip_length_above_flange_mm=6.2,
                    witness_circle_radius_mm=witness_r, max_axis_eccentricity_mm=eccentricity,
                    flange_coverage_margin_mm=coverage_margin, positive_lever_margin_mm=lever_margin,
                    deepest_tip_upper_bound_z_mm=10.2,
                    assumptions=['Rigid planar flange and ring; no deformation, wear or printing error.',
                                 'Key inscribed flange radius 3.3; tip radius <=0.5 above the guide stem.',
                                 'The radius-0.95 guide stem ends at Z8.75; throughout this domain it is shallower than the tip bound.',
                                 'Tilt up to 4 degrees about any horizontal axis; |dx|,|dy|<=0.2.',
                                 'Contact blocks motion; no force or switch compliance is inferred.'])
    assert c.protected_hashes() == before
    report = dict(status='FAIL' if failures else 'NOMINAL RIGID GEOMETRY PASS; NOT RELEASED',
                  checks=checks, failures=failures, pose_count=len(poses), poses=poses,
                  continuous_rigid_bound=analytic,
                  spring=dict(installed_mm=4., minimum_at_nominal_stop_mm=3.2,
                              nominal_solid_margin_mm=1.9, nominal_return_force_n=[.3528, .5544]),
                  missing=['Actual switch calibration and guaranteed closure/release across stack tolerances.',
                           'Printed strength, creep, wear, force, friction and spring buckling tests.',
                           'Print orientation/toolpaths and full tolerance analysis.',
                           'Connector/harness, battery and other open whole-assembly issues.'],
                  unchanged_file_count=len(before), preserved_sha256=before,
                  source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in [HERE/'build.py', Path(__file__)]}, release_ready=False)
    (HERE/'validation.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status':report['status'], 'checks':len(checks), 'poses':len(poses),
                      'failures':failures, 'continuous_bound':analytic}), flush=True)
    assert not failures


if __name__ == '__main__':
    main()
