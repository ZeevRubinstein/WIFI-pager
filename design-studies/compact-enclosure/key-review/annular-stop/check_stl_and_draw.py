"""Cross-check serialized meshes and render actual CAD sections, not AI imagery."""
from pathlib import Path
import hashlib
import json
import math
import os
os.environ.setdefault('MPLCONFIGDIR', str(Path(__file__).parent/'.matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import trimesh

H = Path(__file__).resolve().parent
R2 = H.parents[1]/'assembly-r2'


def load(p):
    m = trimesh.load(p, force='mesh')
    assert m.is_watertight and m.is_winding_consistent
    return m


def moved(m, x, stroke, angle, azimuth=0., dx=0., dy=0.):
    pivot = np.array([x, 50.7, 8.])
    # build.py rotates about X then conjugates by Z; its transformed X axis is
    # (cos az, sin az, 0), independently expressed here via Rodrigues matrix.
    axis = [math.cos(math.radians(azimuth)), math.sin(math.radians(azimuth)), 0.]
    matrix = trimesh.transformations.rotation_matrix(math.radians(angle), axis, point=pivot)
    matrix[:3, 3] += [dx, dy, stroke]
    result = m.copy()
    result.apply_transform(matrix)
    return result


def overlap(a, b):
    m = trimesh.boolean.intersection([a, b], engine='manifold')
    value = float(m.volume)
    assert math.isfinite(value)
    return max(0., value)


def main():
    geometry = json.loads((H/'geometry.json').read_text())
    review = json.loads((H/'validation.json').read_text())
    for name, item in geometry['parts'].items():
        path = H/'inspection-stl'/f'{name}-assembly.stl'
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item['sha256']
    front = load(R2/'stl/front-shell-assembly.stl')
    frame = load(H/'inspection-stl/retaining-frame-assembly.stl')
    checks, calibration = [], []
    for i, x in enumerate([14, 28, 42, 56], 1):
        key = load(H/'inspection-stl'/f'key-{i}-assembly.stl')
        for pose in (q for q in review['poses'] if q['key']==i):
            m = moved(key, x, pose['stroke_mm'], pose['angle_deg'],
                      pose['azimuth_deg'], pose['dx_mm'], pose['dy_mm'])
            assert abs(float(m.bounds[1, 2])-pose['deepest_tip_z_mm']) < 1e-5
        for name, stroke, angle, dy, expected in [
            ('upright_before_stop', .799, 0., 0., False),
            ('upright_beyond_stop', .82, 0., 0., True),
            ('old_tilt_failure', .9393134521, -2., .1, True)]:
            m = moved(key, x, stroke, angle, dy=dy)
            v = overlap(m, frame)
            assert (v > 1e-4) if expected else (v < 2e-6), (i, name, v)
            checks.append(dict(key=i, test=name, overlap_mm3=v, expected_blocked=expected))
        # Original curved approach regression now meets the new frame before
        # the old overtravel endpoint. This is a sampled path, not dynamics.
        path = []
        for t in np.linspace(0., 1., 21):
            m = moved(key, x, .9393134521*t, -2.*t, dy=.1*t)
            path.append(dict(fraction=float(t), frame_overlap_mm3=overlap(m, frame)))
        assert path[0]['frame_overlap_mm3'] < 2e-6 and path[-1]['frame_overlap_mm3'] > .01
        clear = [q for q in review['poses'] if q['key']==i and not q['guide_blocks_pose']]
        worst = min(clear, key=lambda q:q['deepest_tip_z_mm'])
        m = moved(key, x, worst['stroke_mm'], worst['angle_deg'],
                  worst['azimuth_deg'], worst['dx_mm'], worst['dy_mm'])
        assert overlap(m, frame) < 2e-6 and overlap(m, front) < 2e-6
        # Nominal illustrative switch plane only, not a measured activation depth.
        calibration.append(dict(key=i, minimum_tip_z_mm=worst['deepest_tip_z_mm'],
                                shortfall_from_straight_tip_mm=10.2-worst['deepest_tip_z_mm'],
                                nominal_switch_face_z_mm=9.95,
                                nominal_geometric_switch_depression_mm=worst['deepest_tip_z_mm']-9.95,
                                electrical_activation_proven=False, sampled_old_path=path))

    old_frame = load(R2/'stl/retaining-frame-assembly.stl')
    old_key = load(R2/'stl/key-2-assembly.stl')
    screw = load(R2/'inspection/stop-screw-2.stl')
    pad = load(R2/'inspection/key-wear-pad-2.stl')
    film = load(R2/'inspection/key-pad-film-2.stl')
    new_key = load(H/'inspection-stl/key-2-assembly.stl')
    old_pose = moved(old_key, 28, .9393134521, -2., dy=.1)
    new_upright = moved(new_key, 28, .7999, 0.)
    worst2 = min((q for q in review['poses'] if q['key']==2 and not q['guide_blocks_pose']),
                 key=lambda q:q['deepest_tip_z_mm'])
    new_tilt = moved(new_key, 28, worst2['stroke_mm'], worst2['angle_deg'],
                     worst2['azimuth_deg'], worst2['dx_mm'], worst2['dy_mm'])
    figure, axes = plt.subplots(1, 3, figsize=(15.5, 7.5), sharex=True, sharey=True)
    specs = [
        ('R2: remote stop', [('Front shell',front,'#515e6b'), ('Frame',old_frame,'#b7c2cb'),
          ('Key',old_pose,'#007a9b'), ('Stop screw',screw,'#b16920'),
          ('Wear pad',moved(pad,28,.9393134521,-2.,dy=.1),'#b16920'),
          ('Film',moved(film,28,.9393134521,-2.,dy=.1),'#b16920')],
          '2° tilt + 0.10 mm shift\nTip reaches Z = 10.349 mm'),
        ('Candidate: straight press', [('Front shell',front,'#515e6b'), ('Frame',frame,'#b7c2cb'),
          ('Key',new_upright,'#007a9b')], 'Ring stops the flange\nTip reaches Z = 10.200 mm'),
        ('Candidate: admitted tilted press', [('Front shell',front,'#515e6b'), ('Frame',frame,'#b7c2cb'),
          ('Key',new_tilt,'#007a9b')], '1° tilt, no XY shift\nTip stops early: Z = 10.152 mm')]
    for ax, (title, layers, note) in zip(axes, specs):
        for label, m, color in layers:
            lines = trimesh.intersections.mesh_plane(m, [1,0,0], [28,0,0])[:,:,1:]
            ax.add_collection(LineCollection(lines, colors=color, linewidths=1.5, label=label))
        ax.axhline(10.2, color='#b94141', linestyle='--', linewidth=1.1)
        ax.axhline(9.95, color='#7d6b99', linestyle=':', linewidth=1.1)
        ax.set_title(title, fontsize=12, weight='bold', pad=12)
        ax.text(.03, .97, note, transform=ax.transAxes, va='top', fontsize=10,
                bbox=dict(facecolor='white', edgecolor='#d5dce1', alpha=.94, pad=6))
        ax.set_xlim(45.6, 59.2); ax.set_ylim(11.4, -2.2)
        ax.set_aspect('equal'); ax.set_xlabel('Board Y (mm)'); ax.grid(alpha=.15)
    axes[0].set_ylabel('Assembly Z (mm); PCB lies below')
    figure.suptitle('Actual key and frame sections — travel limit improved; activation still unproven',
                    fontsize=15, weight='bold', y=.97)
    figure.text(.5,.075,'Dashed: straight-press tip limit. Dotted: nominal switch face. Section X = 28 mm.\n'
                'Exported STL geometry; no switch deformation, friction or printed-strength model. NOT RELEASED / DO NOT PRINT.',
                ha='center',fontsize=10)
    figure.tight_layout(rect=[.02,.14,.99,.91])
    figure.savefig(H/'stop-comparison.png',dpi=160)
    plt.close(figure)
    report = dict(status='EXPORTED MESH CROSS-CHECK PASS; ELECTRICAL ACTIVATION UNPROVEN',
                  numerical_contact_checks=checks, transformed_mesh_pose_checks=review['pose_count'],
                  calibration_screen=calibration,
                  limitations=['Same Manifold kernel as source checks; separate serialized mesh and NumPy transform path.',
                               'Nominal switch face/depression comparison does not establish activation or safe overtravel.',
                               'Travel in Panasonic source is not explicitly guaranteed electrical activation depth.'],
                  source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in [H/'geometry.json',H/'validation.json',Path(__file__)]},release_ready=False)
    (H/'stl-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'mesh_pose_checks':review['pose_count'], 'contact_checks':len(checks),
                      'minimum_nominal_depression_mm':[q['nominal_geometric_switch_depression_mm'] for q in calibration],
                      'release_ready':False}),flush=True)


if __name__ == '__main__':
    main()
