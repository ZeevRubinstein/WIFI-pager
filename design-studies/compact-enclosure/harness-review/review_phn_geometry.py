"""Inspect the approved PHNR-02-H solid at fixed J1 datums.

Two independently described registrations are retained because the simplified
JST solids disagree by 0.1 mm between guide and contact-opening alignment.
No candidate is selected; contact-region overlap is classified, never hidden.
All source-derived meshes and figures remain in the owner-only directory.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, transform, bounds, volume, box, overlap
from probe_connector_paths import solid, common_solid, cube

OUT = PRIVATE / 'phn-review'
REPORT = HERE / 'phn-geometry-review.json'
TOL = 0.001  # mm^3: declared before running independent STEP/mesh comparisons.


def save(shape, name):
    path = OUT / (name + '.stl')
    BRepMesh_IncrementalMesh(shape, .005, False, .05, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    assert writer.Write(shape, str(path))
    # Do not round global PCB coordinates through binary STL float32 before
    # classifying coplanar guide surfaces. Preserve OCC's native doubles.
    vertices, faces = [], []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face_s(explorer.Current())
        location = TopLoc_Location()
        triangle = BRep_Tool.Triangulation_s(face, location)
        base = len(vertices)
        for i in range(1, triangle.NbNodes()+1):
            point = triangle.Node(i).Transformed(location.Transformation())
            vertices.append([point.X(),point.Y(),point.Z()])
        for i in range(1, triangle.NbTriangles()+1):
            indices = [base+j-1 for j in triangle.Triangle(i).Get()]
            if face.Orientation() == TopAbs_REVERSED:
                indices.reverse()
            faces.append(indices)
        explorer.Next()
    mesh = trimesh.Trimesh(vertices=np.asarray(vertices,dtype=np.float64),faces=faces,process=True)
    assert mesh.is_volume and mesh.is_watertight, path
    assert abs(mesh.volume - volume(shape)) < TOL, path
    return mesh


def main():
    OUT.mkdir(exist_ok=True, mode=0o700)
    native = json.loads((HERE / 'native-connectors.json').read_text())
    ph = json.loads((HERE / 'ph-pair-review.json').read_text())
    protected_file = ROOT / 'simulation/coupled-evaluation/actual-board/active-loads/spi-fifo-review/protected-before.json'
    protected = json.loads(protected_file.read_text())
    for p, digest in protected.items():
        assert sha(ROOT / p) == digest, p
    for vendor, board in native['boards'].items():
        assert sha(ROOT / board['path']) == board['sha256'], vendor
    for ref in ('J1', 'R70', 'R71'):
        assert native['boards']['jlc']['connectors'][ref] == native['boards']['pcbway']['connectors'][ref]
    source = PRIVATE / 'PHNR-02-H.STEP'
    header_source = PRIVATE / 'S2B-PH-SM4-TB.STEP'
    resistor_source = ROOT / '.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels/Resistor_SMD.3dshapes/R_0603_1608Metric.step'
    inputs = [source, header_source, resistor_source, HERE/'native-connectors.json', HERE/'ph-pair-review.json', HERE/'sources/JST-KR-PHN-family-20261206.pdf', Path(__file__)]
    before = {str(p.relative_to(ROOT)): sha(p) for p in inputs}
    raw = load(source)
    h = transform(load(header_source), ph['header_matrix'])
    h_mesh = save(h, 'unchanged-header')
    h_solid = solid(h_mesh)
    # Reference catalogue length 9.6 from header rear X=39.3 gives cable
    # end X=48.9. Source cable end Z=-3.125, mating tip Z=+3.125.
    # Opening centres source X=-1.35/+0.65, Y=.9. Native pins Y=40.75/42.75.
    # Guide fit: source tongue bottom -1.4 -> header floor .7, source
    # roof 2.1 -> header roof 4.2, ears upper 1.25 -> groove roof 3.35.
    # Contact opening fit instead aligns source Y=.9 to pin H=3.1.
    registrations = {'guide_aligned': 2.1, 'contact_opening_aligned': 2.2}
    pin_regions = [solid(cube([3.90002, .50002, .50002], [44., y, 3.1])) for y in (40.75, 42.75)]
    obstacles = {}
    for ref, cy in [('R70', 41.75), ('R71', 45.)]:
        obstacles[ref+'_nominal_library'] = transform(load(resistor_source), [[0,1,0,49.5],[-1,0,0,cy],[0,0,1,0]])
        for top in (.55, .65):
            obstacles[f'{ref}_maximum_box_top_{top:g}'] = box(49.05, cy-.85, 0, .9, 1.7, top)
    obstacle_meshes = {k: save(v, k) for k,v in obstacles.items()}
    obs = {k: solid(v) for k,v in obstacle_meshes.items()}
    results, crosschecks = [], []
    for name, height in registrations.items():
        for lift in (0., .1):
            # Lift is sensitivity of the complete mated pair, not a changed
            # footprint or guaranteed solder/connector mounting tolerance.
            matrix = [[0,0,-1,45.775],[1,0,0,42.1],[0,1,0,height+lift]]
            plug = transform(raw, matrix)
            mesh = save(plug, name+f'-pair-lift-{lift:g}')
            moving_base = solid(mesh)
            hh = h_solid.translate([0,0,lift])
            regions = [r.translate([0,0,lift]) for r in pin_regions]
            rows = []
            for k in range(201):
                travel = k*.025
                moving = moving_base.translate([travel,0,0])
                common, total = common_solid(moving, hh)
                outside = common
                for region in regions:
                    outside = outside - region
                row = {'travel_mm':travel, 'header_total_mm3':total,
                       'header_outside_pin_regions_mm3':max(0.,outside.volume())}
                row.update({key: common_solid(moving, value)[1] for key,value in obs.items()})
                rows.append(row)
            keys = ['header_outside_pin_regions_mm3', *obs]
            hits = {}
            for key in keys:
                positives = [r for r in rows if r[key] > 1e-6]
                if positives:
                    peak = max(positives,key=lambda r:r[key])
                    hits[key] = {'first_sample_mm':positives[0]['travel_mm'], 'last_sample_mm':positives[-1]['travel_mm'],
                                 'max_overlap_mm3':peak[key], 'peak_at_mm':peak['travel_mm']}
            entry = {'registration':name,'pair_lift_mm':lift,'matrix':matrix,'bounds_mm':bounds(plug),
                     'mated':rows[0], 'hits':hits,'rows':rows}
            results.append(entry)
            # Independent OpenCascade STEP evaluation: mated pair and each
            # resistor case's peak plus a nonintersecting start pose.
            hh_brep = transform(h,[[1,0,0,0],[0,1,0,0],[0,0,1,lift]])
            expected = rows[0]['header_total_mm3']
            measured = overlap(plug, hh_brep)
            crosschecks.append({'case':name,'lift':lift,'target':'header_mated','mesh_mm3':expected,'step_mm3':measured,'difference_mm3':abs(expected-measured)})
            for key, obstacle in obstacles.items():
                if key in hits:
                    first = hits[key]['first_sample_mm']
                    times = {0.,hits[key]['peak_at_mm'],first,max(0.,first-.025)}
                else:
                    times = {0.,2.5,5.}
                for travel in sorted(times):
                    moved = transform(plug,[[1,0,0,travel],[0,1,0,0],[0,0,1,0]])
                    measured = overlap(moved,obstacle)
                    expected = rows[round(travel/.025)][key]
                    crosschecks.append({'case':name,'lift':lift,'target':key,'travel_mm':travel,
                                        'mesh_mm3':expected,'step_mm3':measured,'difference_mm3':abs(expected-measured)})
    assert max(r['difference_mm3'] for r in crosschecks) < TOL
    assert all(sha(ROOT/p)==digest for p,digest in before.items())
    assert all(sha(ROOT/p)==digest for p,digest in protected.items())
    report = {'status':'CANDIDATE_INSPECTION_NOT_ASSEMBLY_RELEASE','timestamp':datetime.now(timezone.utc).isoformat(),
        'source_bounds_mm':bounds(raw),'source_volume_mm3':volume(raw),'inputs':before,
        'protected_files_verified':len(protected),'pcb_hashes':{v:b['sha256'] for v,b in native['boards'].items()},
        'contact_and_guide_height_disagreement_mm':.1,'results':results,'crosschecks':crosschecks,
        'mesh_precision':'Native OpenCascade double vertices; binary STL is inspection output only.',
        'superseded_screen':'private-jst-cad/phn-review/initial-float32-screen retains registered-STL rounding that falsely flagged 5.13e-6 mm3 at a translated coplanar guide.',
        'independent_comparison_tolerance_mm3':TOL,'maximum_comparison_difference_mm3':max(r['difference_mm3'] for r in crosschecks),
        'limitations':['Simplified manufacturer CAD is not a guaranteed tolerance model.',
            'Guide and contact-mouth alignments disagree; neither is a qualified assembly datum.',
            'Contact-overlap classification does not erase overlap or qualify electrical engagement.',
            'Reference resistor solid and maximum boxes are not exact Uniohm detailed shapes.',
            'Rigid straight travel sampled at .025mm; not every possible trajectory, tolerance, elasticity or handling force.',
            'No wires, terminals, full enclosure, alternate PHNR-02C-H geometry or physical assembly qualified.',
            'No PCB, production firmware, quoted BOM, old plastics or simulation-model change.']}
    REPORT.write_text(json.dumps(report,indent=2)+'\n')
    for entry in results:
        print(json.dumps({k:entry[k] for k in ['registration','pair_lift_mm','bounds_mm','mated','hits']}),flush=True)
    print('CROSSCHECKS',len(crosschecks),'MAX_DIFFERENCE',report['maximum_comparison_difference_mm3'],'PROTECTED',len(protected))


if __name__ == '__main__':
    main()
