#!/usr/bin/env python3
"""Nominal external alignment using both owner-downloaded JST SH solids.

Models remain intact. Pin/housing interior overlap is reported, not removed.
This is not tolerance, elastic mating or whole-enclosure qualification.
"""
import json
from datetime import datetime, timezone

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, bounds, volume, transform, export, box, overlap


def intersection_parts(a, b):
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    assert op.IsDone()
    shape = op.Shape()
    e = TopExp_Explorer(shape, TopAbs_SOLID)
    parts = []
    while e.More():
        q = e.Current()
        parts.append({'bounds_mm': bounds(q), 'volume_mm3': volume(q)})
        e.Next()
    return shape, parts


def main():
    native = json.loads((HERE/'native-connectors.json').read_text())
    for vendor, board in native['boards'].items():
        assert sha(ROOT/board['path']) == board['sha256'], vendor
    for ref in ('J2', 'U4', 'C4'):
        assert native['boards']['jlc']['connectors'][ref] == native['boards']['pcbway']['connectors'][ref]
    assert native['boards']['jlc']['connectors']['J2']['position'] == [31, 5.5]
    hp, sp = PRIVATE/'SM02B-SRSS-TB.STEP', PRIVATE/'SHR-02V-S.STEP'
    header, housing = load(hp), load(sp)

    # Native PCB X/Y, H positive outward from the front surface.
    # Header source plastic rear/front Z=-.355..3.895 matches F.Fab
    # Y=3.825..8.075. Plastic seating plane source Y=.305 gives H=0;
    # the simplified metal terminals extend to H=-.01, reported explicitly.
    header_matrix = [[1,0,0,31], [0,0,1,4.18], [0,1,0,-.305]]
    header = transform(header, header_matrix)
    export(header, 'JST-SH-header-registered')
    # Cavity back is Y=5.075. Cavity H=.45..2.55 matches the
    # housing tongue's source Y=-3.55..-1.45. This establishes height;
    # do not force the cable housing top to the header's 2.95 mm top.
    poses = {
        'A': [[-1,0,0,31], [0,0,-1,8.975], [0,1,0,4.0]],
        'B': [[1,0,0,31], [0,0,-1,8.975], [0,-1,0,-1.0]],
    }
    result = {}
    for name, matrix in poses.items():
        moving = transform(housing, matrix)
        common, parts = intersection_parts(moving, header)
        export(moving, 'JST-SH-housing-registered-'+name)
        export(common, 'JST-SH-pair-intersection-'+name)
        # Report how much intersection lies outside the physical contact-pin
        # ranges. We never cut or shrink either source model for this check.
        outside = []
        for part in parts:
            x0,y0,h0,x1,y1,h1 = part['bounds_mm']
            in_contact = any(x0 >= x-.100001 and x1 <= x+.100001 for x in (30.5,31.5))
            in_contact &= y0 >= 5.074999 and y1 <= 6.825001 and h0 >= 1.649999 and h1 <= 2.130001
            if not in_contact: outside.append(part)
        result[name] = {
            'bounds_mm': bounds(moving), 'header_total_intersection_mm3': volume(common),
            'header_intersections': parts,
            'intersection_outside_contact_pin_regions_mm3': sum(p['volume_mm3'] for p in outside),
        }
    assert result['A']['intersection_outside_contact_pin_regions_mm3'] > .65
    assert result['B']['intersection_outside_contact_pin_regions_mm3'] < 1e-7
    assert len(result['B']['header_intersections']) == 2
    # B aligns the housing's entrance holes with the actual pin mouths and
    # side guides. The remaining two overlaps start 0.3 mm behind those
    # mouths, inside the simplified solid where the contact passages stop.
    assert all(p['bounds_mm'][1] >= 5.374999 for p in result['B']['header_intersections'])
    selected = transform(housing, poses['B'])
    obstacles = {
        'U4_body_no_solder': box(31.175,10.375,0,1.65,3.25,1.1),
        'U4_body_0.1_solder': box(31.175,10.375,0,1.65,3.25,1.2),
        'C4_0.1_solder': box(27.8,9.65,0,.9,1.7,1.0),
    }
    travel_results = {}
    for step in (.05,.025):
        hits = {}; samples=[]
        for k in range(round(3.1/step)+1):
            travel=k*step
            moved=transform(selected,[[1,0,0,0],[0,1,0,travel],[0,0,1,0]])
            row={'travel_mm':travel}
            for ref,obstacle in obstacles.items():
                v=overlap(moved,obstacle);row[ref]=v
                if v>1e-7:
                    hit=hits.setdefault(ref,{'first_sample_mm':travel,'last_sample_mm':travel,'maximum_mm3':0})
                    hit['last_sample_mm']=travel;hit['maximum_mm3']=max(hit['maximum_mm3'],v)
            samples.append(row)
        travel_results[str(step)]={'hits':hits,'samples':samples}
    # Keep mated header intersections visible rather than declaring them zero.
    report={
        'status':'NOMINAL_EXTERNAL_REGISTRATION_ONLY_NOT_RELEASED',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'header_source_sha256':sha(hp), 'housing_source_sha256':sha(sp),
        'pcb_hashes':{v:b['sha256'] for v,b in native['boards'].items()},
        'header_matrix':header_matrix, 'housing_matrices':poses,
        'header_bounds_mm':bounds(header), 'nominal_external_alignment_pose':'B',
        'registration_basis':{
            'plastic_seating_plane_source_y_mm':.305,
            'header_metal_lowest_H_mm':-.01,
            'native_header_plastic_Y_mm':[3.825,8.075],
            'internal_cavity_back_Y_mm':5.075,
            'cavity_height_H_mm':[.45,2.55],
            'cable_housing_H_mm':[.10,2.90],
            'native_J2_signal_pad_centers':[[30.5,3.5],[31.5,3.5]],
            'model_signal_tail_centers':[[30.5,3.525],[31.5,3.525]],
            'tail_to_pad_center_delta_y_mm':.025,
            'source_model_has_simplified_contact_passages':True,
        },
        'poses':result, 'straight_withdrawal':travel_results,
        'limitations':[
            'Nominal external registration does not qualify manufacturing tolerances, press fit or elastic behavior.',
            'Two nonzero header-pin/housing interior intersections remain explicitly recorded. No source geometry was deleted to obtain a fit pass.',
            'U4 and C4 remain maximum envelopes, not exact solids or guaranteed physical collision proofs.',
            'Header detailed 2D drawing is still required to confirm seating/coplanarity/tolerances.',
            'The nominal solid has touching guide surfaces; a collision-free tilted extraction path has not been established.',
            'No PCB, production firmware, BOM, R2 plastics or supplier files changed.',
        ],
        'script_sha256':sha(__import__('pathlib').Path(__file__)),
    }
    (HERE/'sh-pair-review.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'poses':result,
                      'withdrawal_hits':{k:v['hits'] for k,v in travel_results.items()}},indent=2),flush=True)


if __name__=='__main__':
    main()
