#!/usr/bin/env python3
"""Bind corrected enclosure/placement evidence without replacing older milestones."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];RADIO=HERE.parent/'compact-radio'
RUN=ROOT/'verify/runs/2026-12-04-compact-enclosure'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    RUN.mkdir(parents=True,exist_ok=True)
    inputs={};reports={}
    for p in [RADIO/'check.json',RADIO/'placement-check.json',RADIO/'mechanical-check.json',HERE/'check.json',HERE/'slicing/verification.json']:
        key=str(p.relative_to(HERE)) if p.is_relative_to(HERE) else 'radio/'+p.name
        d=json.loads(p.read_text());reports[key]=d
        for rel,h in d['input_hashes'].items():
            assert sha(ROOT/rel)==h,('Stale input',str(p),rel);inputs[rel]=h
        for rel,h in d.get('output_hashes',{}).items():assert sha(ROOT/rel)==h,('Stale output',rel)
    d=reports['check.json'];native=reports['radio/placement-check.json']
    assert d['status']=='prototype_geometry_screen_pass' and not d['findings']
    assert len(d['injected_interferences_detected'])==6
    assert native['native_DRC_violations']==0 and native['unrouted_connections']==335
    sliced=reports['slicing/verification.json']
    assert len(sliced['objects'])==4 and sliced['gcode_md5_verified'] and not sliced['plate_outside']
    assert all(r['first_layer_extrusion_segments']>0 for r in sliced['objects'])
    preserved={}
    q=json.loads((ROOT/'rev-f/assembly/quotes/2026-12-04-preliminary/package-check.json').read_text())
    for vendor,r in q['reports'].items():
        for rel,h in r['files'].items():assert sha(ROOT/rel)==h;preserved[rel]=h
    prior_path=ROOT/'verify/runs/2026-12-04-supply-drop/report.json'
    prior=json.loads(prior_path.read_text())
    for rel,h in prior['evidence_hashes'].items():assert sha(ROOT/rel)==h,('Changed routed baseline',rel)
    fwdir=ROOT/'verify/runs/2026-12-04-lcd-sleep-network';fw=json.loads((fwdir/'report.json').read_text())
    for name,a in fw['artifacts'].items():assert sha(fwdir/name)==a['sha256']
    fw_sources={p:h for p,h in fw['source_hashes_after'].items() if p!='firmware/README.md'}
    for rel,h in fw_sources.items():assert sha(ROOT/rel)==h
    files=[]
    for folder in [HERE,RADIO]:
        files += [p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                  and p.suffix not in {'.log','.pyc','.kicad_prl'} and p.name!='.DS_Store']
    files += [ROOT/p for p in ['README.md','CODEX-HANDOVER.md','ENGINEERING-PLAN.md','SOURCING-STATUS.md']]
    files += [ROOT/p for p in inputs if p.startswith('references/')]
    report={'date':'2026-12-04','status':'corrected_compact_stack_and_saved_enclosure_slice_checked',
      'release_ready':False,'case_mm':d['case_mm'],'pcb_front_z_mm':d['pcb_front_z_mm'],
      'native_footprints':native['native_footprints'],'native_clearance_violations':0,'unrouted_connections':335,
      'mesh_parts':len(d['parts']),'intersection_checks':len(d['checks']),'injected_interferences_detected':6,
      'saved_slice':{k:sliced[k] for k in ['status','settings','slicer_estimate_seconds','slicer_estimate_grams','warnings','gcode_md5_verified']},
      'checked_input_hashes':len(inputs),'firmware_code_hashes_verified':len(fw_sources),
      'firmware_artifacts_unchanged':True,'firmware_bin_sha256':fw['artifacts']['firmware.bin']['sha256'],
      'preserved_routed_baseline_evidence_files':len(prior['evidence_hashes']),
      'uploaded_quote_artifacts_unchanged':preserved,
      'scope':d['scope'],'remaining':[r for r in d['remaining'] if not r.startswith('Slicing,')]+[
        'Match actual PLA/PLA+ spool and plate, resolve slicer temperature advisory, then physically test support removal and coupon/shell fit',
        'Route corrected compact board; check vendor stackups, connectivity, power/USB loops and return paths',
        'Finish bench kit and both revised complete five-device delivered quotations',
        'Physical electrical, thermal, USB, RF, <=5-second messages and 16-hour runtime tests'],
      'process_state':'Geometry/native placement checks and GUI slicing/export finished; saved 3MF meshes and G-code checked. CLI attempts terminated with SIGSEGV; do not repeat. No print, compiler or download running. No purchase, production confirmation or supplier messages sent.',
      'evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(set(files))}}
    (RUN/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    continuation={'cwd':str(ROOT),'latest_checkpoint':str((RUN/'report.json').relative_to(ROOT)),
      'latest_checkpoint_sha256':sha(RUN/'report.json'),'release_ready':False,
      'current_native_board':'design-studies/compact-radio/electronics/Pager-Compact-placement.kicad_pcb',
      'current_enclosure':'design-studies/compact-enclosure','shared_inputs':'design-studies/compact-radio/mechanical-inputs.json',
      'assembly_notes':'design-studies/compact-enclosure/assembly-notes.txt',
      'current_state':'115 footprints,0 native clearance violations,335 unrouted;70.5x56x22 case. J4 moved and two cable notches added.',
      'do_not_repeat':['No unchanged compiler download/build needed','Do not regenerate or overwrite uploaded quote ZIPs','Do not use old 9.35 mm PCB height /18.2 mm case or restore old placement-seed without applying new J4/notches'],
      'saved_print_project':'design-studies/compact-enclosure/slicing/compact-pager-X1C-0.4-PLA-fit.3mf',
      'next_work':report['remaining'],'pending_user_input':None,
      'confirmed_print_setup':'Bambu X1 Carbon, PLA or PLA+, 0.4 mm nozzle. Exact spool and plate to be selected before physical printing.',
      'print_tools_available':['/Applications/BambuStudio.app'],
      'print_tool_note':'Orca.app is com.stablyai.orca, not OrcaSlicer. Successful slice is from Bambu Studio GUI, not slice.py.',
      'process_state':report['process_state']}
    (RUN/'continuation.json').write_text(json.dumps(continuation,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['evidence_hashes','remaining','uploaded_quote_artifacts_unchanged']},indent=2))
if __name__=='__main__':main()
