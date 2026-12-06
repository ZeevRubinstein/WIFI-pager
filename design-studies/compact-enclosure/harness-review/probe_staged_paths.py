"""Finite delayed-pitch search using intact registered connector solids.

No change to a PCB, connector, old result, or tolerance. This is a geometric
investigation, not a manufacturer-approved handling procedure. Contact-region
classification is inherited and cannot establish contact/terminal integrity.
"""
from pathlib import Path
from datetime import datetime, timezone
import json
import math
import numpy as np
import trimesh
from probe_connector_paths import (HERE, ROOT, PRIVATE, sha, read_mesh, solid,
                                   cube, common_solid, EPS)

OUT = HERE / 'staged-path-review'


def main():
    OUT.mkdir(exist_ok=True)
    native = json.loads((HERE / 'native-connectors.json').read_text())
    inputs = [HERE / 'native-connectors.json', HERE / 'probe_connector_paths.py',
              HERE / 'ph-pair-review.json', HERE / 'sh-pair-review.json',
              HERE / 'component-body-review.json', Path(__file__)]
    for board in native['boards'].values():
        p = ROOT / board['path']
        assert sha(p) == board['sha256']
        inputs.append(p)
    specs = [
        dict(kind='PH', ref='J1', axis=0, stop=5., tip=[42.05, 41.75, 3.1],
             length=6.85, sign=[0., -1., 0.], delay_max=.70,
             header='JST-PH-header-registered.stl', plug='JST-PH-housing-registered.stl',
             regions=[cube([3.90002,.50002,.50002],[44.,y,3.1]) for y in [40.75,42.75]],
             obstacles={r:'component-body-review/'+r+'-KiCad_nominal_reference.stl' for r in ['R70','R71']}),
        dict(kind='SH', ref='J2', axis=1, stop=3.1, tip=[31., 5.075, 1.9],
             length=5., sign=[1., 0., 0.], delay_max=.475,
             header='JST-SH-header-registered.stl', plug='JST-SH-housing-registered-B.stl',
             regions=[cube([.20002,1.75002,.48002],[x,5.95,1.89]) for x in [30.5,31.5]],
             obstacles={'U4':'component-body-review/U4-nominal_drafted_body.stl'}),
    ]
    for s in specs:
        inputs += [PRIVATE/s['header'], PRIVATE/s['plug']]
        inputs += [PRIVATE/p for p in s['obstacles'].values()]
    hashes = {str(p.relative_to(ROOT)): sha(p) for p in inputs}
    results = []
    for s in specs:
        header = solid(read_mesh(PRIVATE/s['header']))
        plug = solid(read_mesh(PRIVATE/s['plug']))
        obstacles = {r: solid(read_mesh(PRIVATE/p)) for r,p in s['obstacles'].items()}
        board = solid(cube([100.,100.,1.2],[40.,30.,-.6]))
        regions = [solid(m) for m in s['regions']]
        cache = {}

        def pose(travel, angle, fraction):
            pivot = np.array(s['tip'], dtype=float)
            pivot[s['axis']] += s['length'] * fraction
            m = trimesh.transformations.rotation_matrix(math.radians(angle), s['sign'], pivot)
            m[s['axis'],3] += travel
            key = tuple(np.round(m[:3].ravel(), 12))
            if key in cache:
                return cache[key]
            moving = plug.transform(m[:3])
            common,total = common_solid(moving, header)
            exterior = common
            for region in regions:
                exterior = exterior - region
            ext = exterior.volume()
            assert math.isfinite(ext) and -1e-10 <= ext <= total+1e-6, ext
            component = {r:common_solid(moving, o)[1] for r,o in obstacles.items()}
            substrate = common_solid(moving, board)[1]
            row = dict(travel_mm=travel, pitch_deg=angle, matrix=m.tolist(),
                       header_total_mm3=total, header_external_mm3=max(0.,ext),
                       component_mm3=component, substrate_mm3=substrate)
            row['blocked_by'] = (["header"] if ext>EPS else []) + (["PCB"] if substrate>EPS else [])
            row['blocked_by'] += [r for r,v in component.items() if v>EPS]
            cache[key] = row
            return row

        # Controls re-evaluate the actual straight path with finer sampling.
        control = [pose(k*.025,0.,0.) for k in range(round(s['stop']/.025)+1)]
        hits = [r for r in control if r['blocked_by']]
        assert hits, 'Unexpected clear straight control; inspect baseline discrepancy'
        trials=[]
        delays = sorted(set([s['delay_max']] +
                    [round(k*.05,8) for k in range(1,math.floor(s['delay_max']/.05+1e-8)+1)]))
        for delay in delays:
            for degrees in [1.,2.,5.,10.,15.,20.,30.]:
                for fraction in [0., .5, 1.]:
                    for ramp in [.25,.5,1.]:
                        cfg=dict(delay_mm=delay, target_pitch_deg=degrees,
                                 pivot_fraction=fraction, ramp_mm=ramp)
                        # Keep both axial spacing <= .025 mm and pitch increment
                        # <= .25 degree. Include every piecewise join explicitly.
                        dt=min(.025, ramp*.25/degrees)
                        travel=sorted(set([0.,delay,min(s['stop'],delay+ramp),s['stop']] +
                                          [min(s['stop'],k*dt) for k in range(math.ceil(s['stop']/dt)+1)]))
                        passed=[]
                        for t in travel:
                            a=degrees*max(0.,min(1.,(t-delay)/ramp))
                            row=pose(t,a,fraction)
                            if row['blocked_by']:
                                trials.append(dict(**cfg,clear_sampled_path=False,
                                    evaluated_samples=len(passed)+1,last_clear=passed[-1] if passed else None,
                                    first_blocked=row))
                                break
                            passed.append(row)
                        else:
                            trials.append(dict(**cfg,clear_sampled_path=True,
                                               evaluated_samples=len(passed),samples=passed))
            print(json.dumps(dict(kind=s['kind'],delay_mm=delay,trials=len(trials),
                clear=sum(r['clear_sampled_path'] for r in trials),unique_poses=len(cache))),flush=True)
        results.append(dict(kind=s['kind'],ref=s['ref'],straight_control=control,
            first_straight_blocked=hits[0],trials=trials,unique_poses=len(cache)))
        # Save only completed connector results, including every failure witness.
        (OUT/'results.partial.json').write_text(json.dumps(results,indent=2)+'\n')
    assert all(sha(ROOT/p)==h for p,h in hashes.items())
    result=dict(status='FINITE DELAYED-PITCH SEARCH; NOT ASSEMBLY QUALIFICATION',
        checked_at_utc=datetime.now(timezone.utc).isoformat(), results=results,
        source_sha256=hashes,reporting_volume_threshold_mm3=EPS,
        maximum_translation_sample_mm=.025, maximum_pitch_sample_deg=.25,
        limitations=[
            'Positive pitch only, three longitudinal pivots, seven angles and three ramp lengths; not exhaustive motion planning.',
            'Discrete collision samples do not prove continuous swept-volume clearance.',
            'Exact registered JST geometry is retained; no dimensions or clearances were modified.',
            'Existing contact-region classification does not validate pin/contact/housing compliance or handling force.',
            'R70/R71 reference shapes and assumed nominal drafted U4 body are not manufacturing tolerance qualification.',
            'Only named components, header and PCB plane are checked, not the whole populated enclosure or wires.',
            'No manufacturer permission to use a tilted mating/removal technique is inferred.',
            'Failure in this finite search does not prove every assembly impossible or a PCB revision unavoidable.'
        ],pcb_files_unchanged=True,release_ready=False)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(completed=True,trials=sum(len(r['trials']) for r in results),
        clear=sum(t['clear_sampled_path'] for r in results for t in r['trials']),
        unique_poses=sum(r['unique_poses'] for r in results))),flush=True)


if __name__=='__main__':
    main()
