#!/usr/bin/env python3
"""Compare front-area packaging candidates without changing the verified PCB.

This is a geometric study, not an RF, cable, populated-PCB or enclosure release.
The 15 mm metal-envelope screen does not model fields, hands or plastic loading.
"""
import copy
import hashlib
import json
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'rev-f/mechanical'))
from layout import derive, validate_contact


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def front_metrics(config):
    p = config['panel']
    w, h = (config['case'][k] for k in ['width', 'height'])
    active_area = math.prod(p['active_size'])
    for n in range(1, 5):
        x, y = config['anchors']['K'+str(n)]['xy']
        assert 3.2 + config['case']['wall'] <= x <= w-3.2-config['case']['wall']
        assert 3.2 + config['case']['wall'] <= y <= h-3.2-config['case']['wall']
        # Face aperture projected against the complete glass envelope.
        px, py, _ = p['origin']; pw, ph, _ = p['size']
        assert x+3.2 <= px or x-3.2 >= px+pw or y+3.2 <= py or y-3.2 >= py+ph
    validate_contact(config)
    return {'case_front_mm':[w,h], 'active_area_mm2':active_area,
            'active_front_percent':100*active_area/(w*h),
            'front_area_mm2':w*h, 'nominal_fold_wall_gap_mm':w-config['case']['wall']-derive(config)['outer_fold_x']-.05,
            'existing_panel_contact_geometry_preserved':True,
            'key_apertures_clear_nominal_panel_and_walls':True}


def main():
    source = ROOT/'rev-f/mechanical/layout.json'
    baseline = json.loads(source.read_text())
    compact = copy.deepcopy(baseline)
    compact['case'].update(width=70.5, height=55.5)
    compact['panel']['origin'][0] = 2.0
    for n,x in enumerate([14,28,42,56],1):
        compact['anchors']['K'+str(n)]['xy'] = [x,50.5]
    # These front datums deliberately do not pretend that the old PCB/pack
    # positions remain usable. No native board or production layout is emitted.
    a, b = front_metrics(baseline), front_metrics(compact)
    b['front_area_reduction_percent'] = 100*(1-b['front_area_mm2']/a['front_area_mm2'])
    b['native_PCB_placed_or_routed'] = False
    b['external_antenna_required_for_this_study'] = True
    # Existing left-facing MINI antenna: module origin X=11.75, boundary
    # local Y=-5.20, transformed to X=6.55. This screening distance is XY only.
    antenna_edge = baseline['anchors']['U1']['xy'][0]-5.20
    assert abs(antenna_edge-6.55)<1e-9
    metal_gaps = {'baseline_panel':baseline['panel']['origin'][0]-antenna_edge,
                  'baseline_pack_reservation':baseline['battery_envelope']['origin'][0]-antenna_edge,
                  'narrowed_panel_at_X8':8-antenna_edge,
                  'compact_panel_at_X2':2-antenna_edge}
    assert min(metal_gaps['baseline_panel'],metal_gaps['baseline_pack_reservation'])>=15
    assert metal_gaps['narrowed_panel_at_X8']<15
    # An existing proof must not be silently re-used after any compactness edit.
    boards = [ROOT/f'rev-f/electronics/Pager-F-components-{v}-candidate.kicad_pcb' for v in ['jlc','pcbway']]
    report = {
        'status':'front_geometry_study_complete_RF_and_populated_layout_unqualified',
        'release_ready':False, 'baseline':a, 'compact_external_antenna_concept':b,
        'MINI_antenna_to_selected_metal_X_gaps_mm':metal_gaps,
        'rejected_shortcut':'Moving the display to X=8 with the current integrated antenna leaves only 1.45 mm projected clearance; it does not satisfy the 15 mm manufacturer recommendation.',
        'compact_front_datums':{'case_mm':[70.5,55.5], 'panel_origin_mm':compact['panel']['origin'],
                                'keys_mm':[compact['anchors']['K'+str(n)]['xy'] for n in range(1,5)]},
        'radio_candidates':[
            {'MPN':'ESP32-S3-MINI-1U-N8','JLC_code':'C2980299','connector':'W.FL / MHF III',
             'assembly_stock':'not verified','decision':'Does not directly mate to the off-the-shelf Taoglas U.FL antennas; no substitution applied.'},
            {'MPN':'ESP32-S3-WROOM-1U-N8','JLC_code':'C2980297',
             'catalog_identity_url':'https://jlcpcb.com/partdetail/3401549-ESP32_S3_WROOM_1UN8/C2980297',
             'assembly_stock':'not verified','decision':'Candidate for a U.FL antenna route; obtain exact manufacturer drawing and re-audit module pins, footprint, height and assembly.'},
            {'MPN':'FXP75.07.0045B','JLC_code':'C6625182','connector':'U.FL / MHF I',
             'nominal_size_mm':[5.9,4.1,.24], 'nominal_cable_length_mm':45,
             'manufacturer_url':'https://www.taoglas.com/product/atom-fxp75-2-4ghz-flex-super-micro-pcb-antenna/',
             'datasheet_url':'https://www.taoglas.com/datasheets/FXP75.07.0045B.pdf',
             'datasheet_review':'Web PDF text only, SPE-13-8-067-F; mechanical drawing not visually verified or retained locally. Public curl failed DNS.',
             'source_discrepancy':'Product page states 2.5 dBi/45%; current PDF table states 0.84 dBi/36.3%. Resolve test conditions and actual supplied revision before RF acceptance.',
             'dated_price_observations':{'date':'2026-12-04','JLC_stock':0,'JLC_estimated_unit_USD':10.9502,
                 'JLC_url':'https://jlcpcb.com/partdetail/Taoglas-FXP75_070045B/C6625182',
                 'DigiKey_stock':1598,'DigiKey_unit_USD_quantity_1':7.04,
                 'DigiKey_url':'https://www.digikey.com/en/products/detail/taoglas-limited/FXP75-07-0045B/4503578',
                 'scope':'Web observations, not held stock or delivered Israel quotes. Final fitting, not PCB reflow.'},
             'decision':'Research alternative only. Case placement, cable bend/retention, metal clearance, closed-case RF and both procurement paths are unqualified.'}
        ],
        'manufacturer_RF_guidance':{'url':'https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/pcb-layout-design.html',
            'checked':'2026-12-04','housing_clearance_recommendation_mm':15,
            'scope':'The current larger case only passes the two listed metal-envelope X-distance screens. Neither this study nor previous board DRC qualifies enclosed RF.'},
        'remaining':['Obtain current exact WROOM/antenna drawings and both supplier stock/price acceptance',
                     'Select protected battery, thermistor and harness with actual dimensions',
                     'Place all components, antenna/coax, keys, motor and screws in common 3D datums',
                     'Reroute and regenerate vendor-specific evidence after any module/layout change',
                     'Measure closed-case Wi-Fi with hand and body loading; compare paging latency/current'],
        'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,ROOT/'rev-f/mechanical/layout.py',Path(__file__),*boards]},
    }
    im=Image.new('RGB',(1600,930),'#f3f5f7');d=ImageDraw.Draw(im)
    fontfile='/System/Library/Fonts/Supplemental/Arial.ttf'
    def text(x,y,s,n=24,color='#172c3b'):
        d.text((x,y),s,font=ImageFont.truetype(fontfile,n),fill=color)
    text(42,24,'PAGER / COMPACT FRONT STUDY',34)
    text(42,74,'Same 2.4-inch screen and text size. The compact concept needs a new radio/PCB layout.',22)
    scale=8
    for x0,c,title,metrics in [(42,baseline,'Current engineering candidate',a),(850,compact,'Compact external-antenna concept',b)]:
        y0=173;w,h=(c['case'][k] for k in ['width','height'])
        text(x0,126,title,25)
        d.rounded_rectangle((x0,y0,x0+w*scale,y0+h*scale),radius=24,fill='#d7dee5',outline='#33475b',width=3)
        px,py,_=c['panel']['origin'];pw,ph,_=c['panel']['size'];ax,ay=c['panel']['active_offset'];aw,ah=c['panel']['active_size']
        d.rectangle((x0+px*scale,y0+py*scale,x0+(px+pw)*scale,y0+(py+ph)*scale),fill='#adb7c2')
        d.rectangle((x0+(px+ax)*scale,y0+(py+ay)*scale,x0+(px+ax+aw)*scale,y0+(py+ay+ah)*scale),fill='#173339')
        for i,line in enumerate(['Agent X requests access','to the data grid','','Enable       Prevent']):
            text(x0+(px+ax+1.5)*scale,y0+(py+ay+3+i*5)*scale,line,22,'#edf6e9')
        for n in range(1,5):
            x,y=c['anchors']['K'+str(n)]['xy'];xx,yy=x0+x*scale,y0+y*scale
            d.rounded_rectangle((xx-24,yy-24,xx+24,yy+24),radius=6,fill='#40586d')
            text(xx-6,yy-13,str(n),22,'white')
        text(x0,640,f'{w:g} x {h:g} mm   |   {metrics["active_front_percent"]:.1f}% active pixels',24)
    text(42,698,'Current: native PCB connectivity verified.',23)
    text(42,735,'RF and assembled fit still need physical testing.',22)
    text(850,698,f'{b["front_area_reduction_percent"]:.1f}% less front area; no smaller text.',23)
    text(850,735,'Antenna, populated fit and routing remain open.',22)
    text(42,816,'Not a manufacturing drawing or a claim that the compact device fits or operates.',24,'#8d4a13')
    text(42,861,'The existing PCB, schematics and shell files are unchanged by this study.',21,'#596978')
    im.save(HERE/'compact-front-comparison.png')
    report['output_hashes']={'design-studies/compact-front-comparison.png':sha(HERE/'compact-front-comparison.png')}
    (HERE/'compact-layout-study.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'baseline':a,'compact_concept':b,'native_boards_unchanged':True},indent=2))


if __name__=='__main__':main()
