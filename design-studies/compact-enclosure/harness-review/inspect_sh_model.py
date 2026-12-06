#!/usr/bin/env python3
"""Inspect the owner-downloaded JST SH housing against frozen PCB datums.

Not a release check: the header reference is KiCad CAD, not the manufacturer's
header model. U4/C4 are manufacturer maximum envelopes, not exact solids.
All generated meshes stay in the local, excluded private-jst-cad directory.
"""
import hashlib
import json
from pathlib import Path

from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.StlAPI import StlAPI_Writer
from OCP.gp import gp_Pnt, gp_Trsf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIVATE = HERE / 'private-jst-cad'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone, path
    assert reader.TransferRoots() > 0
    shape = reader.OneShape()
    assert BRepCheck_Analyzer(shape).IsValid(), path
    return shape


def bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return list(box.Get())


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def transform(shape, matrix):
    tr = gp_Trsf()
    tr.SetValues(*[v for row in matrix for v in row])
    return BRepBuilderAPI_Transform(shape, tr, True).Shape()


def overlap(a, b):
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    assert op.IsDone(), 'CAD Boolean failed'
    return max(0.0, volume(op.Shape()))


def box(x, y, z, width, depth, height):
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), width, depth, height).Shape()


def export(shape, name):
    BRepMesh_IncrementalMesh(shape, .01, False, .1, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    assert writer.Write(shape, str(PRIVATE / (name + '.stl')))


def main():
    native = json.loads((HERE / 'native-connectors.json').read_text())
    quote = json.loads((ROOT / 'design-studies/compact-radio/quotes/2026-12-04-direct/quote-data.json').read_text())
    for vendor, board in native['boards'].items():
        assert sha(ROOT / board['path']) == board['sha256']
    for ref in ('J2', 'U4', 'C4'):
        assert native['boards']['jlc']['connectors'][ref] == native['boards']['pcbway']['connectors'][ref]
    bom = {ref: part['mpn'] for part in quote['parts'] for ref in part['designators']}
    assert bom['U4'] == 'TLV7042DDFR'
    assert bom['C4'] == 'CL10B104KB8NNNC'
    assert bom['J2'] == 'SM02B-SRSS-TB(LF)(SN)'

    housing_path = PRIVATE / 'SHR-02V-S.STEP'
    header_path = ROOT / '.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels/Connector_JST.3dshapes/JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal.step'
    housing, header = load(housing_path), load(header_path)
    hb = bounds(housing)
    assert all(abs(a-b) < 1e-6 for a, b in zip(
        [hb[3]-hb[0], hb[4]-hb[1], hb[5]-hb[2]], [3, 2.8, 5]))

    # Inspection coordinates: native PCB X/Y; H is height away from front PCB.
    # Housing: source Z=-1.1 is the cable end; Z=3.9 is the mating end.
    # Catalog nominal cable end Y = native header rear 3.825 + assembly 6.25.
    cable_end_y = 3.825 + 6.25
    offset_y = cable_end_y - 1.1
    # The two possible up/down registrations are retained, not optimized for a
    # collision-free result. Full 2.8 mm rear height lies at H=.15..2.95.
    poses = {
        'A': [[-1, 0, 0, 31], [0, 0, -1, offset_y], [0, 1, 0, 4.05]],
        'B': [[1, 0, 0, 31], [0, 0, -1, offset_y], [0, -1, 0, -.95]],
    }
    # This library model's upper plastic bounds are Y=-2.475..1.775,
    # versus footprint F.Fab Y=3.825..8.075: shift 5.6 after flipping Y.
    # Its top is 2.96 mm; retain that 0.01 mm discrepancy in the comparison.
    header = transform(header, [[1, 0, 0, 31], [0, -1, 0, 5.6], [0, 0, 1, 0]])
    export(header, 'header-registered-reference')

    obstacles = {}
    # Max body envelope includes TI's allowed 0.15 mm flash per length end.
    # Solder standoff below seating plane remains an explicit sensitivity.
    for solder in (0.0, 0.1):
        suffix = f'solder_{solder:.1f}'
        obstacles['U4_' + suffix] = box(32-1.65/2, 12-3.25/2, 0, 1.65, 3.25, 1.1+solder)
        obstacles['C4_' + suffix] = box(28.25-.9/2, 10.5-1.7/2, 0, .9, 1.7, .9+solder)
    export(obstacles['U4_solder_0.1'], 'U4-maximum-envelope')
    export(obstacles['C4_solder_0.1'], 'C4-maximum-envelope')

    results = {}
    for name, matrix in poses.items():
        shape = transform(housing, matrix)
        export(shape, 'housing-pose-' + name)
        entry = {'bounds_pcb_xy_height_mm': bounds(shape),
                 'mated_overlap_with_KiCad_header_mm3': overlap(shape, header),
                 'travel_screens': {}}
        for step in (.05, .025):
            hits = {}
            for k in range(round(3.1/step)+1):
                travel = k*step
                moving = transform(shape, [[1,0,0,0],[0,1,0,travel],[0,0,1,0]])
                for ref, obstacle in obstacles.items():
                    v = overlap(moving, obstacle)
                    if v > 1e-7:
                        item = hits.setdefault(ref, {'first_sample_travel_mm': travel,
                            'last_sample_travel_mm': travel, 'max_overlap_mm3': 0.0,
                            'mated_overlap_mm3': 0.0})
                        item['last_sample_travel_mm'] = travel
                        item['max_overlap_mm3'] = max(item['max_overlap_mm3'], v)
                        if k == 0: item['mated_overlap_mm3'] = v
            entry['travel_screens'][str(step)] = hits
        results[name] = entry
        export(transform(shape, [[1,0,0,0],[0,1,0,1],[0,0,1,0]]), 'housing-withdrawn-1mm-' + name)

    report = {
        'status': 'INCOMPLETE_REGISTRATION_AND_TOLERANCE_REVIEW_REQUIRED',
        'scope': 'JST SH housing solid against U4/C4 maximum envelopes, both frozen boards',
        'housing_valid_BRep': True, 'housing_source_sha256': sha(housing_path),
        'housing_source_bounds_mm': hb, 'housing_source_volume_mm3': volume(housing),
        'header_reference_sha256': sha(header_path),
        'header_model_is_manufacturer_CAD': False,
        'registration': {'nominal_cable_end_y_mm': cable_end_y,
            'nominal_housing_height_range_mm': [.15, 2.95],
            'header_y_translation_mm': 5.6, 'poses': poses},
        'results': results,
        'PCB_changes': False,
        'pcb_hashes': {v: b['sha256'] for v,b in native['boards'].items()},
        'limitations': [
            'Manufacturer header model and detailed drawing still missing; pose not qualified.',
            'JST housing CAD is simplified and does not guarantee actual product shape/specification.',
            'U4 and C4 are manufacturer maximum envelopes, not exact drafted body/lead solids.',
            'Solder standoff 0/0.1 mm is sensitivity, not a supplier-guaranteed tolerance.',
            'No connector placement tolerances, permissible tilt, wire routing or tool access verified.',
            'Only J2 housing versus U4/C4 is checked here; no whole-enclosure release follows.',
            'JST files and derived model meshes are excluded from sharing/vendor/print packages.',
        ],
        'script_sha256': sha(Path(__file__)),
    }
    (HERE/'sh-solid-review.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'results': results}, indent=2), flush=True)


if __name__ == '__main__':
    main()
