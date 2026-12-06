"""Explore rigid mating paths with intact connector geometry.

These probes are not approved handling instructions or an assembly release.
Contact-region classification labels the existing simplified STEP overlap; it
does not erase it, and does not validate the terminals inside those regions.
"""
from pathlib import Path
import hashlib
import json
import math
from datetime import datetime, timezone
import numpy as np
import trimesh
import manifold3d as md

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIVATE = HERE/'private-jst-cad'
OUT = PRIVATE/'path-review'
EPS = 1e-5


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_mesh(p):
    m = trimesh.load(p, force='mesh')
    assert m.is_volume and m.is_watertight, p
    return m


def cube(size, center):
    m = trimesh.creation.box(size)
    m.apply_translation(center)
    return m


def intersect(a, b):
    m = trimesh.boolean.intersection([a, b], engine='manifold')
    v = float(m.volume) if not m.is_empty else 0.
    assert math.isfinite(v) and v > -1e-7
    return m, max(0., v)


def solid(mesh):
    result = md.Manifold(md.Mesh64(np.asarray(mesh.vertices,dtype=np.float64),
                                  np.asarray(mesh.faces,dtype=np.uint64)))
    assert result.status() == md.Error.NoError
    return result


def common_solid(a, b):
    result = a ^ b
    assert result.status() == md.Error.NoError
    v = result.volume()
    # Coplanar faces can integrate to -5e-15 mm3. Retain the diagnostic
    # separately; reject anything below -1e-10 instead of hiding bad solids.
    assert math.isfinite(v) and v >= -1e-10, v
    return result, max(0., v)


def matrix_for(kind, travel, path):
    axis = 0 if kind == 'PH' else 1
    translation = np.zeros(3)
    translation[axis] = travel
    matrix = np.eye(4)
    if path['mode'] == 'angled_translation':
        translation[2] = travel * math.tan(math.radians(path['degrees']))
    elif path['mode'] == 'pitch_ramp':
        # Pivot starts at the nominal mating tip/pin centre and translates
        # with the plug. This is an explicit trial, not inferred clearance.
        pivot = np.array([42.05, 41.75, 3.1] if kind == 'PH' else [31., 5.075, 1.9])
        angle = math.radians(path['degrees']) * min(1., travel/.5)
        rotation_axis = [0., -1., 0.] if kind == 'PH' else [1., 0., 0.]
        matrix = trimesh.transformations.rotation_matrix(angle, rotation_axis, pivot)
    matrix[:3, 3] += translation
    return matrix


def main():
    OUT.mkdir(exist_ok=True)
    native = json.loads((HERE/'native-connectors.json').read_text())
    inputs = [HERE/'native-connectors.json', HERE/'component-body-review.json',
              HERE/'ph-pair-review.json', HERE/'sh-pair-review.json']
    for board in native['boards'].values():
        p = ROOT/board['path']
        assert sha(p) == board['sha256']
        inputs.append(p)
    assert native['boards']['jlc']['connectors']['J2']['pads'][0]['net'] == 'BAT_TS'
    specs = [
        dict(kind='PH', ref='J1', function='battery power', stop=5.,
             header='JST-PH-header-registered.stl', plug='JST-PH-housing-registered.stl',
             regions=[cube([3.90002,.50002,.50002],[44.,y,3.1]) for y in [40.75,42.75]],
             obstacles={r:'component-body-review/'+r+'-KiCad_nominal_reference.stl' for r in ['R70','R71']}),
        dict(kind='SH', ref='J2', function='battery temperature sensor', stop=3.1,
             header='JST-SH-header-registered.stl', plug='JST-SH-housing-registered-B.stl',
             regions=[cube([.20002,1.75002,.48002],[x,5.95,1.89]) for x in [30.5,31.5]],
             obstacles={'U4':'component-body-review/U4-nominal_drafted_body.stl'}),
    ]
    paths = [dict(name='straight',mode='straight',degrees=0.)]
    paths += [dict(name=f'upward_translation_{a:g}deg',mode='angled_translation',degrees=a) for a in [5.,10.,15.]]
    paths += [dict(name=f'pitch_ramp_{a:g}deg',mode='pitch_ramp',degrees=a) for a in [1.,2.,5.,10.,15.]]
    for s in specs:
        inputs += [PRIVATE/s['header'],PRIVATE/s['plug']]
        inputs += [PRIVATE/p for p in s['obstacles'].values()]
    before = {str(p.relative_to(ROOT)):sha(p) for p in inputs}
    results = []
    for s in specs:
        header, plug = solid(read_mesh(PRIVATE/s['header'])), solid(read_mesh(PRIVATE/s['plug']))
        obstacles = {r:solid(read_mesh(PRIVATE/p)) for r,p in s['obstacles'].items()}
        substrate = solid(cube([100.,100.,1.2],[40.,30.,-.6]))
        regions = [solid(m) for m in s['regions']]
        for path in paths:
            samples = []
            for k in range(round(s['stop']/.05)+1):
                travel = k*.05
                matrix = matrix_for(s['kind'], travel, path)
                moving = plug.transform(matrix[:3])
                common, total = common_solid(moving, header)
                # Keep the native Boolean object through the classification.
                # A float32 triangle round-trip produced an invalid volume
                # increase at PH pitch 5 deg / 2.4 mm; its log is retained.
                outside = common
                for region in regions: outside = outside - region
                assert outside.status() == md.Error.NoError
                external = outside.volume()
                assert math.isfinite(external) and -1e-10 <= external <= total + 1e-6
                external = max(0., external)
                parts = {r:common_solid(moving,m)[1] for r,m in obstacles.items()}
                board_v = common_solid(moving,substrate)[1]
                samples.append(dict(travel_mm=travel,matrix=matrix.tolist(),
                    header_total_mm3=total,header_outside_contact_regions_mm3=external,
                    classified_contact_region_mm3=max(0.,total-external),
                    component_overlap_mm3=parts,substrate_overlap_mm3=board_v))
            def hits(field):
                found=[row for row in samples if field(row)>EPS]
                return dict(first_mm=found[0]['travel_mm'] if found else None,
                            maximum_mm3=max(field(row) for row in samples))
            row=dict(kind=s['kind'],ref=s['ref'],function=s['function'],path=path,samples=samples,
                header_external=hits(lambda r:r['header_outside_contact_regions_mm3']),
                substrate=hits(lambda r:r['substrate_overlap_mm3']),
                components={r:hits(lambda row:row['component_overlap_mm3'][r]) for r in obstacles})
            results.append(row)
            print(json.dumps({k:v for k,v in row.items() if k!='samples'}),flush=True)
    assert all(sha(ROOT/p)==h for p,h in before.items())
    report=dict(status='EXPLORATORY RIGID PATH PROBES; NOT ASSEMBLY QUALIFICATION',
        checked_at_utc=datetime.now(timezone.utc).isoformat(),results=results,
        numerical_reporting_threshold_mm3=EPS,source_sha256=before,script_sha256=sha(Path(__file__)),
        kernel='Manifold Mesh64, native chained booleans; no float32 intermediate round-trip',
        limitations=[
            'Nine selected paths per connector, 0.05 mm sampling; not exhaustive or continuous path planning.',
            'Angular probes are assumed paths, not manufacturer-authorized assembly instructions.',
            'No housing compliance, friction lock force, contact springs, wire bending or tolerance stack.',
            'Header and plug meshes remain intact; total and contact-region overlaps are retained.',
            'Contact-region classification cannot validate terminals or remove newly induced contact damage.',
            'R70/R71 are KiCad reference solids; U4 is a drawing-derived assumed tapered body, not exact component CAD.',
            'Only named nearby components and the board plane are checked; not the full populated enclosure.',
            'A rigid CAD obstruction does not establish physical impossibility or require PCB revision by itself.'
        ],pcb_files_unchanged=True,release_ready=False)
    (HERE/'connector-path-review.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__ == '__main__':
    main()
