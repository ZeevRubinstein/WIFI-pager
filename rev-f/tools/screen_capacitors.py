#!/usr/bin/env python3
"""Screen exact capacitor candidates against the current native netlist.

This is a component-selection proposal, not a manufacturing release. Samsung's
curves are typical, and multiplying separate AC/DC/temperature reductions does
not turn them into a guaranteed combined-condition model.
"""
import copy
import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'rev-f/assembly'
SOURCES = ROOT / 'references/shortlist/capacitors'
NETLIST = ROOT / 'rev-f/electronics/display-integrated.net.xml'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_model(name):
    path = SOURCES / (name + '.html')
    text = path.read_text()
    match = re.search(r'var datasheetData\s*=\s*', text)
    assert match, ('missing manufacturer graph data', name)
    data, _ = json.JSONDecoder().raw_decode(text[match.end():])
    row = re.search(r'<th scope="row">Value</th>(.*?)</tr>', text, re.S)
    assert row, ('missing manufacturer specification table', name)
    fields = [html.unescape(re.sub('<[^>]+>', '', x)).strip()
              for x in re.findall(r'<td>(.*?)</td>', row[1], re.S)]
    assert len(fields) == 8 and all(fields), ('incomplete manufacturer specs', name)
    capacitance = re.fullmatch(r'([\d.]+)(u|n|p)F', fields[0])
    assert capacitance and fields[3] in ('X5R', 'X7R', 'C0G'), (name, fields)
    dimensions = []
    for field in fields[5:]:
        dimension = re.fullmatch(r'([\d.]+)±([\d.]+)mm', field)
        assert dimension, (name, field)
        dimensions.append(float(dimension[1]) + float(dimension[2]))
    curves = {}
    for graph in data:
        if graph['graphType'] not in ('DCBias', 'ACVolt'):
            continue
        assert len(graph['selectPartsList']) == 1
        series = graph['selectPartsList'][0]
        assert series['partsName'] == name, ('wrong curve identity', name)
        assert len(series['chartList']) == 1
        chart = series['chartList'][0]
        assert chart['asixYOption'] == 'DeltaC', ('wrong curve units', name)
        points = sorted((float(p['x']), float(p['y'])) for p in chart['data'])
        assert len(points) >= 20 and len(set(x for x, _ in points)) == len(points)
        curves[graph['graphType']] = {
            'points': points,
            'temperature_C': series['degC'],
            'frequency_Hz': series.get('dsDcFre'),
            'AC_measurement_Vrms': series.get('dsDcSign'),
        }
    assert set(curves) == {'DCBias', 'ACVolt'}
    return {'model': name, 'nominal_uF': float(capacitance[1]) * {'u': 1, 'n': .001, 'p': .000001}[capacitance[2]],
            'tolerance_fraction': float(fields[1].strip('±%')) / 100,
            'rated_voltage_V': float(fields[2].removesuffix('Vdc')),
            'dielectric': fields[3], 'size': fields[4].split('(')[0],
            'body_max_LWH_mm': dimensions, 'curves': curves, 'source': str(path.relative_to(ROOT))}


def interpolate(points, x):
    assert points[0][0] <= x <= points[-1][0], ('outside curve range', x)
    for a, b in zip(points, points[1:]):
        if a[0] <= x <= b[0]:
            return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
    raise AssertionError(('uninterpolated curve coordinate', x))


def screen(model, voltage):
    assert 0 < voltage < model['rated_voltage_V']
    dc = interpolate(model['curves']['DCBias']['points'], voltage)
    ac = model['curves']['ACVolt']['points']
    # Use the worst typical AC value from 10 mVrms to 1 Vrms. Do not
    # extrapolate below the measured domain or credit positive curve changes.
    ac_loss = min([interpolate(ac, .01), interpolate(ac, 1)] +
                  [y for x, y in ac if .01 <= x <= 1])
    dc_factor, ac_factor = min(1, 1 + dc / 100), min(1, 1 + ac_loss / 100)
    nominal = model['nominal_uF']
    # C0G compensation uses a separate 1% engineering reserve for environmental
    # changes; do not apply the class-II 15% temperature/10% reserve model.
    allowance = .99 if model['dielectric'] == 'C0G' else .85*.90
    estimate = nominal * dc_factor * ac_factor * (1 - model['tolerance_fraction']) * allowance
    return {'voltage_V': voltage, 'typical_DC_change_percent': dc,
            'typical_DC_only_uF': nominal * (1 + dc / 100),
            'typical_AC_floor_change_percent_10mV_to_1V': ac_loss,
            'screened_uF': estimate}


def validate(proposal, components, models, applied=False):
    capacitors = {r for r in components if r.startswith('C')}
    expected_open = set(proposal['unresolved'])
    seen, rows = set(), []
    for group in proposal['groups']:
        model = models[group['model']]
        assert group['mpn'].startswith(group['model']) and len(group['mpn']) == len(group['model']) + 1
        for ref, voltage in group['voltage_by_reference'].items():
            assert ref not in seen and ref not in expected_open, ('duplicate capacitor', ref)
            seen.add(ref)
            part = components[ref]
            assert part['value'] == group['proposed_value' if applied else 'current_value'], ('stale proposal value', ref)
            if applied:
                assert part['mpn'] == group['mpn'], ('native capacitor MPN mismatch', ref)
            assert part['footprint'] == 'Capacitor_SMD:C_' + model['size'] + {'0603': '_1608Metric', '0805': '_2012Metric'}[model['size']], ('package mismatch', ref)
            result = screen(model, voltage)
            target = group.get('screen_minimum_uF')
            result.update({'ref': ref, 'mpn': group['mpn'], 'current_value': part['value'],
                           'proposed_value': group['proposed_value'], 'footprint': part['footprint'],
                           'screen_minimum_uF': target, 'criterion': group['criterion'],
                           'screen_pass': result['screened_uF'] >= target if target else None,
                           'body_max_LWH_mm': model['body_max_LWH_mm']})
            if target:
                assert result['screen_pass'], ('capacitance screen failed', ref, result)
            proposed = re.fullmatch(r'([\d.]+)(u|n|p)', group['proposed_value'])
            assert proposed and abs(float(proposed[1]) * {'u': 1, 'n': .001, 'p': .000001}[proposed[2]] - model['nominal_uF']) < 1e-12, ('proposed value differs from manufacturer', ref)
            rows.append(result)
    assert seen | expected_open == capacitors and not seen & expected_open, ('incomplete capacitor coverage', capacitors - seen - expected_open)
    # TPS63000 specifies a NOMINAL output recommendation of 15 uF.
    # Do not mislabel that number as a guaranteed effective minimum.
    by_ref = {r['ref']: r for r in rows}
    assert by_ref['C32']['proposed_value'] == by_ref['C33']['proposed_value'] == '10u'
    assert 2 * models['CL21A106KAYNNN']['nominal_uF'] >= 15
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--applied', action='store_true')
    args = parser.parse_args()
    proposal_path = OUT / 'capacitor-candidates.json'
    proposal = json.loads(proposal_path.read_text())
    source_manifest = json.loads((SOURCES / 'sources.json').read_text())
    for source in source_manifest:
        assert sha(ROOT / source['path']) == source['sha256'], ('source changed', source['path'])
    tree = ET.parse(NETLIST)
    nets = {(n.get('ref'), n.get('pin')): net.get('name')
            for net in tree.findall('./nets/net') for n in net.findall('node')}
    # Independently pin the supply roles used by the voltage/threshold screen.
    for ref, rail in {'C20': 'VBUS', 'C21': 'VBAT', 'C22': 'VSYS',
                      'C30': 'VSYS', 'C32': '+3V3', 'C33': '+3V3',
                      'C60': '+3V3', 'C61': 'LCD_2V8', 'C64': '+3V3',
                      'C65': 'LCD_LEDA', 'C80': 'VBUS_RAW'}.items():
        assert nets[ref, '1'] == rail and nets[ref, '2'] == 'GND', ('screened supply role changed', ref)
    for ref, a, b in [('C66', 'BL_C1P', 'BL_C1N'), ('C67', 'BL_C2P', 'BL_C2N')]:
        assert nets[ref, '1'] == a and nets[ref, '2'] == b, ('flying capacitor role changed', ref)
    components = {c.get('ref'): {'value': c.findtext('value'), 'footprint': c.findtext('footprint'), 'mpn': c.findtext('./fields/field[@name="MPN"]')}
                  for c in tree.findall('./components/comp')}
    models = {g['model']: load_model(g['model']) for g in proposal['groups']}
    rows = validate(proposal, components, models, args.applied)
    detected = []
    for name, mutate in [
        ('missing capacitor', lambda p: p['groups'][0]['voltage_by_reference'].pop('C80')),
        ('incorrect package', lambda p: p['groups'][0].update(model='CL21B105KBFNNN', mpn='CL21B105KBFNNNE')),
        ('10u substitution loses supply margin', lambda p: p['groups'][2].update(model='CL21A106KAYNNN', mpn='CL21A106KAYNNNE')),
        ('1u substitution loses backlight input margin', lambda p: next(g for g in p['groups'] if 'C64' in g['voltage_by_reference']).update(model='CL21B105KBFNNN', mpn='CL21B105KBFNNNE')),
    ]:
        bad = copy.deepcopy(proposal)
        mutate(bad)
        try:
            validate(bad, components, models, args.applied)
        except AssertionError:
            detected.append(name)
        else:
            raise AssertionError(('fault not detected', name))
    old_supply = screen(models['CL21A106KAYNNN'], 4.5)
    inputs = [Path(__file__), proposal_path, NETLIST, SOURCES / 'sources.json'] + [ROOT / s['path'] for s in source_manifest]
    report = {'status': 'conditional_component_screen_pass_applied_to_CAD' if args.applied else 'conditional_component_screen_pass_not_applied_to_CAD', 'release_ready': False,
              'applied_to_CAD': args.applied,
              'scope': __doc__.strip(), 'assumptions': proposal['screen_assumptions'],
              'capacitor_count': len(rows) + len(proposal['unresolved']), 'screened_count': len(rows),
              'unresolved': proposal['unresolved'], 'proposed_value_changes': [r for g in proposal['groups'] if g['current_value'] != g['proposed_value'] for r in rows if r['ref'] in g['voltage_by_reference']],
              'rows': rows, 'rejected_10u_candidate_on_4p5V_supplies': old_supply,
              'TPS63000_output': {'nominal_uF': 20, 'nominal_recommendation_uF': 15,
                                  'pair_screened_uF_at_3p6V': sum(r['screened_uF'] for r in rows if r['ref'] in ('C32', 'C33')),
                                  'scope': 'Nominal recommendation met; transient/stability/ESR validation remains open. The 15uF figure is not an effective minimum in SLVS520C.'},
              'fault_injections_detected': detected,
              'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in inputs}}
    (OUT / 'capacitor-screen.json').write_text(json.dumps(report, indent=2) + '\n')
    lines = ['# Capacitor selection screen', '',
             ('Exact selections are applied to the current schematic and component board variants. ' if args.applied else 'Selection proposal; CAD/BOM are unchanged. ') + 'Both suppliers must accept the exact parts. This is not a guarantee of circuit stability or a measured capacitance result.', '',
             'All 32 capacitor positions are covered by eleven exact MPNs. C34 uses 39pF C0G with the 56k/10k regulator divider. '
             'C21/C22/C30 need 22uF candidates for the chosen conservative supply screen; C64 needs a 2.2uF candidate for the 1uF input-capacitance screen. '
             'All four changes retain the existing 0805 pad pattern. Complete enclosure clearance must include the listed maximum heights.', '',
             '## Method and limits', '', *['- ' + x for x in proposal['screen_assumptions']], '',
             '## Per-component results', '',
             '| Reference | Candidate MPN | Current / proposed | Voltage | Screened uF | Target uF | Max height mm |',
             '|---|---|---|---:|---:|---:|---:|']
    for row in rows:
        lines.append(f"| {row['ref']} | {row['mpn']} | {row['current_value']} / {row['proposed_value']} | {row['voltage_V']:g} | {row['screened_uF']:.5g} | {row['screen_minimum_uF'] if row['screen_minimum_uF'] is not None else 'Nominal bypass only'} | {row['body_max_LWH_mm'][2]:.2f} |")
    lines += ['', 'The TPS63000 output pair remains 20uF nominal, satisfying TI\'s 15uF nominal recommendation. '
              f"Its combined screening estimate is {report['TPS63000_output']['pair_screened_uF_at_3p6V']:.3f}uF at 3.6V; stability and transients remain a bench acceptance item.", '',
              '## Next integration work', '',
              '- Complete populated-package, leakage and circuit stability qualification.',
              '- Review combined voltage/temperature/AC behavior, ESR, leakage, aging and regulator load steps on the first article.',
              '- Confirm stock, attrition and exact supply through both factory quotes. Catalog identity is not accepted procurement.', '',
              'Sources and source hashes are in [sources.json](../../references/shortlist/capacitors/sources.json); '
              'machine-readable selections and individual circuit criteria are in [capacitor-candidates.json](capacitor-candidates.json). '
              'Run `python3 rev-f/tools/screen_capacitors.py` to reproduce the calculations and four fault-detection checks.', '']
    (OUT / 'CAPACITOR-SCREEN.md').write_text('\n'.join(lines))
    print(json.dumps({k: report[k] for k in ('status', 'capacitor_count', 'screened_count', 'unresolved', 'fault_injections_detected')}, indent=2))


if __name__ == '__main__':
    main()
