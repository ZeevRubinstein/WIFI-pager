"""Audit solver-isolation evidence and the read-only failure observations."""
import hashlib
import json
import os
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
TOOLS=ROOT/'.tools/ngspice-retry-review'
OUT=HERE/'u10-solver-diagnosis'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    OUT.mkdir(exist_ok=True)
    comparison=HERE/'u10-solver-comparison'
    manifest=json.loads((comparison/'evidence-manifest.json').read_text())
    for p,h in manifest.items():assert sha(ROOT/p)==h,p
    comp=json.loads((comparison/'verification.json').read_text())
    assert len(comp['cases'])==21
    assert all(c['baseline_complete']==c['patched_complete'] for c in comp['matched_build_comparisons'] if c['case']!='upstream')
    traces={}; summaries=[]; states=[]
    for folder in sorted((HERE/'u10-retry-trace').iterdir()):
        p=folder/'retries.json'
        d=json.loads(p.read_text())
        for f,h in d['inputs'].items():assert sha(Path(f))==h,f
        assert d['all_prior_trace_samples_identical']
        es=d['events'];assert len(es)==d['rejected_steps_observed']
        assert all(np.isfinite([e['time_s'],e['attempted_step_s'],e['next_step_s']]).all() for e in es)
        for e in es:
            for r in e['rows']:
                assert np.isfinite([r['rhs'],r['rhs_old'],r['ratio'],r['tolerance']]).all()
                assert abs(abs(r['rhs']-r['rhs_old'])/r['tolerance']-r['ratio'])<1e-10
        late=[e for e in es if e['time_s']>.00012]
        large=[(i,e) for i,e in enumerate(late) if max(r['ratio'] for r in e['rows'])>1]
        first_i,first=large[0]
        top=max(first['rows'],key=lambda r:r['ratio'])
        assert top['name']=='e.xu10.e_u1_abm13#branch'
        assert first_i>0 and all(max(r['ratio'] for r in e['rows'])<1 for e in late[:first_i])
        summaries.append({'case':d['case'],'rejected_steps':len(es),'late_rejections':len(late),
                          'first_above_tolerance_time_s':first['time_s'],
                          'first_above_tolerance_step_s':first['attempted_step_s'],
                          'first_above_tolerance_branch':top['name'],
                          'first_above_tolerance_ratio':top['ratio']})
        traces[d['case']]=late
    for p in sorted((HERE/'u10-failed-state').glob('*/state.json')):
        d=json.loads(p.read_text())
        for f,h in d['inputs'].items():assert sha(Path(f))==h,f
        assert d['all_prior_trace_samples_identical'] and d['unchanged_inputs']
        top=max(d['rows'],key=lambda r:r['ratio'])
        if d['case'].endswith('startup'):
            assert top['name']=='e.xu10.e_u1_abm13#branch' and top['ratio']>1
        else:assert top['ratio']<1
        states.append({'case':d['case'],'engine':d['engine'],'time_s':d['scalars']['time'],
                       'step_s':d['scalars']['delta'],'largest_ratio':top['ratio'],'largest_residual_node':top['name']})
    assert len(states)==7 and len(summaries)==3
    report={'release_ready':False,'upstream_retry_patch_cures_u10_startup':False,
            'comparison_cases':21,'read_only_postrun_cases':7,'read_only_retry_cases':summaries,
            'postrun_summary':states,'prior_comparison_files_verified':len(manifest),
            'protected_files_verified_by_comparison':comp['protected_hashes_verified'],
            'conclusion':'The upstream retry fix works on its regression but has no waveform/completion effect on these six U10 cases. Startup is still unresolved.',
            'observation':'Near turn-on, step reductions precede clamp-source current differences exceeding tolerance. This identifies the numerical failure sequence, not the physical cause.',
            'next':'Examine discontinuous turn-on/truncation handling and equation conditioning without changing the board, bypassing the model, or accepting a looser tolerance as proof.',
            'limits':['Authored ILIM laws remain hypotheses; TI TABLE-ported parent is a fixed-RLIM control.',
                      'Sync callbacks expose combined Newton/truncation rejects, not every Newton iteration.',
                      'The stored trouble node can be stale; the reported RHS differences were separately recomputed.',
                      'No whole-board/firmware/U4 run and no hardware acceptance in this study.']}
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-pin-law-matplotlib')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(1,2,figsize=(11.5,4.6),layout='constrained')
    colors={'parent-startup':'#3d6090','pin-startup':'#b8622b','smooth-startup':'#1d806d'}
    labels={'parent-startup':'TI fixed-RLIM parent','pin-startup':'Experimental pin law','smooth-startup':'Smooth pin law'}
    for case,events in traces.items():
        x=np.arange(1,len(events)+1)
        axs[0].semilogy(x,[e['attempted_step_s'] for e in events],'.-',label=labels[case],color=colors[case])
        axs[1].semilogy(x,[max(1e-16,max(r['ratio'] for r in e['rows'])) for e in events],'.-',color=colors[case])
    axs[1].axhline(1,color='#a22d36',ls='--',lw=1)
    axs[0].set_ylabel('Attempted timestep (seconds)');axs[1].set_ylabel('Largest stored RHS change / tolerance')
    axs[0].set_title('Step reductions near the turn-on threshold')
    axs[1].set_title('Clamp-current residual eventually exceeds tolerance')
    for ax in axs:
        ax.set_xlabel('Rejected step index, after 120 µs');ax.grid(True,alpha=.17)
    axs[0].legend(fontsize=8,loc='upper right')
    fig.suptitle('U10 startup failure — observed engine state, unchanged circuit',fontsize=13)
    fig.savefig(OUT/'startup-rejections.png',dpi=170)
    plt.close(fig)
    lines=['U10 solver diagnosis — 6 December 2026','','NOT QUALIFIED / NO MODEL PROMOTED','',
           report['conclusion'],'',
           '21 matched-input runs: 7 cases on installed 44.2, baseline 47, and 47 + the upstream retry patch.',
           'The six U10 traces are exactly equal between the two 47 builds. The upstream amplifier',
           'regression completes 2 s with the patch and aborts at 17.018 ms without it.',
           'The 44.2 replug failure completes on both 47 builds; this is not attributable to the retry patch.','',
           'Read-only observation: seven post-run snapshots and three rejected-step traces.',
           'All selected original waveform samples and timepoints match the unobserved runs exactly.',
           'The three retry observations contain 103 / 103 / 105 rejected steps (including early startup).',
           'Near 129.348 us, timestep reductions initially occur with stored RHS changes within tolerance.',
           'Then E_U1_ABM13 clamp-source branch current is the first observed excess: after step sizes',
           'fall to 64.2 fs in the pin-law cases, or 286 fs in the TI parent. Subsequent retries reach',
           'the minimum-step abort. This is a numerical failure sequence; the cause of the prior',
           'turn-on/truncation reductions remains to be established.','',
           'No circuit equation, component value, tolerance, PCB or production firmware was changed.',
           'This evidence does not include a whole-board/MCU/U4 execution.',
           '508 older protected artifacts and 92 prior pin-law artifacts were verified by the comparison.',
           'Compiler OpenMP failure and pre-init harness crash are retained, not counted as circuit tests.',
           'The report writer required a NumPy-bool serialization fix; raw results were not changed.','',
           'NEXT: '+report['next'],'',
           'Upstream source: https://sourceforge.net/p/ngspice/bugs/879/']
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    paths=[Path(__file__),HERE/'u10_failed_state.py',HERE/'u10_retry_trace.py',TOOLS/'read_state.c']
    for root in [OUT,HERE/'u10-failed-state',HERE/'u10-retry-trace']:
        paths.extend(p for p in root.rglob('*') if p.is_file() and p.name!='evidence-manifest.json')
    paths.extend(TOOLS.glob('read-state-*'))
    hashes={str(p.relative_to(ROOT)):sha(p) for p in paths}
    (OUT/'evidence-manifest.json').write_text(json.dumps(hashes,indent=2)+'\n')
    print(json.dumps({'comparison_cases':21,'postrun_cases':len(states),'retry_cases':summaries,
                      'new_artifacts_hashed':len(hashes),'release_ready':False},indent=2))

if __name__=='__main__':main()
