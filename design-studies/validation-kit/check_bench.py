#!/usr/bin/env python3
"""Bind compiled bench artifacts to their source, documented wiring and prices."""
import copy,hashlib,json,re
from decimal import Decimal
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];RUN=ROOT/'verify/runs/2026-12-04-bench-n8r8'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    prepared=json.loads((HERE/'prepared.json').read_text());build=json.loads((RUN/'report.json').read_text())
    image=json.loads((RUN/'image-validation.json').read_text());wiring=json.loads((HERE/'wiring.json').read_text());purchase=json.loads((HERE/'purchase-options.json').read_text())
    assert build['status']==image['status']=='pass' and build['source_unchanged'] and build['production_source_unchanged']
    files={Path(__file__),HERE/'prepared.json',RUN/'report.json',RUN/'image-validation.json',HERE/'wiring.json',HERE/'purchase-options.json',HERE/'bench-guide.txt',RUN/'build.log'}
    for report in [prepared,build,wiring]:
        for rel,h in report['input_hashes'].items():assert sha(ROOT/rel)==h,('Stale input',rel);files.add(ROOT/rel)
    for base,key in [(ROOT/'firmware','production_source_hashes'),(HERE/'firmware','bench_source_hashes')]:
        for rel,h in build[key].items():assert sha(base/rel)==h,('Changed firmware',rel);files.add(base/rel)
    for name,a in build['artifacts'].items():assert sha(RUN/name)==a['sha256'] and (RUN/name).stat().st_size==a['bytes'];files.add(RUN/name)
    header=(HERE/'firmware/src/board.h').read_text();pins={k:int(v) for k,v in re.findall(r'\b(\w+)=(\d+)',header)}
    for i,v in enumerate(re.search(r'Keys\[\]=\{([^}]+)\}',header)[1].split(',')):pins['Keys['+str(i)+']']=int(v)
    # Header locations are transcribed from the visually inspected Waveshare
    # schematic, independent of the generated firmware values.
    headers={'P2.8':39,'P2.7':40,'P1.14':9,'P1.15':10,'P1.16':11,'P1.5':5,'P1.12':8,'P1.11':18,'P1.10':17,'P1.9':16,'P1.8':15}
    def check_connections(rows):
        active=[r for r in rows if r['gpio'] is not None]
        assert len({r['gpio'] for r in active})==len(active)
        for r in active:
            assert pins[r['firmware_signal']]==r['gpio']==headers[r['dev_board_header']]
            assert r['gpio'] not in {0,3,19,20,35,36,37,38,43,44,45,46}
    check_connections(wiring['connections']);faults=[]
    for signal,wrong in [('Clock',35),('Mosi',39),('Keys[1]',18)]:
        broken=copy.deepcopy(wiring['connections']);next(r for r in broken if r['firmware_signal']==signal)['gpio']=wrong
        try:check_connections(broken)
        except AssertionError:faults.append({'signal':signal,'wrong_gpio_rejected':wrong})
        else:raise AssertionError('Bad wiring accepted')
    total=sum(Decimal(x['price_usd']) for x in purchase['items']);assert total==Decimal(purchase['parts_subtotal_usd'])
    assert total+sum(Decimal(x['price_usd']) for x in purchase['optional'])==Decimal(purchase['with_both_optional_usd'])
    # Preserve the production build and all current power-routing evidence.
    supply=ROOT/'verify/runs/2026-12-04-compact-supply/report.json';power=json.loads(supply.read_text());files.add(supply)
    for rel,h in power['evidence_hashes'].items():assert sha(ROOT/rel)==h,('Changed compact evidence',rel)
    prod=ROOT/'verify/runs/2026-12-04-lcd-sleep-network/report.json';pd=json.loads(prod.read_text());files.add(prod)
    for name,a in pd['artifacts'].items():assert sha(prod.parent/name)==a['sha256']
    manifests=[]
    for p in sorted((HERE/'firmware/.pio/libdeps/pager').glob('*/library.properties'))+sorted((HERE/'firmware/.pio/libdeps/pager').glob('*/library.json')):
        manifests.append({'path':str(p.relative_to(ROOT)),'sha256':sha(p),'content':p.read_text()});files.add(p)
    (RUN/'resolved-libraries.json').write_text(json.dumps(manifests,indent=2)+'\n');files.add(RUN/'resolved-libraries.json')
    report={'date':'2026-12-04','status':'bench_target_image_pinmap_and_preservation_checks_pass','release_ready':False,'hardware_executed':False,
        'bench_application':build['artifacts']['firmware.bin'],'production_application_unchanged':pd['artifacts']['firmware.bin'],
        'GPIO_remaps':{'Clock':[36,39],'Mosi':[35,40],'CcOut1':[37,14],'CcOut2':[38,21]},
        'modified_source_files':prepared['modified_files'],'compiled_header_pin_checks':prepared['pin_checks'],'injected_wiring_faults_detected':faults,
        'wiring_rows':len(wiring['connections']),'parts_only_usd':str(total),'with_both_optional_usd':purchase['with_both_optional_usd'],
        'scope':'Separate development-board binary and documented pin map; no physical operation, carrier configuration, latency, battery or production power acceptance claim.',
        'remaining':['Confirm live core-part stock and landed Israel shipping/tax; consolidate accessories locally if cheaper',
            'Inspect received module configuration/header orientation and measure powered rails before functional tests',
            'Run real display/key/provisioning/Wi-Fi/backend tests; custom PCB power/RF/mechanics/runtime remain separate',
            'Continue final enclosure and both-vendor compact quote packages'],
        'process_state':'Build and image validation terminal. Browser research closed; core shops stopped at security verification, no user takeover pending. No order or hardware flashing.',
        'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sorted(files)}}
    (RUN/'checkpoint.json').write_text(json.dumps(report,indent=2)+'\n')
    (RUN/'continuation.json').write_text(json.dumps({'latest_checkpoint':str((RUN/'checkpoint.json').relative_to(ROOT)),
        'sha256':sha(RUN/'checkpoint.json'),'current_PCB_checkpoint':str(supply.relative_to(ROOT)),
        'bench_guide':str((HERE/'bench-guide.txt').relative_to(ROOT)),'next_work':report['remaining'],
        'pending_user_input':None,'do_not_repeat':['No firmware/compiler download needed','Do not rebuild either unchanged firmware target','Do not reopen repeated blocked downloads; current carrier electrical tables are recorded'],
        'process_state':report['process_state']},indent=2)+'\n')
    print(json.dumps({'status':report['status'],'input_files':len(files),'wiring_faults_detected':len(faults),'parts_only_usd':str(total),'checkpoint_sha256':sha(RUN/'checkpoint.json')},indent=2))
if __name__=='__main__':main()
