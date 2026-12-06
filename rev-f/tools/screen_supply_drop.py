#!/usr/bin/env python3
"""Conditional DC copper screen on the current, unchanged native supplier board.

Native physical adjacency establishes the route. A resistance-weighted shortest
path counts complete track items and full via barrels. This can overcount copper
length at overlaps, but omits pads, solder, connectors, ground return and silicon;
therefore it is NOT a bound on total circuit resistance or a thermal qualification.
Parallel routes and actual branch current division are not solved. Listed load
currents are independent scenarios, never simultaneous measured operating points.
"""
import argparse
import hashlib
import heapq
import json
import math
from pathlib import Path

import pcbnew as pcb
from check_routes import physical_graph, uid, pads
from check_power_routes import width_inventory

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT / 'rev-f/electronics'
OUT = EDA / 'supply-drop-screen'
RHO20 = 1.724e-8  # Assumed annealed-copper resistivity, ohm metre at 20 C.
ALPHA = .00393   # Assumed linear temperature coefficient, /K.
SCENARIOS_A = [.1, .35, .65, 1.0]
PATHS = [
    ('VBUS_RAW', 'J3.A4', 'U10.B1'),
    ('VBUS', 'U10.B2', 'U2.13'),
    ('VBAT', 'J1.1', 'U2.2'),
    ('VSYS', 'U2.10', 'U3.5'),
    ('+3V3', 'U3.1', 'U1.3'),
    ('+3V3', 'U3.1', 'U7.1'),
    ('+3V3', 'U3.1', 'U9.13'),
    ('+3V3', 'U3.1', 'M1.1'),
    ('+3V3', 'C3.1', 'U1.3'),
    ('VBUS', 'C20.1', 'U2.13'),
    ('VBAT', 'C21.1', 'U2.2'),
    ('VSYS', 'C22.1', 'U2.10'),
    ('+3V3', 'C64.1', 'U9.13'),
    ('LCD_2V8', 'U7.5', 'J4.44'),
    ('LCD_2V8', 'U7.5', 'J4.43'),
    ('LCD_2V8', 'U7.5', 'J4.42'),
    ('LCD_2V8', 'U7.5', 'J4.16'),
    ('LCD_2V8', 'U7.5', 'J4.11'),
    ('LCD_2V8', 'U7.5', 'J4.10'),
    ('LCD_2V8', 'U7.5', 'J4.9'),
    ('LCD_LEDA', 'U9.8', 'J4.50'),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rho(temp_c):
    assert 20 <= temp_c <= 100, 'Outside admitted material-model range'
    return RHO20 * (1 + ALPHA * (temp_c - 20))


def trace_r(length_mm, width_mm, thickness_um, temp_c):
    assert length_mm >= 0 and width_mm > 0 and thickness_um > 0
    return rho(temp_c) * length_mm / (width_mm * thickness_um * 1e-6)


def via_r(length_mm, finished_hole_mm, plating_um, temp_c):
    assert length_mm > 0 and finished_hole_mm > 0 and plating_um > 0
    radius = finished_hole_mm * .5e-3
    plated = plating_um * 1e-6
    area = math.pi * ((radius + plated)**2 - radius**2)
    return rho(temp_c) * length_mm * 1e-3 / area


def shortest(graph, weights, start, end):
    todo = [(weights[start], start)]
    best = {start: weights[start]}
    previous = {}
    while todo:
        cost, current = heapq.heappop(todo)
        if cost > best[current]:
            continue
        if current == end:
            path = [end]
            while path[-1] != start:
                path.append(previous[path[-1]])
            return cost, list(reversed(path))
        for other in sorted(graph[current]):
            candidate = cost + weights[other]
            if candidate < best.get(other, math.inf):
                best[other], previous[other] = candidate, current
                heapq.heappush(todo, (candidate, other))
    raise ValueError('No physically connected route')


def self_checks():
    # Golden dimensions calculated in SI: 10 mm / (1 mm x 35 um).
    assert math.isclose(trace_r(10, 1, 35, 20), .004925714285714286, rel_tol=1e-12)
    assert math.isclose(via_r(1.2, .2, 20, 20), .0014966352103114230, rel_tol=1e-12)
    assert math.isclose(trace_r(10, 1, 35, 80) / trace_r(10, 1, 35, 20), 1.2358)
    graph = {'s': {'a', 'b'}, 'a': {'s', 't'}, 'b': {'s', 'c'},
             'c': {'b', 't'}, 't': {'a', 'c'}}
    assert shortest(graph, {'s': 0, 'a': 8, 'b': 1, 'c': 2, 't': 0}, 's', 't') == (3, ['s', 'b', 'c', 't'])
    try:
        trace_r(10, 0, 35, 20)
    except AssertionError:
        pass
    else:
        raise AssertionError('Zero-width copper was accepted')
    return ['SI trace golden value', 'annular via golden value', 'temperature scaling',
            'lower-resistance route chosen over fewer hops', 'zero width rejected']


def main(vendor, stage):
    tests = self_checks()
    source = EDA / f'Pager-F-{stage}-{vendor}-candidate.kicad_pcb'
    proof_path = (EDA / f'component-integration/{vendor}-check.json' if stage == 'components'
                  else EDA / f'routing-work/current-supply/{vendor}/check.json')
    proof = json.loads(proof_path.read_text())
    assert sha(source) == proof['input_hashes'][str(source.relative_to(ROOT))]
    assert proof['DRC_violations'] == proof['DRC_unconnected_items'] == 0
    assert proof['connected_nets'] == 107
    board = pcb.LoadBoard(str(source))
    items, graph, _ = physical_graph(board)
    power_path = EDA / 'power-check.json'
    power = json.loads(power_path.read_text())['calculations']
    pwm_min = power['PWM_DC_output_V_min_nom_max'][0]
    thickness = {'jlc': 1.1212, 'pcbway': 1.21}[vendor]
    nominal_inner = {'jlc': 17.5, 'pcbway': 35}[vendor]
    models = [
        {'name': 'nominal_20C', 'outer_copper_um': 35, 'inner_copper_um': nominal_inner,
         'width_fraction': 1, 'plating_um': 20, 'via_length_mm': thickness, 'temperature_C': 20},
        {'name': 'thin_hot_sensitivity', 'outer_copper_um': 20,
         'inner_copper_um': 10 if vendor == 'jlc' else 20,
         'width_fraction': .8, 'plating_um': 15, 'via_length_mm': thickness * 1.1,
         'temperature_C': 80},
    ]
    results = []
    for model in models:
        weights = {}
        for key, item in items.items():
            if item.Type() == pcb.PCB_TRACE_T:
                copper = model['outer_copper_um'] if item.GetLayer() in [pcb.F_Cu, pcb.B_Cu] else model['inner_copper_um']
                weights[key] = trace_r(pcb.ToMM(item.GetLength()), pcb.ToMM(item.GetWidth()) * model['width_fraction'], copper, model['temperature_C'])
            elif item.Type() == pcb.PCB_VIA_T:
                weights[key] = via_r(model['via_length_mm'], pcb.ToMM(item.GetDrillValue()), model['plating_um'], model['temperature_C'])
            else:
                weights[key] = 0.0  # Explicitly excluded pad, solder and plane resistance.
        paths = []
        for net, first, last in PATHS:
            source_pad, end_pad = pads(board, first)[0], pads(board, last)[0]
            assert source_pad.GetNetname() == end_pad.GetNetname() == net, (first, last, 'pin/net mismatch')
            resistance, route = shortest(graph, weights, uid(source_pad), uid(end_pad))
            assert all(items[k].GetNetname() == net for k in route)
            row = {'net': net, 'from': first, 'to': last,
                   'selected_copper_subtotal_ohm': resistance,
                   'conditional_drop_mV_by_current_A': {str(i): resistance * i * 1000 for i in SCENARIOS_A},
                   'trace_length_mm': sum(pcb.ToMM(items[k].GetLength()) for k in route if items[k].Type() == pcb.PCB_TRACE_T),
                   'via_count': sum(items[k].Type() == pcb.PCB_VIA_T for k in route),
                   'path_uuids': route,
                   'largest_copper_contributions': [{'uuid': k, 'ohm': weights[k], 'layer': board.GetLayerName(items[k].GetLayer())}
                        for k in sorted(route, key=lambda k: -weights[k])[:3]]}
            if first == 'U3.1' and last in ['U1.3', 'U9.13']:
                minimum = 3.0 if last == 'U1.3' else 3.2
                margin = pwm_min - minimum
                row['conditional_rail_threshold'] = {'load_voltage_reference_V': minimum,
                    'PWM_DC_source_min_V': pwm_min, 'available_copper_drop_mV_before_other_losses': margin * 1000,
                    'current_A_using_entire_margin': margin / resistance,
                    'scope': 'No reserve for ground return, source regulation, ripple or transients. The backlight 3.2V is the existing conditional current-screen assumption.'}
            paths.append(row)
        # Disconnect one native endpoint in the in-memory graph; labels still match.
        endpoint = uid(pads(board, 'U1.3')[0])
        cut_graph = {k: set(v) - {endpoint} for k, v in graph.items()}
        cut_graph[endpoint] = set()
        try:
            shortest(cut_graph, weights, uid(pads(board, 'U3.1')[0]), endpoint)
        except ValueError:
            pass
        else:
            raise AssertionError('Disconnected MCU endpoint was accepted')
        results.append({'model': model, 'paths': paths})
    _, flagged = width_inventory(board)
    for row in flagged:
        row['selected_path_membership'] = sorted({p['from'] + ' -> ' + p['to'] for result in results for p in result['paths'] if row['uuid'] in p['path_uuids']})
    inputs = [source, proof_path, power_path, Path(__file__), ROOT / 'rev-f/tools/check_routes.py', ROOT / 'rev-f/tools/check_power_routes.py']
    report = {'status': 'conditional_copper_screen_complete_not_hardware_acceptance', 'vendor': vendor, 'stage': stage,
              'release_ready': False, 'scope': __doc__.strip(), 'board_unchanged': sha(source) == proof['input_hashes'][str(source.relative_to(ROOT))],
              'material_assumptions': {'rho20_ohm_m': RHO20, 'alpha_per_K': ALPHA,
                  'note': 'Sensitivity values are engineering assumptions, not factory-accepted thickness/etch/plating limits or achieved temperatures.'},
              'load_scenarios_A': SCENARIOS_A, 'results': results,
              'flagged_long_narrow_segments': flagged,
              'self_checks_pass': tests + ['native MCU endpoint disconnect rejected in both models'],
              'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'remaining': ['Assign actual branch load envelopes and solve shared-route and ground-return drops',
                            'Correct high-resistance routes after compact component positions are fixed',
                            'Qualify fabrication copper/etch/plating, local loops and source regulation',
                            'Measure voltage, transients and thermal behavior on physical hardware']}
    OUT.mkdir(exist_ok=True)
    suffix = '' if stage == 'components' else '-widened'
    (OUT / f'{vendor}{suffix}.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'vendor': vendor, 'checks': report['self_checks_pass'], 'flagged_segments': len(flagged),
        'selected_paths': [{k: p[k] for k in ['from', 'to', 'selected_copper_subtotal_ohm', 'conditional_drop_mV_by_current_A']}
                           for p in results[-1]['paths'][:8]]}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor', choices=['jlc', 'pcbway'], required=True)
    parser.add_argument('--stage', choices=['components', 'supply'], default='components')
    args = parser.parse_args()
    main(args.vendor, args.stage)
