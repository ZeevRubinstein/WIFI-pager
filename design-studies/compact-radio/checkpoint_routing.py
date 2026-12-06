#!/usr/bin/env python3
"""Bind current compact routing checks and preserve independent prior deliverables."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'routing';EDA=HERE/'electronics'
RUN=ROOT/'verify/runs/2026-12-04-compact-routing'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    files={Path(__file__)};reports={}
    for name in ['native-audit.json','geometry-audit.json','jlc-full-check.json','pcbway-full-check.json','jlc-reference-repair.json','pcbway-reference-repair.json']:
        p=WORK/name;d=json.loads(p.read_text());reports[name]=d;files.add(p)
        for group in ['input_hashes','output_hashes']:
            for rel,h in d.get(group,{}).items():
                f=ROOT/rel;assert sha(f)==h,('Stale current evidence',name,rel);files.add(f)
    native=reports['native-audit.json'];geometry=reports['geometry-audit.json']
    assert native['status']=='both_compact_boards_native_connectivity_and_placement_audit_pass'
    assert geometry['status']=='continuous_USB_reference_and_moved_resistor_envelopes_pass'
    assert len(native['injected_open_circuits_detected'])==2
    assert all(r['unreferenced_projection_mm2']==0 and r['injected_ground_void_detected_mm2']>.01 for r in geometry['USB_reference'])
    quotes=json.loads((ROOT/'rev-f/assembly/quotes/2026-12-04-preliminary/package-check.json').read_text());preserved={}
    for vendor,r in quotes['reports'].items():
        for rel,h in r['files'].items():assert sha(ROOT/rel)==h;preserved[rel]=h
    prior=json.loads((ROOT/'verify/runs/2026-12-04-supply-drop/report.json').read_text())
    for rel,h in prior['evidence_hashes'].items():assert sha(ROOT/rel)==h,('Changed Rev F baseline',rel)
    fwdir=ROOT/'verify/runs/2026-12-04-lcd-sleep-network';fw=json.loads((fwdir/'report.json').read_text())
    for name,a in fw['artifacts'].items():assert sha(fwdir/name)==a['sha256']
    code={p:h for p,h in fw['source_hashes_after'].items() if p!='firmware/README.md'}
    for rel,h in code.items():assert sha(ROOT/rel)==h
    sliced=ROOT/'design-studies/compact-enclosure/slicing/verification.json';s=json.loads(sliced.read_text())
    for rel,h in s['input_hashes'].items():assert sha(ROOT/rel)==h,('Changed saved print files',rel)
    files.update(ROOT/p for p in ['README.md','CODEX-HANDOVER.md','ENGINEERING-PLAN.md','SOURCING-STATUS.md'])
    files.update([WORK/'continuation.txt',WORK/'compact-routed-preview.png',HERE/'render_routes.py',HERE/'autoroute.py',sliced])
    for vendor in ['jlc','pcbway']:
        files.update(WORK/'pass1'/('Pager-Compact-full-'+vendor+s) for s in ['.kicad_pro','.kicad_dru'])
    vendors={}
    for vendor in ['jlc','pcbway']:
        r=reports[vendor+'-full-check.json'];n=native['vendors'][vendor]
        assert not r['open_nets'] and r['DRC_violations']==r['unconnected_items']==0
        vendors[vendor]={'board':str((EDA/('Pager-Compact-full-'+vendor+'.kicad_pcb')).relative_to(ROOT)),
            'connected_nets':n['physical_nets_connected'],'native_DRC_violations':0,'open_connections':0,
            'trace_segments':sum(r['trace_segments_by_layer'].values()),'vias':r['vias'],
            'USB_maximum_absolute_skew_mm':max(abs(l['DP_minus_DM_mm']) for l in r['connector_to_module_lengths']),
            'long_narrow_supply_segments_for_review':len(n['narrow_supply_segments_requiring_review'])}
    report={'date':'2026-12-04','status':'compact_routing_native_and_geometry_checks_pass','release_ready':False,
        'vendors':vendors,'footprints':115,'numbered_physical_pads_checked':467,'fixed_copper_items_preserved':107,
        'injected_faults_detected':4,'moved_resistor_enclosure_checks':len(geometry['moved_resistor_checks']),
        'enclosure_STLs_and_saved_Bambu_files_unchanged':True,'firmware_artifacts_unchanged':True,
        'firmware_source_hashes_verified':len(code),'firmware_bin_sha256':fw['artifacts']['firmware.bin']['sha256'],
        'preserved_Rev_F_evidence_files':len(prior['evidence_hashes']),'uploaded_quote_files_preserved':preserved,
        'scope':'Native copper connectivity, DRC, schematic pad mapping, fixed-copper preservation, continuous 2D USB ground-reference coverage and moved-part proxy envelopes. No physical functional, thermal, RF, runtime or factory acceptance claim.',
        'remaining':['Review and correct supply widths, complete path voltage drop, bypass/return loops and thermal margins',
            'Final battery/NTC harness, antenna/coax, key return/overload stops and physical fit',
            'Complete validation-kit sourcing and physical unit/integration tests, including <=5-second messages and 16-hour runtime',
            'Compact BOM/CPL, final silkscreen/assembly drawings, stackup acceptance and CAM review',
            'Revised complete five-device delivered quotations through BOTH PCBWay and JLCPCB'],
        'process_state':'Both router runs and all native/geometry checks are terminal. No compiler/download/print/order running; no purchase, production confirmation or supplier messages sent.',
        'evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(files)}}
    RUN.mkdir(exist_ok=True)
    (RUN/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (RUN/'continuation.json').write_text(json.dumps({'latest_checkpoint':str((RUN/'report.json').relative_to(ROOT)),
        'latest_checkpoint_sha256':sha(RUN/'report.json'),'current_boards':{v:r['board'] for v,r in vendors.items()},
        'reproduction':'repair_reference.py uses preserved pass1 boards; full-check/native-audit/geometry-audit bind the accepted results',
        'do_not_repeat':['Do not import compact2: it left four opens','Do not rebuild/download unchanged firmware','Do not replace historical supplier ZIPs'],
        'next_work':report['remaining'],'pending_user_input':None,'process_state':report['process_state']},indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['evidence_hashes','uploaded_quote_files_preserved','remaining']},indent=2))
if __name__=='__main__':main()
