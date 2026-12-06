#!/usr/bin/env python3
"""Independently compare the component batch, native copper and purchasing BOM.

No routing or footprints may change in this stage. Full current/thermal, factory
and populated-enclosure acceptance remains outstanding despite clean DRC.
"""
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import pcbnew as pcb
from sexpr import parse, dump, child, children
from check_routes import pad_snapshot, check_groups
from check_route_candidate import connectivity
from check_bom import validate as validate_bom
from check_power_routes import width_inventory, path_metrics
from component_values import resistor_bounds

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'component-integration'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def physical_material(path):
    tree = parse(path.read_text())
    for item in tree:
        if isinstance(item, list) and item and item[0] == 'footprint':
            # Only Value and MPN text are permitted to differ. Keep every pad,
            # drill, model, graphic, courtyard, reference, position and layer.
            item[:] = [x for x in item if not (isinstance(x, list) and x
                       and x[0] == 'property' and x[1] in ['Value', 'MPN'])]
    return dump(tree)


def native_parity(root, board):
    components = {c.get('ref'): c for c in root.findall('./components/comp')
                  if c.find('./property[@name="exclude_from_board"]') is None}
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    assert set(fps)-set(components) == {'H1','H2','H3'}
    assert not set(components)-set(fps)
    nets = {(n.get('ref'), n.get('pin')): net.get('name') for net in root.findall('./nets/net') for n in net.findall('node')}
    pins = 0
    for ref, c in components.items():
        fp = fps[ref]
        assert fp.GetValue() == c.findtext('value'), ('value mismatch', ref)
        assert fp.GetFieldByName('MPN').GetText() == c.findtext('./fields/field[@name="MPN"]'), ('MPN mismatch', ref)
        assert str(fp.GetFPID().GetLibNickname())+':'+str(fp.GetFPID().GetLibItemName()) == c.findtext('footprint'), ('package mismatch', ref)
        assert bool(fp.GetAttributes() & pcb.FP_DNP) == (c.find('./property[@name="dnp"]') is not None), ('DNP mismatch', ref)
        for pad in fp.Pads():
            if not pad.GetNumber():
                assert not pad.GetNetname()
                continue
            wanted = nets[ref, pad.GetNumber()]
            assert pad.GetNetname() == wanted, ('pin net mismatch', ref, pad.GetNumber(), pad.GetNetname(), wanted)
            pins += 1
    return {'native_footprints': len(fps), 'schematic_components_on_board': len(components), 'pad_assignments': pins}


def selected_envelopes(path, root, bom):
    assembly = ROOT/'rev-f/assembly'
    resistors = json.loads((assembly/'resistor-screen.json').read_text())
    capacitors = json.loads((assembly/'capacitor-screen.json').read_text())
    for report in [resistors, capacitors]:
        assert report['applied_to_CAD'] is True
        for f,h in report['input_hashes'].items():
            assert sha(ROOT/f) == h, ('stale part qualification', f)
    fractions = {ref: row['engineering_fraction'] for row in resistors['groups'] for ref in row['designators']}
    cap_rows = {row['ref']: row for row in capacitors['rows']}
    fps = {next(p[2] for p in children(f,'property') if p[1]=='Reference'):f
           for f in children(parse(path.read_text()),'footprint')}
    rows = []
    for selected in bom['passive_selections']['parts']:
        for ref in selected['designators']:
            if ref.startswith('R'):
                assert selected['engineering_tolerance_fraction'] == fractions[ref], ('analysis allowance differs from screened family',ref)
            dims = cap_rows[ref]['body_max_LWH_mm'] if ref.startswith('C') else selected['body_max_LWH_mm']
            length = selected.get('overall_length_max_mm', dims[0])
            fp = fps[ref]
            edges = [g for g in fp if isinstance(g,list) and g and g[0] in ['fp_rect','fp_line'] and child(g,'layer')[1]=='F.CrtYd']
            assert edges, ('missing courtyard',ref)
            points = [(float(v[1]),float(v[2])) for g in edges for v in [child(g,'start'),child(g,'end')]]
            bounds = [min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)]
            assert bounds[0] <= -length/2 and bounds[2] >= length/2 and bounds[1] <= -dims[1]/2 and bounds[3] >= dims[1]/2, ('selected package exceeds courtyard',ref,dims,bounds)
            rows.append({'ref':ref,'MPN':selected['mpn'],'body_max_LWH_mm':dims,
                         'overall_length_max_mm':length,'within_existing_courtyard':True})
    assert len(rows)==79
    r=resistor_bounds(root)['R31']
    c=cap_rows['C34']
    tau=[r['low']*c['screened_uF']*1e-6,r['high']*39e-12*1.05*1.01]
    assert 1.98e-6 <= tau[0] < tau[1] <= 2.42e-6, ('compensation allowance outside10% engineering target',tau)
    return {'selected_positions':rows,'count':len(rows),'C34_R31_time_constant_s_screen':tau,
            'scope':'Maximum selected package envelopes fit existing rectangular courtyard bounds; heights recorded, not checked against the assembled case. Feedforward tolerance is an engineering screen, not measured loop stability.'}


def check(vendor):
    source = EDA/('Pager-F-complete-'+vendor+'-candidate.kicad_pcb')
    target = EDA/('Pager-F-components-'+vendor+'-candidate.kicad_pcb')
    netlist = EDA/'display-integrated.net.xml'
    build_path = WORK/(vendor+'-build.json')
    build = json.loads(build_path.read_text())
    for category in ['input_hashes', 'output_hashes']:
        for path, h in build[category].items():
            assert sha(ROOT/path) == h, ('stale component integration', path)
    assert physical_material(source) == physical_material(target), 'Non-field PCB material changed'
    before, board = pcb.LoadBoard(str(source)), pcb.LoadBoard(str(target))
    assert pad_snapshot(before) == pad_snapshot(board), 'Physical pad/net geometry changed'
    root = ET.parse(netlist).getroot()
    parity = native_parity(root, board)
    groups, _ = check_groups(board)
    nets, planes = connectivity(board)
    assert all(n['connected'] for n in nets), 'Open copper net'
    drc_path = WORK/(vendor+'-drc.json')
    command = [str(ROOT/'.tools/eda/KiCad/KiCad.app/Contents/MacOS/kicad-cli'),
               'pcb','drc','--format','json','--exit-code-violations','-o',str(drc_path),str(target)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout+result.stderr
    drc = json.loads(drc_path.read_text())
    assert not drc['violations'] and not drc['unconnected_items']
    bom_path = ROOT/'rev-f/assembly/bom-draft.json'
    bom = json.loads(bom_path.read_text())
    for path, h in bom['input_hashes'].items():
        assert sha(ROOT/path) == h, ('stale BOM', path)
    purchasing = validate_bom(bom, board)
    assert purchasing['unselected_pcba_placements'] == 0
    envelopes = selected_envelopes(target,root,bom)
    faults = []
    for label, ref, field, value in [('wrong compensation capacitor','C34','value','3.9p'),
                                    ('wrong divider part','R32','mpn','0603WAF1003T5E')]:
        broken = copy.deepcopy(root)
        element = broken.find('./components/comp[@ref="'+ref+'"]/'+('value' if field=='value' else 'fields/field[@name="MPN"]'))
        element.text = value
        try:
            native_parity(broken, board)
        except AssertionError:
            faults.append(label)
        else:
            raise AssertionError('Part integration fault escaped: '+label)
    widths, flagged = width_inventory(board)
    paths = path_metrics(board)
    inputs = [source,target,netlist,build_path,bom_path,Path(__file__),
              ROOT/'rev-f/tools/check_routes.py',ROOT/'rev-f/tools/check_route_candidate.py',
              ROOT/'rev-f/tools/check_bom.py',ROOT/'rev-f/tools/check_power_routes.py',ROOT/'rev-f/tools/sexpr.py',
              ROOT/'rev-f/tools/component_values.py',ROOT/'rev-f/assembly/resistor-screen.json',ROOT/'rev-f/assembly/capacitor-screen.json',
              target.with_suffix('.kicad_pro'),target.with_suffix('.kicad_dru')]
    report = {'status':'component_batch_native_parity_connectivity_and_DRC_pass', 'release_ready':False,
              'vendor':vendor, 'board':str(target.relative_to(ROOT)), 'scope':__doc__.strip(),
              'physical_material_unchanged':True, 'pad_geometry_unchanged':True, 'parity':parity,
              'DRC_violations':0, 'DRC_unconnected_items':0, 'connected_nets':len(nets),
              'regulator_groups':groups, 'ground_planes':planes, 'purchasing':purchasing,
              'selected_package_envelopes':envelopes,
              'track_segments_by_layer':dict(Counter(board.GetLayerName(t.GetLayer()) for t in board.GetTracks() if t.Type()==pcb.PCB_TRACE_T)),
              'vias':sum(t.Type()==pcb.PCB_VIA_T for t in board.GetTracks()),
              'supply_widths':widths, 'supply_segments_flagged':flagged, 'selected_supply_paths':paths,
              'fault_injections_detected':faults,
              'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
              'output_hashes':{str(drc_path.relative_to(ROOT)):sha(drc_path)}}
    (WORK/(vendor+'-check.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(vendor, json.dumps({k:report[k] for k in ['status','DRC_violations','connected_nets','purchasing']}), flush=True)


if __name__ == '__main__':
    for vendor in ['jlc','pcbway']:
        check(vendor)
