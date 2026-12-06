#!/usr/bin/env python3
"""Bind this compact engineering milestone to checked sources and preserved quotes."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
RUN=ROOT/'verify/runs/2026-12-04-compact-radio'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    RUN.mkdir(parents=True,exist_ok=True)
    verified=0
    for name in ['check.json','placement-check.json','mechanical-check.json']:
        report=json.loads((HERE/name).read_text())
        for rel,digest in report['input_hashes'].items():
            assert sha(ROOT/rel)==digest,('Stale compact evidence',name,rel)
            verified+=1
    prior_path=ROOT/'verify/runs/2026-12-04-supply-drop/report.json'
    prior=json.loads(prior_path.read_text())
    for rel,digest in prior['evidence_hashes'].items():
        assert sha(ROOT/rel)==digest,('Routed baseline changed',rel)
    quotes=json.loads((ROOT/'rev-f/assembly/quotes/2026-12-04-preliminary/package-check.json').read_text())
    preserved={}
    for vendor,r in quotes['reports'].items():
        for rel,digest in r['files'].items():
            assert sha(ROOT/rel)==digest,('Uploaded quote bytes changed',rel)
            preserved[rel]=digest
    assert len(preserved)==8
    fwdir=ROOT/'verify/runs/2026-12-04-lcd-sleep-network';fw=json.loads((fwdir/'report.json').read_text())
    for name,item in fw['artifacts'].items():assert sha(fwdir/name)==item['sha256'],('Firmware artifact changed',name)
    sources={p:h for p,h in fw['source_hashes_after'].items() if p!='firmware/README.md'}
    for p,h in sources.items():assert sha(ROOT/p)==h,('Firmware code changed',p)
    sources_to_keep=[p for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                     and p.suffix not in {'.log','.pyc','.kicad_prl'} and p.name!='.DS_Store']
    sources_to_keep += [ROOT/'references/shortlist'/p for p in ['ESP32-S3-WROOM.pdf','ESP32-S3-WROOM-1U-footprint.dxf','ESP32-S3-WROOM-1U.STEP','FXP75.07.0045B.pdf']]
    sources_to_keep += [ROOT/p for p in ['README.md','CODEX-HANDOVER.md','ENGINEERING-PLAN.md','SOURCING-STATUS.md']]
    report={'date':'2026-12-04','status':'compact_native_schematic_and_populated_placement_checked_routing_pending',
      'release_ready':False,'case_front_mm':[70.5,56],'PCB_extent_mm':[66.5,52],
      'module':'ESP32-S3-WROOM-1U-N8','schematic_ERC_errors':0,'schematic_ERC_warnings':0,
      'module_physical_pins_checked':41,'module_copper_lands_checked_against_DXF':49,
      'injected_faults_detected':6,'native_footprints':115,'numbered_copper_pads_checked':467,
      'native_clearance_violations':0,'unrouted_connections':335,'critical_direct_pin_distances_passed':26,
      'nominal_display_contacts_paired':50,'compact_check_input_hashes_verified':verified,
      'firmware_artifacts_unchanged':True,'firmware_code_hashes_verified':len(sources),
      'firmware_bin_sha256':fw['artifacts']['firmware.bin']['sha256'],
      'prior_routed_supply_evidence_unchanged':True,'prior_routed_evidence_hashes_verified':len(prior['evidence_hashes']),
      'prior_routed_checkpoint_sha256':sha(prior_path),'uploaded_quote_artifacts_unchanged':preserved,
      'JLC_new_module':'Observed stock1093 / available order quantity932 / 4.5722USD each at1+; not reserved or quoted in revised assembly',
      'PCBWay_new_module':'Procurement unconfirmed; existing submitted quote uses MINI module',
      'remaining':['Route compact board with vendor-specific stackups and verify physical connectivity, power/USB routing and return paths',
                   'Qualify antenna gain/revision, cable route, mated connector and closed-case RF',
                   'Select exact protected battery, probe and harness; finish full 3D stack, keys, motor retention and print STLs',
                   'Finish validation-kit wiring and landed price; user has X1 Carbon, wire soldering, multimeter and USB power',
                   'Submit a new versioned manufacturing package after design qualification; complete both five-device delivered quotations',
                   'Physical first-article power/charging/temperature/display/USB/RF, <=5s paging and16h runtime tests'],
      'scope':'Engineering checks only. No complete routed compact PCB, full 3D fit, supplier acceptance or physical operation is claimed.',
      'process_state':'All generation, native checks and rendering terminal. No background compiler/download. No order/payment/production or supplier chat/email sent.',
      'evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(sources_to_keep)}}
    (RUN/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    continuation={'cwd':str(ROOT),'release_ready':False,'latest_checkpoint':str((RUN/'report.json').relative_to(ROOT)),
      'latest_checkpoint_sha256':sha(RUN/'report.json'),
      'compact_branch':'design-studies/compact-radio','current_compact_schematic':'design-studies/compact-radio/electronics/Pager-Compact.kicad_sch',
      'current_compact_placement':'design-studies/compact-radio/electronics/Pager-Compact-placement.kicad_pcb',
      'compact_status':'115footprints, ERC0/0, DRC0clearance violations,335unrouted;26critical straight-line pin distances pass; not release-ready',
      'preserve_routed_baselines':['rev-f/electronics/Pager-F-supply-jlc-candidate.kicad_pcb','rev-f/electronics/Pager-F-supply-pcbway-candidate.kicad_pcb'],
      'preserve_submitted_quote_package':'rev-f/assembly/quotes/2026-12-04-preliminary',
      'firmware_run':str(fwdir.relative_to(ROOT)),'firmware_action':'No compiler download or unchanged rebuild needed; all4 artifacts and18 code/config inputs remain current.',
      'next_work':report['remaining'],'no_pending_user_approval':True,'process_state':report['process_state'],
      'reproduction_notes':['build.py generates the compact schematic/footprint; it never edits Rev F.',
        'Export native KiCad XML/ERC before check.py.',
        'place.py reads placement.json; refuses to overwrite routed copper. pack.py is only a geometry aid, not routing qualification.',
        'To reproduce packing: restore placement-seed.json, run place.py to export native geometry, then pack.py and place.py; subsequent native DRC/check_placement.py are required.',
        'mechanical.py writes shared compact datums; no final shell solids exist for this branch.',
        'Do not upload the unrouted placement. Produce a new versioned package after routing and fit checks.']}
    (RUN/'continuation.json').write_text(json.dumps(continuation,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'evidence_files':len(report['evidence_hashes']),
                      'compact_input_hashes_verified':verified,'preserved_quote_files':8,'firmware_code_hashes_verified':len(sources)},indent=2))

if __name__=='__main__':main()
