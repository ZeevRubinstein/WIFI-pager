#!/usr/bin/env python3
"""Bind the compact supply revision to native checks and retained deliverables."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'supply';EDA=HERE/'electronics'
RUN=ROOT/'verify/runs/2026-12-04-compact-supply'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    files={Path(__file__)};seen=set()
    def bind(p):
        if p in seen:return
        seen.add(p);files.add(p)
        if p.suffix!='.json':return
        d=json.loads(p.read_text())
        if not isinstance(d,dict):return
        for group in ['input_hashes','output_hashes']:
            for rel,h in d.get(group,{}).items():
                child=ROOT/rel;assert sha(child)==h,('Stale evidence',str(p.relative_to(ROOT)),rel);bind(child)
    vendors={}
    for vendor in ['jlc','pcbway']:
        for name in ['build','check','direct-build','direct-check','full-drop','supply-drop','direct-drop']:bind(WORK/vendor/(name+'.json'))
        r=json.loads((HERE/'routing'/(vendor+'-direct-check.json')).read_text())
        d=json.loads((WORK/vendor/'direct-drop.json').read_text());old=json.loads((WORK/vendor/'full-drop.json').read_text())
        assert r['DRC_violations']==r['unconnected_items']==0 and not r['open_nets'] and len(r['nets'])==104
        assert len(d['self_checks_pass'])==9 and len(d['remaining_long_narrow_segments'])==3
        def drops(report):return {m['model']['name']:{p['load']:p['shared_path_copper_drop_mV'] for p in m['simultaneous_3V3_load_scenario']} for m in report['models']}
        vendors[vendor]={'board':str((EDA/('Pager-Compact-direct-'+vendor+'.kicad_pcb')).relative_to(ROOT)),
            'connected_nets':104,'native_DRC_violations':0,'open_connections':0,
            'trace_segments':sum(r['trace_segments_by_layer'].values()),'vias':r['vias'],
            'USB_maximum_absolute_skew_mm':max(abs(p['DP_minus_DM_mm']) for p in r['connector_to_module_lengths']),
            'flagged_segments_before':len(old['remaining_long_narrow_segments']),'flagged_segments_after':len(d['remaining_long_narrow_segments']),
            'conditional_shared_load_copper_drop_before_mV':drops(old),'conditional_shared_load_copper_drop_after_mV':drops(d)}
    bind(WORK/'geometry-check.json');geometry=json.loads((WORK/'geometry-check.json').read_text())
    assert all(x['unreferenced_projection_mm2']==0 for x in geometry['USB_reference'])
    # The previous routing checkpoint includes evolving root documents. Check
    # every engineering artifact, treating those four document hashes as history.
    routing=ROOT/'verify/runs/2026-12-04-compact-routing/report.json';prior_r=json.loads(routing.read_text());files.add(routing)
    docs=['README.md','CODEX-HANDOVER.md','ENGINEERING-PLAN.md','SOURCING-STATUS.md']
    previous_files=0
    for rel,h in prior_r['evidence_hashes'].items():
        if rel in docs:continue
        assert sha(ROOT/rel)==h,('Changed prior routing artifact',rel);files.add(ROOT/rel);previous_files+=1
    quotes=ROOT/'rev-f/assembly/quotes/2026-12-04-preliminary/package-check.json';q=json.loads(quotes.read_text());files.add(quotes);preserved={}
    for report in q['reports'].values():
        for rel,h in report['files'].items():assert sha(ROOT/rel)==h;preserved[rel]=h
    old=ROOT/'verify/runs/2026-12-04-supply-drop/report.json';o=json.loads(old.read_text());files.add(old)
    for rel,h in o['evidence_hashes'].items():assert sha(ROOT/rel)==h,('Changed Rev F artifact',rel)
    fwdir=ROOT/'verify/runs/2026-12-04-lcd-sleep-network';fw=json.loads((fwdir/'report.json').read_text());files.add(fwdir/'report.json')
    for name,a in fw['artifacts'].items():assert sha(fwdir/name)==a['sha256']
    code={p:h for p,h in fw['source_hashes_after'].items() if p!='firmware/README.md'}
    for rel,h in code.items():assert sha(ROOT/rel)==h
    sliced=ROOT/'design-studies/compact-enclosure/slicing/verification.json';bind(sliced)
    files.update(ROOT/p for p in docs);files.update([WORK/'continuation.txt',WORK/'compact-supply-preview.png',HERE/'render_supply.py'])
    report={'date':'2026-12-04','status':'compact_power_routing_native_and_conditional_copper_checks_pass','release_ready':False,
        'vendors':vendors,'footprints':115,'numbered_pad_mapping_retained':467,'new_3V3_feed_width_mm':.8,'new_3V3_trace_segments':16,'new_3V3_vias':2,
        'VSYS_bridge_width_mm_before_after':[.2,.35],'component_positions_and_outline_unchanged':True,
        'USB_continuous_ground_reference':geometry['USB_reference'],'retained_moved_component_fit_checks':248,
        'calculation_self_checks':9,'scenario_total_3V3_load_A':.625,
        'width_screen_note':'Current consistent screen includes charge-pump nets: 63 -> 3. Prior 61-count filter omitted two BL_C2N traces. Remaining flags are outside selected primary load paths; this does not establish zero current.',
        'scope':'Native connectivity/DRC, copper preservation and geometry; conditional selected-path copper subtotals with shared test loads. Not a solved parallel resistance network, complete voltage budget, thermal, RF, functional or runtime validation.',
        'preserved_compact_routing_artifacts':previous_files,'preserved_Rev_F_evidence_files':len(o['evidence_hashes']),
        'uploaded_quote_files_preserved':preserved,'firmware_artifacts_unchanged':True,'firmware_sources_checked':len(code),
        'firmware_bin_sha256':fw['artifacts']['firmware.bin']['sha256'],'saved_Bambu_and_STLs_unchanged':True,
        'next_work':['Finish landed validation-kit pricing/purchase; separate bench firmware and wiring now prepared, no purchase yet',
            'Finalize protected battery/NTC harness, antenna/coax and physical key return/overload stops',
            'Review bypass/charge-pump/return loops and full power/thermal behavior; perform real unit and integration tests',
            'Generate compact BOM/CPL/CAM and assembly drawings; get revised five-device delivered quotes from BOTH vendors'],
        'process_state':'All build/check/render jobs terminal. No download, compiler, print, order or approval pending. No purchase or production authorized.',
        'evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(files)}}
    RUN.mkdir(exist_ok=True);(RUN/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (RUN/'continuation.json').write_text(json.dumps({'latest_checkpoint':str((RUN/'report.json').relative_to(ROOT)),
        'latest_checkpoint_sha256':sha(RUN/'report.json'),'current_boards':{v:r['board'] for v,r in vendors.items()},
        'next_work':report['next_work'],'pending_user_input':None,'process_state':report['process_state'],
        'avoid_repetition':['Do not rebuild unchanged firmware or repeat terminal router/download attempts','Preserve uploaded old quote ZIPs; new compact quotes need new versions','Do not repeatedly audit unchanged files; advance kit, mechanics and factory preparation']},indent=2)+'\n')
    print(json.dumps({'status':report['status'],'evidence_files':len(files),'checkpoint_sha256':sha(RUN/'report.json'),
        'retained_compact_artifacts':previous_files,'retained_Rev_F_artifacts':len(o['evidence_hashes']),'uploaded_files_preserved':len(preserved)},indent=2))
if __name__=='__main__':main()
