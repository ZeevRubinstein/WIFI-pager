#!/usr/bin/env python3
"""Screen a proposed exact resistor batch without changing the native design.

Initial tolerance, TCR, solder-heat and endurance test limits form an engineering
allowance. Independently tested stresses are not a combined-life guarantee.
"""
import copy
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from check_power import number

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'rev-f/assembly'
NET = ROOT / 'rev-f/electronics/display-integrated.net.xml'
CATALOG = ROOT / 'references/shortlist/resistors'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mpn_resistance(mpn):
    match = re.fullmatch(r'ERA3AEB(\d{3})V', mpn)
    if match:
        return int(match[1][:2]) * 10 ** int(match[1][-1])
    match = re.fullmatch(r'RTT03(\d{4})FTP', mpn)
    if match:
        return int(match[1][:3]) * 10 ** int(match[1][-1])
    if mpn.startswith('0603WAF'):
        code = mpn.removeprefix('0603WAF').removesuffix('T5E')
        assert re.fullmatch(r'\d{3}[\dJ]', code), ('unrecognized Royal code', mpn)
        return int(code[:3]) * 10 ** (-1 if code[-1] == 'J' else int(code[-1]))
    match = re.fullmatch(r'RT0603BRD07(\d+)K(\d*)L', mpn)
    assert match, ('unrecognized Yageo code', mpn)
    return float(match[1] + '.' + (match[2] or '0')) * 1000


def catalog(group):
    path = CATALOG / (group['jlcpcb_code'] + '.html')
    products = []
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', path.read_text(), re.S):
        record = json.loads(raw)
        if record.get('@type') == 'Product':
            products.append(record)
    assert len(products) == 1, ('missing/ambiguous catalog Product', path)
    product = products[0]
    assert product['mpn'] == product['name'] == group['mpn']
    assert product['sku'] == group['jlcpcb_code']
    return {'source': str(path.relative_to(ROOT)), 'sha256': sha(path),
            'mpn': product['mpn'], 'brand': product['brand']['name'],
            'observed_availability': product['offers']['availability'].rsplit('/', 1)[-1],
            'stock_reserved': False, 'factory_acceptance': False}


def validate(proposal, components, applied=False):
    seen, rows = {}, []
    temperature = max(abs(t - proposal['reference_temperature_C']) for t in proposal['temperature_screen_C'])
    assert proposal['temperature_screen_C'] == [-30, 85]
    for group in proposal['groups']:
        family = proposal['families'][group['family']]
        temperature = max(abs(t-family.get('reference_temperature_C', proposal['reference_temperature_C'])) for t in proposal['temperature_screen_C'])
        resistance = number(group['proposed_value'])
        assert abs(mpn_resistance(group['mpn']) - resistance) < 1e-6, ('MPN/value mismatch', group['mpn'])
        assert group['footprint'] == 'Resistor_SMD:R_0603_1608Metric'
        total = family['screen_fraction']
        if resistance <= family.get('low_resistance_threshold_ohm', 0):
            total = family['low_resistance_screen_fraction']
        lower = resistance * (1-family['initial_fraction']) * (1-temperature*family['TCR_ppm_per_C']/1e6)
        upper = resistance * (1+family['initial_fraction']) * (1+temperature*family['TCR_ppm_per_C']/1e6)
        for stress in ('solder_heat', 'endurance'):
            lower = lower * (1-family[stress+'_fraction']) - family[stress+'_ohm']
            upper = upper * (1+family[stress+'_fraction']) + family[stress+'_ohm']
        allocated = [resistance*(1-total), resistance*(1+total)]
        assert allocated[0] <= lower <= upper <= allocated[1], ('total-error allowance too small', group['mpn'])
        evidence = catalog(group)
        for ref in group['designators']:
            assert ref not in seen and ref in components, ('missing/duplicate reference', ref)
            component = components[ref]
            assert component.findtext('value') == group['proposed_value' if applied else 'current_value'], ('stale native value', ref)
            if applied:
                assert component.findtext('./fields/field[@name="MPN"]') == group['mpn'], ('native MPN differs from screened part', ref)
            assert component.findtext('footprint') == group['footprint'], ('native package mismatch', ref)
            seen[ref] = {'nominal': resistance, 'low': allocated[0], 'high': allocated[1], 'tolerance': total}
        rows.append({'designators': group['designators'], 'MPN': group['mpn'],
                     'current_value': group['current_value'], 'proposed_value': group['proposed_value'],
                     'engineering_fraction': total, 'stress_allocation_ohm': [lower, upper],
                     'screen_ohm': allocated, 'catalog': evidence})
    assert set(seen) == set(components), ('resistor coverage mismatch', sorted(set(components)-set(seen)))
    return seen, rows


def calculate(r):
    lo = lambda ref: r[ref]['low']
    hi = lambda ref: r[ref]['high']
    n = lambda ref: r[ref]['nominal']
    for ref, lower, upper in [('R20', 590, 8900), ('R21', 1100, 8000), ('R22', 18000, 72000)]:
        assert lower <= lo(ref) < hi(ref) <= upper, ('charger programming range', ref)
    feedback = [.495*(1+lo('R31')/hi('R32')), .5*(1+n('R31')/n('R32')), .505*(1+hi('R31')/lo('R32'))]
    assert 3 < feedback[0] < feedback[2] < 3.6, 'MCU DC supply range'
    assert feedback[0] >= 3.2, 'Regulator PWM setpoint loses backlight characterization margin'
    def threshold(top, bottom):
        return [2.468*lo(bottom)/(hi(top)+lo(bottom))-.033,
                2.5*n(bottom)/(n(top)+n(bottom)),
                2.532*hi(bottom)/(lo(top)+hi(bottom))+.033]
    hot, cold = threshold('R41','R42'), threshold('R43','R44')
    hot_margin = hot[0] - 4911*1.025*78.02e-6
    cold_margin = 27280*.975*72e-6 - cold[2]
    assert hot_margin > 0 and cold_margin > 0, 'temperature cutoff allowance fails'
    reference_load = 2.532/(lo('R41')+lo('R42')) + 2.532/(lo('R43')+lo('R44'))
    reference_current = (3.2-2.532)/hi('R40')-reference_load
    assert reference_current > 80e-6
    assert 855e3 <= lo('R50') < hi('R50') <= 920e3, 'TUSB320 VBUS detector resistor range'
    # TI TPS22950 table at 19.2k: use its equation's exponent only as a
    # sensitivity estimate for the proposed 19.1k and its total allowance.
    limiter_max = 66*(lo('R80')/19200)**-1.072
    raw = 5.5/lo('R50')*1000 + 5.5/(lo('R7')+lo('R8'))*1000 + .060 + .00005 + .010
    auxiliary = sum(5.5/lo(ref)*1000 for ref in ('R40','R47','R48')) + .010 + .010
    usb = {'reset_mA': limiter_max*1.15+raw,
           'configured_mA': 1720/lo('R21')*1000+auxiliary+raw,
           'suspend_mA': .050+auxiliary+raw}
    assert usb['reset_mA'] < 100 and usb['configured_mA'] < 500 and usb['suspend_mA'] < 2.5
    backlight_max = 4*.62*280/lo('R60')*1.03*1.02
    assert backlight_max < .08
    dividers = {}
    for name, top, bottom in [('battery', 'R5', 'R6'), ('VBUS', 'R7', 'R8')]:
        dividers[name] = [lo(bottom)/(hi(top)+lo(bottom)), n(bottom)/(n(top)+n(bottom)), hi(bottom)/(lo(top)+hi(bottom))]
    return {'PWM_DC_output_V_min_nom_max': feedback,
            'backlight_3p2V_characterization_assumption_met': feedback[0] >= 3.2,
            'LCD_LDO_headroom_V_at_low_PWM_setpoint': feedback[0]-2.8,
            'feedback_divider_nominal_uA': feedback[1]/(n('R31')+n('R32'))*1e6,
            'temperature_hot_margin_V': hot_margin, 'temperature_cold_margin_V': cold_margin,
            'reference_cathode_A_min_at_3p2V_input': reference_current,
            'charge_current_A_min_nom_max': [797/hi('R20'), 890/n('R20'), 975/lo('R20')],
            'charger_input_limit_A_min_nom_max': [1330/hi('R21'), 1525/n('R21'), 1720/lo('R21')],
            'USB_conditional_allocations': usb,
            'limiter_equation_sensitivity_max_before_Q3_allocation_mA': limiter_max,
            'backlight_conditional_upper_A': backlight_max,
            'ADC_divider_ratio_min_nom_max': dividers,
            'scope': 'Conditional DC and budget screen only. IC operating conditions, leakage allocations, NTC envelope, transient/ripple, charging, power-save regulation, thermal and hardware execution remain unqualified.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--applied', action='store_true')
    args = parser.parse_args()
    path = OUT/'resistor-candidates.json'
    proposal = json.loads(path.read_text())
    components = {c.get('ref'): c for c in ET.parse(NET).getroot().findall('./components/comp') if c.get('ref').startswith('R')}
    values, rows = validate(proposal, components, args.applied)
    result = calculate(values)
    faults = []
    ordinary = copy.deepcopy(values)
    for ref in ('R41','R42','R43','R44'):
        ordinary[ref].update(low=ordinary[ref]['nominal']*.96, high=ordinary[ref]['nominal']*1.04)
    try:
        calculate(ordinary)
    except AssertionError as error:
        assert 'temperature cutoff' in str(error)
        faults.append('ordinary 1%/100ppm resistors with 4% total allowance fail hot cutoff')
    else:
        raise AssertionError('Unsafe temperature-divider substitution escaped')
    for label, edit in [
        ('missing resistor group', lambda p: p['groups'].pop()),
        ('wrong package', lambda p: p['groups'][0].update(footprint='Resistor_SMD:R_0805_2012Metric')),
        ('MPN/value mismatch', lambda p: p['groups'][0].update(proposed_value='1k')),
        ('initial tolerance used as total envelope', lambda p: p['families']['yageo_rt_0603_0p1_25ppm'].update(screen_fraction=.001))]:
        broken = copy.deepcopy(proposal)
        edit(broken)
        try:
            validate(broken, components, args.applied)
        except AssertionError:
            faults.append(label)
        else:
            raise AssertionError('Selection fault escaped: '+label)
    files = [path, NET, Path(__file__), ROOT/'rev-f/tools/check_power.py']
    files += [ROOT/f['source'] for f in proposal['families'].values()]
    files += [ROOT/row['catalog']['source'] for row in rows]
    report = {'status': 'conditional_resistor_screen_pass_applied' if args.applied else 'conditional_resistor_screen_pass_not_applied',
              'release_ready': False, 'applied_to_CAD': args.applied, 'references_checked': len(values),
              'exact_MPN_groups': len(rows), 'groups': rows, 'calculations': result,
              'fault_injections_detected': faults, 'limitations': proposal['open'],
              'input_hashes': {str(f.relative_to(ROOT)): sha(f) for f in files}}
    (OUT/'resistor-screen.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ['status','references_checked','exact_MPN_groups','calculations','fault_injections_detected']}, indent=2))


if __name__ == '__main__':
    main()
