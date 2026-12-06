#!/usr/bin/env python3
"""Intact owner-downloaded PH solids at frozen native PCB datums.

Nominal external geometry study, not a tolerance/assembly release.
Source CAD and derived meshes remain in the excluded private directory.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, bounds, volume, transform, export, box, overlap
from register_sh_pair import intersection_parts


def main():
    native = json.loads((HERE/'native-connectors.json').read_text())
    for vendor, board in native['boards'].items():
        assert sha(ROOT/board['path']) == board['sha256'], vendor
    for ref in ('J1', 'R70', 'R71'):
        assert native['boards']['jlc']['connectors'][ref] == native['boards']['pcbway']['connectors'][ref]
    assert native['boards']['jlc']['connectors']['J1']['position'] == [42.5, 41.75]
    hp, sp = PRIVATE/'S2B-PH-SM4-TB.STEP', PRIVATE/'PHR-2.STEP'
    h0, s0 = load(hp), load(sp)
    # Header plastic footprint: source Z=9.4..17, X=3.95..11.85.
    # Native F.Fab: X=39.3..46.9, Y=37.8..45.7. H is outward
    # from the PCB front; source plastic Y=0 defines nominal H=0.
    # Source metal extends to H=-0.1; preserve and report it.
    hm = [[0,0,1,29.9],[-1,0,0,49.65],[0,1,0,0]]
    # Housing insertion tongue bottom Y=.975 fits header floor H=.7.
    # Its central key top Y=5.075 fits the header's H=5.0 recess
    # with .2 nominal top clearance; side roof at H=4.2 is touching.
    # Contact-mouth centres Y=3.375 map to header pin H=3.1.
    # Source Z=+3.425 is the mating tip, -3.425 the cable end.
    # Catalog assembled length 9.6: rear X=39.3 -> cable end X=48.9.
    sm = [[0,0,-1,45.475],[1,0,0,44],[0,1,0,-.275]]
    header, housing = transform(h0,hm), transform(s0,sm)
    common, pieces = intersection_parts(header,housing)
    export(header,'JST-PH-header-registered')
    export(housing,'JST-PH-housing-registered')
    if volume(common)>1e-9: export(common,'JST-PH-pair-intersection')
    # Inspect localization without subtracting from or repairing source solids.
    outside = []
    for p in pieces:
        x0,y0,h0b,x1,y1,h1 = p['bounds_mm']
        in_pin = any(y0>=y-.250001 and y1<=y+.250001 for y in (40.75,42.75))
        in_pin &= x0>=42.049999 and x1<=45.950001 and h0b>=2.849999 and h1<=3.350001
        if not in_pin: outside.append(p)
    # A pin-centred upside-down alternative is retained as an interference
    # control. It cannot fit the key/roof geometry; never select by minimum
    # total overlap alone.
    wrong = transform(s0,[[0,0,-1,45.475],[-1,0,0,39.5],[0,-1,0,6.475]])
    wrong_common, wrong_pieces = intersection_parts(header,wrong)
    export(wrong,'JST-PH-housing-upside-down-control')
    obstacles = {}
    # Exact BOM 0603 Uniohm maximum body dimensions, plus explicit 0/.1
    # solder-standoff sensitivity. This is not a placement tolerance model.
    for ref,y in [('R70',41.75),('R71',45.0)]:
        for solder in (0.0,.1):
            obstacles[f'{ref}_solder_{solder:.1f}'] = box(49.05,y-.85,0,.9,1.7,.55+solder)
    sweeps = {}
    for step in (.05,.025):
        hits, samples = {}, []
        for k in range(round(5.0/step)+1):
            travel=k*step
            moved=transform(housing,[[1,0,0,travel],[0,1,0,0],[0,0,1,0]])
            row={'travel_mm':travel}
            for ref, obstacle in obstacles.items():
                v=overlap(moved,obstacle);row[ref]=v
                if v>1e-7:
                    hit=hits.setdefault(ref,{'first_sample_mm':travel,'last_sample_mm':travel,'maximum_mm3':0})
                    hit['last_sample_mm']=travel;hit['maximum_mm3']=max(hit['maximum_mm3'],v)
            samples.append(row)
        sweeps[str(step)]={'hits':hits,'samples':samples}
    report={
        'status':'NOMINAL_PH_PAIR_REVIEW_NOT_RELEASED',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'source_hashes':{p.name:sha(p) for p in (hp,sp,PRIVATE/'PHR-2.pdf',PRIVATE/'S2B-PH-SM4-TB.pdf')},
        'pcb_hashes':{v:b['sha256'] for v,b in native['boards'].items()},
        'header_matrix':hm,'housing_matrix':sm,
        'header_bounds_mm':bounds(header),'housing_bounds_mm':bounds(housing),
        'source_volumes_mm3':{'header':volume(header),'housing':volume(housing)},
        'registration_basis':{'native_header_F_Fab_XY_mm':[39.3,37.8,46.9,45.7],
            'housing_cable_end_X_mm':48.9,'housing_mating_tip_X_mm':42.05,
            'pin_height_H_mm':3.1,'tongue_floor_H_mm':.7,
            'housing_lowest_H_mm':.3,'header_metal_lowest_H_mm':-.1,
            'housing_key_top_H_mm':4.8,'header_key_recess_top_H_mm':5.0},
        'pair_intersection_mm3':volume(common),'pair_intersection_pieces':pieces,
        'intersection_outside_contact_regions_mm3':sum(p['volume_mm3'] for p in outside),
        'upside_down_control':{'bounds_mm':bounds(wrong),'intersection_mm3':volume(wrong_common),'pieces':wrong_pieces},
        'drawing_review':{
            'PHR-2':'KRD-08268-5 R0, 2024-02-29, nominal 5.8 x 4.5 x 6.85 mm; unspecified L<=3 mm +/-0.3, L>3 mm +/-0.4.',
            'S2B-PH-SM4-TB':'KRD-34594-4 R0, 2024-02-29, nominal width 7.9, height 5.5; width +/-0.5, other unspecified dimensions +/-0.3.',
            'STEP_revision_equivalence_to_2024_drawings':'Not established; dimensions alone do not establish equivalence.'},
        'straight_withdrawal':sweeps,
        'limitations':[
            'Intact simplified STEP pair; any contact-passage/guide intersections remain reported, never removed.',
            'R70/R71 are maximum body boxes, not exact manufactured solids; 0/.1 mm solder height is sensitivity.',
            'No worst-case connector placement/part tolerance stack, elastic mating, force or tilt/removal qualification.',
            'Source header metal extends .1 mm below nominal plastic datum; supplied placement/coplanarity needs confirmation.',
            'J4, motor, enclosure, wires, terminals, access and full harness assembly are not covered by this focused sweep.',
            'No PCB, BOM, production firmware or R2 plastic geometry changes; no print or production release.'],
        'script_sha256':sha(Path(__file__)),
    }
    (HERE/'ph-pair-review.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','header_bounds_mm','housing_bounds_mm','pair_intersection_mm3','pair_intersection_pieces','intersection_outside_contact_regions_mm3']},indent=2))
    print(json.dumps({k:v['hits'] for k,v in sweeps.items()},indent=2),flush=True)


if __name__=='__main__':main()
