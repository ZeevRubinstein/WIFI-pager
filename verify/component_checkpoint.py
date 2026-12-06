#!/usr/bin/env python3
"""Check the current component-integrated boards without relabeling old proofs.

The complete pre-change EDA/tool/BOM snapshot remains separately hash verified.
New component fields are covered by fresh native/schematic/BOM checks; the new
board checker establishes that all other serialized PCB material is unchanged.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(firmware_run, output):
    evidence = set()
    def read(relative):
        path = ROOT/relative
        evidence.add(path)
        data = json.loads(path.read_text())
        for category in ['input_hashes','inputs_sha256','output_hashes','source_hashes']:
            for name, expected in data.get(category, {}).items():
                assert sha(ROOT/name) == expected, ('stale current evidence', relative, category, name)
        return data
    before = ROOT/'verify/runs/2026-12-04-component-integration/before'
    baseline = json.loads((before/'manifest.json').read_text())
    for name, h in baseline['files'].items():
        assert sha(before/name) == h, ('historical baseline changed', name)
    evidence.add(before/'manifest.json')
    records = {}
    for name in ['power','control','usb','display','component-footprints','usb-budget']:
        report = read('rev-f/electronics/'+name+'-check.json')
        assert report['release_ready'] is False
        if name=='power':assert report['erc_violations']==0
        if name=='control':assert report['ERC_errors']==report['ERC_warnings']==0
        records[name]={'status':report['status'],'inputs_current':True,
                       'faults_detected':len(report.get('fault_injections_detected',[]))}
    resistor = read('rev-f/assembly/resistor-screen.json')
    capacitor = read('rev-f/assembly/capacitor-screen.json')
    assert resistor['applied_to_CAD'] and capacitor['applied_to_CAD']
    assert resistor['references_checked']==46 and capacitor['screened_count']==32 and not capacitor['unresolved']
    assert resistor['calculations']['backlight_3p2V_characterization_assumption_met']
    records['component_screens']={'resistors':46,'capacitors':32,
        'PWM_DC_output_V_min_nom_max':resistor['calculations']['PWM_DC_output_V_min_nom_max'],
        'combined_stress_and_physical_qualification':False}
    bom = read('rev-f/assembly/bom-draft.json')
    bom_check = read('rev-f/assembly/bom-check.json')
    assert bom['order']['fabricated_pcbs']==bom['order']['assembled_pcbs']==5
    assert bom['counts']['unselected_pcba_line_items']==bom['counts']['unselected_pcba_placements']==0
    records['BOM']={**bom['counts'],'accepted_supplier_quotes':0,'confirmed_delivered_total_usd':None}
    records['current_boards']={}
    for vendor in ['jlc','pcbway']:
        read('rev-f/electronics/component-integration/'+vendor+'-build.json')
        report=read('rev-f/electronics/component-integration/'+vendor+'-check.json')
        assert report['status']=='component_batch_native_parity_connectivity_and_DRC_pass'
        assert report['connected_nets']==107 and report['DRC_violations']==report['DRC_unconnected_items']==0
        assert report['physical_material_unchanged'] and report['pad_geometry_unchanged']
        assert report['selected_package_envelopes']['count']==79
        records['current_boards'][vendor]={
            'board':report['board'],'connected_nets':107,'DRC_violations':0,'DRC_unconnected_items':0,
            'physical_material_unchanged':True,'selected_package_envelopes_within_courtyards':79,
            'supply_segments_flagged_for_review':len(report['supply_segments_flagged']),
            'physical_SI_current_thermal_and_factory_acceptance':False}
    for name in ['layout','enclosure']:
        report=read('rev-f/mechanical/'+name+'-check.json')
        assert 'pass' in report['status'] and report['release_ready'] is False
        records['mechanical_'+name]={'status':report['status'],'inputs_current':True,
                                    'full_populated_case_and_physical_fit':False}
    run=firmware_run.resolve()
    firmware=read(str((run/'report.json').relative_to(ROOT)))
    assert firmware['status']=='pass' and firmware['source_unchanged']
    for f,h in firmware['source_hashes_after'].items():
        if not f.endswith('.md'):assert sha(ROOT/f)==h,('firmware changed',f)
    for f,meta in firmware['artifacts'].items():assert sha(run/f)==meta['sha256']
    for name in ['image-validation','host-clock-check','host-sleep-check','host-power-check','host-off-check','host-key-check']:
        report=read(str((run/(name+'.json')).relative_to(ROOT)))
        assert report['status']=='pass'
    records['firmware']={'status':'build_image_LCD_USB_off_and_key_host_checks_pass',
        'application_bytes':firmware['artifacts']['firmware.bin']['bytes'],
        'application_sha256':firmware['artifacts']['firmware.bin']['sha256'],'hardware_run':False}
    evidence.update([Path(__file__),ROOT/'verify/hardware_checkpoint.py',ROOT/'rev-f/electronics/Pager-F.pdf',
                     ROOT/'rev-f/assembly/BOM-DRAFT.md',ROOT/'rev-f/assembly/CAPACITOR-SCREEN.md'])
    result={'checked_at':datetime.now(timezone.utc).isoformat(),
            'status':'component_integration_evidence_current_release_incomplete','release_ready':False,
            'checks':records,'historical_baseline':{'snapshot':str(before.relative_to(ROOT)),
                'files_hash_verified':len(baseline['files']),'scope':'Historical proofs are preserved; new component proofs supersede their schematic/BOM freshness claims.'},
            'scope':__doc__.strip(),
            'remaining':['Power/current/drop/thermal/EMI and USB layout review',
                         'Factory stackup, parts, stencil/assembly and exact five-board quotes at both vendors',
                         'Exact panel, protected battery, probe/harness and compact populated enclosure',
                         'Final CAM/CPL/assembly/test packages and costs of five complete units delivered to Israel',
                         'Physical power, RF, display, 16-hour battery and <=5-second paging acceptance'],
            'evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(evidence)}}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'evidence_files':len(evidence),'checks':records},indent=2))
