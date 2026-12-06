#!/usr/bin/env python3
"""Create supplier-specific USB trace plans from a shared top-layer corridor."""
import hashlib
import json
from pathlib import Path
from shapely.geometry import LineString
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT/'rev-f/electronics/routing-work/usb'


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    data = json.loads((WORK/'input.json').read_text())
    center = json.loads((WORK/'centerline.json').read_text())
    assert center['source_sha256'] == data['source_sha256']
    line = LineString(center['points'])
    pads = {p['label']: p for p in data['pads']}
    for vendor, width in [('jlc', .2906), ('pcbway', .254)]:
        pitch = width + .2
        offset = pitch/2
        dp = [list(p) for p in line.offset_curve(offset, join_style='mitre').coords]
        dm = [list(p) for p in line.offset_curve(-offset, join_style='mitre').coords]
        assert len(dp) == len(dm) == len(center['points'])
        assert abs(LineString(dp).length-LineString(dm).length) < .001
        traces = []
        def route(net, points, name, w=width):
            points = [pads[p]['xy'] if isinstance(p, str) else p for p in points]
            traces.append({'net': net, 'points': points, 'width_mm': w, 'purpose': name, 'layer': 'F.Cu'})
        route('USB_DP', dp, 'coupled trunk D+')
        route('USB_DM', dm, 'coupled trunk D-')
        route('USB_DP', ['D1.5', [52.74, 41.5], [52.74-(41.5-dp[0][1]), dp[0][1]], dp[0]], 'ESD D+ escape')
        route('USB_DM', ['D1.3', [50.5, 43], [50.5, 41.7], [50.5-(41.7-dm[0][1]), dm[0][1]], dm[0]], 'ESD D- escape')
        route('USB_DP', [dp[-1], [24.825+(dp[-1][1]-11.3), dp[-1][1]], 'R11.1'], 'D+ resistor fanout')
        route('USB_DM', [dm[-1], [24.825+(13-dm[-1][1]), dm[-1][1]], 'R10.1'], 'D- resistor fanout')
        route('USB_DM', ['J3.B7', [51.25, 43.8], [51.26, 43.79], 'D1.3'], 'reversed connector D-')
        route('USB_DM', ['J3.A7', [52.25, 43.7], [51.95, 43.4], [51.66, 43.4], 'D1.3'], 'connector D-')
        route('USB_DP', ['J3.A6', [51.75, 45.65], [52.05, 45.95], [52.45, 45.95], [52.75, 45.65], 'J3.B6'], 'connector D+ join')
        route('USB_DP', ['J3.B6', [52.75, 44.0], [53.6, 43.15], [53.6, 42.86], 'D1.5'], 'connector D+ to ESD')
        route('USB_DM_MCU', ['R10.2', [22.9, 13], [21.9, 12], 'U1.23'], 'D- MCU escape', .2)
        route('USB_DP_MCU', ['R11.2', [21.45, 11.3], 'U1.24'], 'D+ MCU escape', .2)
        # Balance the two connector orientations around zero total skew. The
        # unequal short connector branches cannot both have identical delay;
        # retain their measured residual instead of claiming an exact match.
        by_purpose = {t['purpose']: t for t in traces}
        length = lambda purpose: LineString(by_purpose[purpose]['points']).length
        dp_common = sum(length(p) for p in ['coupled trunk D+', 'ESD D+ escape',
            'D+ resistor fanout', 'D+ MCU escape', 'connector D+ to ESD'])
        dm_common = sum(length(p) for p in ['coupled trunk D-', 'ESD D- escape',
            'D- resistor fanout', 'D- MCU escape'])
        extra_dm = dp_common+.5*length('connector D+ join')-dm_common-.5*(length('connector D-')+length('reversed connector D-'))
        wanted = length('D- resistor fanout')+extra_dm
        def tuning(y): return [dm[-1], [25.8, y-.3], [25.5, y], [24.825, y], pads['R10.1']['xy']]
        low, high = 13.85, 16.0
        assert LineString(tuning(low)).length <= wanted <= LineString(tuning(high)).length
        for _ in range(50):
            middle = (low+high)/2
            if LineString(tuning(middle)).length < wanted: low = middle
            else: high = middle
        by_purpose['D- resistor fanout']['points'] = tuning((low+high)/2)
        # A through-via's copper radius is added by native keepout checking.
        # The 0.305 mm expansion reserves the In1 antipad clearance plus 5 um.
        keepout = unary_union([LineString(t['points']).buffer(t['width_mm']/2+.305, quad_segs=8) for t in traces])
        regions = list(keepout.geoms) if keepout.geom_type == 'MultiPolygon' else [keepout]
        report = {'vendor': vendor, 'status': 'USB_route_plan_requires_native_checks', 'release_ready': False,
                  'source_sha256': data['source_sha256'], 'signal_layer': 'F.Cu', 'reference_layer': 'In1.Cu',
                  'main_pair_width_mm': width, 'main_pair_gap_mm': .2, 'traces': traces,
                  'via_keepout_outlines': [list(p.exterior.coords)[:-1] for p in regions],
                  'via_keepout_scope': 'No new vias through the USB reference corridor; pads/tracks/pours remain governed by native rules',
                  'whole_copper_skew_screen_mm': 1.5,
                  'skew_screen_scope': 'Engineering screen for both connector orientations; not a published device limit or compliance result',
                  'nominal_impedance_source': 'rev-f/electronics/stackup-evidence.json',
                  'factory_stackup_accepted': False,
                  'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [WORK/'input.json', WORK/'centerline.json',
                      Path(__file__), ROOT/'rev-f/tools/plan_usb_corridor.py', ROOT/'rev-f/electronics/stackup-evidence.json']}}
        (WORK/(vendor+'-plan.json')).write_text(json.dumps(report, indent=2)+'\n')
        print(vendor, 'main paired length', LineString(dp).length, 'width/gap', width, .2)


if __name__ == '__main__': main()
