"""Check engine/model provenance and compare complete and aborted raw traces."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT / '.tools/ngspice-retry-review'
OUT = HERE / 'u10-solver-comparison'
ENGINES = ['installed44', 'baseline47', 'retry47']
CASES = ['pin-startup','pin-replug','smooth-startup','smooth-control',
         'parent-startup','parent-control','upstream']


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    previous = json.loads((HERE/'u10-pin-law-review/verification.json').read_text())
    protected = previous['protected_sha256']
    prior = json.loads((HERE/'u10-pin-law-review/evidence-manifest.json').read_text())
    for p,h in {**protected, **prior}.items():
        assert sha(ROOT/p) == h, p
    source = json.loads((TOOLS/'source-comparison.json').read_text())
    for family,directory in [('baseline_source','ngspice-47'),('patched_source','ngspice-47-retry')]:
        for p,h in source[family].items():
            assert sha(TOOLS/directory/p)==h,p
    changed = {p for p,h in source['baseline_source'].items() if source['patched_source'][p]!=h}
    assert changed == {'src/include/ngspice/cktdefs.h','src/maths/ni/nidest.c',
                       'src/maths/ni/nireinit.c','src/spicelib/analysis/dctran.c'}
    rows=[]; results={}; traces={}
    for case in CASES:
        same_deck=[]; same_command=[]
        for engine in ENGINES:
            folder=OUT/(engine+'-'+case)
            d=json.loads((folder/'result.json').read_text())
            assert d['case']==case and d['engine']==engine
            assert d['unchanged_inputs']
            for p,h in {**d['inputs'],**d['engine_inputs']}.items():
                assert sha(Path(p))==h,p
            assert sha(folder/'test.cir')==d['deck_sha256']
            same_deck.append(d['deck_sha256']);same_command.append(d['command'])
            with gzip.open(folder/'trace.json.gz','rt') as f:
                tr={k:np.array(v,dtype=float) for k,v in json.load(f).items()}
            n=len(tr['t'])
            assert n and all(len(v)==n and np.isfinite(v).all() for v in tr.values())
            assert (np.diff(tr['t'])>0).all()
            complete=bool(abs(tr['t'][-1]-d['expected_end_s'])<=1e-12)
            assert complete==d['completed']
            log=(folder/'solver.log').read_text()
            assert 'Using SPARSE 1.3' in log
            assert 'Error opening' not in log and 'cannot load' not in log.lower()
            peak=float(np.max(tr['isense_a'])) if case!='upstream' else None
            rows.append({'case':case,'engine':engine,'completed':complete,'end_s':float(tr['t'][-1]),
                         'points':n,'peak_a':peak,
                         'abort_lines':[l for l in log.splitlines() if any(x in l.lower() for x in ['timestep too small','simulation(s) aborted','trouble with'])]})
            results[case,engine]=d;traces[case,engine]=tr
        assert len(set(same_deck))==1 and len(set(same_command))==1,case
    comparisons=[]
    for case in CASES:
        a=traces[case,'baseline47'];b=traces[case,'retry47'];n=min(len(a['t']),len(b['t']))
        same=np.ones(n,dtype=bool)
        for k in a:
            same &= a[k][:n]==b[k][:n]
        changed_at=np.flatnonzero(~same)
        prefix=int(changed_at[0]) if len(changed_at) else n
        comparisons.append({'case':case,'identical_sample_prefix':prefix,
                            'last_identical_s':float(a['t'][prefix-1]) if prefix else None,
                            'baseline_complete':results[case,'baseline47']['completed'],
                            'patched_complete':results[case,'retry47']['completed']})
    report={'scope':'Solver comparison only; not whole-board/MCU/U4/physical qualification.',
            'release_ready':False,'protected_hashes_verified':len(protected),
            'prior_manifest_hashes_verified':len(prior),'source_files_per_build':len(source['baseline_source']),
            'source_difference':sorted(changed),'cases':rows,'matched_build_comparisons':comparisons,
            'limitations':['The inferred ILIM dynamic pin laws remain unvalidated against silicon.',
                           'The TABLE-ported TI parent ignores the switched ILIM resistor network.',
                           'No accepted engine or circuit model is replaced by this comparison.',
                           'Initial compiler and harness failures are preserved separately.']}
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    lines=['U10 solver comparison — 6 December 2026','',report['scope'],'',
           'Each case has identical deck, model includes and transient command across engines.',
           'The two ngspice 47 source trees differ only by the four-file upstream retry patch.',
           'Both use Apple clang -O2, OpenMP disabled, and the SPARSE 1.3 solver.',
           'Original models, board files, firmware, quote and print artifacts remain unchanged.','']
    for row in rows:
        lines.append(f"{row['engine']:12s} {row['case']:16s} {'COMPLETE' if row['completed'] else 'ABORTED':8s} end={row['end_s']:.12g}s peak={row['peak_a']}")
    lines+=['','The upstream amplifier deck is only a solver regression, not pager circuitry.',
            'No model is promoted by these results. Dynamic ILIM, thermal/retry/reverse operation',
            'and full firmware/circuit integration still require qualification.',
            'Upstream: https://sourceforge.net/p/ngspice/bugs/879/']
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    manifest={str(p.relative_to(ROOT)):sha(p) for p in OUT.rglob('*')
              if p.is_file() and p.name!='evidence-manifest.json'}
    for p in [Path(__file__),HERE/'u10_solver_comparison.py',TOOLS/'build-settings.json',
              TOOLS/'source-comparison.json',TOOLS/'retry-from-accepted.patch',TOOLS/'retry-stall.cir',
              TOOLS/'ngspice-47.tar.gz',TOOLS/'patch-apply.log']:
        manifest[str(p.relative_to(ROOT))]=sha(p)
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['cases','limitations']},indent=2))


if __name__=='__main__':
    main()
