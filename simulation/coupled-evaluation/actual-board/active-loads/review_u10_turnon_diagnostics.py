"""Audit charge-history reconstruction and unsuccessful numerical-port trials."""
import collections
from fractions import Fraction
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
TOOLS=ROOT/'.tools/ngspice-retry-review'
OUT=HERE/'u10-turnon-diagnosis'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def cap_limits(event):
    """Independent reconstruction of CKTterr from captured state histories.

    At the sync callback CKTdelta already contains the next attempt. The
    truncation calculation used attempted_step_s; delta_history is unchanged.
    """
    m=event['truncation_meta'];order=int(m['order']);hs=event['delta_history']
    assert m['newtrunc']==0 and order in [1,2]
    rows=[]
    for c in event['capacitors']:
        diff=list(c['charge']);deltas=list(hs)
        current_tol=m['abstol']+m['reltol']*max(map(abs,c['current']))
        charge_tol=m['reltol']*max(max(map(abs,c['charge'][:2])),m['chgtol'])/event['attempted_step_s']
        tol=max(current_tol,charge_tol)
        j=order
        while True:
            for i in range(j+1):diff[i]=(diff[i]-diff[i+1])/deltas[i]
            j-=1
            if j<0:break
            for i in range(j+1):deltas[i]=deltas[i+1]+hs[i]
        factor=([.5,.2222222222] if m['method']==2 else [.5,.08333333333])[order-1]
        estimate=m['trtol']*tol/max(m['abstol'],factor*abs(diff[0]))
        if order==2:estimate=math.sqrt(estimate)
        rows.append({'name':c['name'],'step_s':estimate,'current_tolerance':current_tol,
                     'charge_tolerance':charge_tol,'divided_difference':diff[0],
                     'farads':c['farads'],'nodes':[c['pos'],c['neg']]})
    return sorted(rows,key=lambda r:r['step_s'])

def external(deck):
    return '\n'.join(l for l in deck.splitlines() if not l.startswith(('.include','.options','.ic')))

def main():
    OUT.mkdir(exist_ok=True)
    preserved={}
    for folder in ['u10-solver-diagnosis','u10-solver-comparison','u10-pin-law-review']:
        files=json.loads((HERE/folder/'evidence-manifest.json').read_text())
        for p,h in files.items():assert sha(ROOT/p)==h,p
        preserved[folder]=len(files)
    protected=json.loads((HERE/'u10-pin-law-review/verification.json').read_text())['protected_sha256']
    for p,h in protected.items():assert sha(ROOT/p)==h,p
    observations=[]
    for family in ['u10-truncation-trace','u10-tanh-truncation-trace']:
        for p in sorted((HERE/family).glob('*/retries.json')):
            d=json.loads(p.read_text());assert d['all_prior_trace_samples_identical']
            for f,h in d['inputs'].items():assert sha(Path(f))==h,f
            evidence=[];hits=collections.Counter()
            for e in d['events']:
                if not e['capacitors']:continue
                limits=cap_limits(e);best=limits[0]
                tied=[r['name'] for r in limits if abs(r['step_s']/best['step_s']-1)<1e-10]
                rel=abs(best['step_s']/e['next_step_s']-1)
                match=rel<1e-10
                if match:hits[best['name']]+=1
                evidence.append({'time_s':e['time_s'],'attempt_s':e['attempted_step_s'],
                                 'solver_next_s':e['next_step_s'],'matches':match,
                                 'relative_discrepancy':rel,'limiting_capacitor':best,
                                 'equal_minimum_capacitors':tied,
                                 'largest_stored_rhs_ratio':max(r['ratio'] for r in e['rows'])})
            assert hits['c.xu10.x_u2_u43.cint']>0
            observations.append({'family':family,'case':d['case'],'rejected_steps':len(d['events']),
                                 'exactly_reconstructed_caps':dict(hits),'events':evidence})
    rows=[];math_errors=[];counts={}
    families=['u10-turnon-port-trial','u10-initial-state-trial','u10-klu-deck-trial','u10-tanh-turnon-trial']
    for family in families:
        group=[]
        for p in sorted((HERE/family).glob('*/result.json')):
            d=json.loads(p.read_text());a=d['settings'];folder=p.parent
            for f,h in d['inputs'].items():assert sha(Path(f))==h,f
            assert d['unchanged_inputs'] and not d.get('error')
            deck=(folder/'test.cir').read_text()
            base=HERE/'u10-solver-comparison'/f"baseline47-{a['model']}-startup/test.cir"
            assert external(deck)==external(base.read_text())
            original=Path(re.findall(r'^\.include "([^"]+)"',base.read_text(),re.M)[0]).read_text()
            model=(folder/'model.lib').read_text()
            assert sha(folder/'model.lib')==d['model_sha256']
            pattern=r'\.SUBCKT BUF_BASIC_GEN.*?\.ENDS BUF_BASIC_GEN'
            if a['width']:
                assert re.sub(pattern,'',original,flags=re.S)==re.sub(pattern,'',model,flags=re.S)
                body=re.search(pattern,model,re.S).group()
                assert 'RINT YINT Y 1\nCINT Y 0 1n\n' in body
                # One instance plus the .SUBCKT and .ENDS names.
                assert model.count('BUF_BASIC_GEN')==original.count('BUF_BASIC_GEN')==3
                assert len(re.findall(r'^X[^\n]*BUF_BASIC_GEN',model,re.M))==1
            else:assert model==original
            with gzip.open(folder/'trace.json.gz','rt') as f:tr={k:np.array(v) for k,v in json.load(f).items()}
            assert all(np.isfinite(v).all() and len(v)==len(tr['t']) for v in tr.values())
            assert (np.diff(tr['t'])>0).all()
            assert bool(abs(tr['t'][-1]-.014)<=1e-12)==d['completed']
            log=(folder/'solver.log').read_text()
            if family=='u10-klu-deck-trial':assert 'Using KLU as Direct Linear Solver' in log
            else:assert 'Using SPARSE 1.3 as Direct Linear Solver' in log
            declared=family in ['u10-initial-state-trial','u10-tanh-turnon-trial'] or a.get('initial')=='declared'
            if declared:
                assert '.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0' in deck
                assert abs(tr['cap'][0])<1e-12 and abs(tr['delay_node'][0])<1e-12
            if a['width']:
                x=(tr['cap']-.5)/a['width']
                if family=='u10-tanh-turnon-trial':pred=.5*(1+np.tanh(x))
                else:
                    z=np.clip(x,-1,1);pred=.5+.75*z-.25*z**3
                math_errors.append({'case':folder.name,'family':family,
                                    'forcing_formula_max_difference_v':float(np.max(np.abs(pred-tr['buffer_drive'])))})
            row={'family':family,'case':folder.name,'completed':d['completed'],
                 'end_s':d['end_s'],'initial_cap_v':float(tr['cap'][0]),
                 'last_cap_v':float(tr['cap'][-1]),'last_on_v':float(tr['on'][-1]),
                 'last_drive_v':float(tr['buffer_drive'][-1])}
            rows.append(row);group.append(row)
        counts[family]={'complete':sum(r['completed'] for r in group),'total':len(group)}
    # Keep the rejected setup attempts separate: the mode guard caught an
    # unapplied KLU setting before these could be described as KLU tests.
    bad=list((HERE/'u10-klu-trial').glob('*/result.json'));assert len(bad)==6
    for p in bad:
        d=json.loads(p.read_text());assert d['error']=='AssertionError()'
        for f,h in d['inputs'].items():assert sha(Path(f))==h,f
        log=p.with_name('solver.log').read_text();assert 'Using SPARSE 1.3' in log and 'can\'t be set until' in log
    # Exact integral of |s(x)-H(x)| for the compact cubic on [-1,1].
    area=2*(Fraction(1,2)-Fraction(3,8)+Fraction(1,16));assert area==Fraction(3,8)
    result={'release_ready':False,'status':'NO NUMERICAL PORT PROMOTED','protected_hashes_verified':len(protected),
            'prior_manifests_verified':preserved,'observations':observations,'trials':rows,'trial_counts':counts,
            'forcing_math_errors':math_errors,'setup_failures_excluded':6,
            'compact_cubic_exact_normalized_L1_area':str(area),
            'tanh_tail_error_at_14_widths':math.exp(-28),
            'conclusions':['Charge-history reconstruction identifies explicit TI-internal capacitors controlling timestep reductions.',
                           'Single-buffer cubic smoothing is not robust: 4/9 completed; reducing width causes failures.',
                           'Declared zero initial states are honored by .ic but do not cure startup (0/3).',
                           'KLU changes some failure points but does not complete any of six unchanged-model trials.',
                           'Tanh buffer regularization does not complete any of three trials. In the observed pin-law case, the final collapse moves to C_U3_C1 driven by E_U3_ABM1 at ON_INT=0.5.',
                           'These are model-internal elements, not PCB component changes. No full-board/U4/MCU execution.'],
            'next':'Handle the identified cascaded discontinuities coherently, with explicit error bounds and refinement evidence; do not select the isolated passing cubic cases as validation.'}
    (OUT/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    lines=['U10 turn-on diagnostics — 6 December 2026','','NOT QUALIFIED / NO MODEL PROMOTED','']+result['conclusions']+['',
           'The observer reads capacitor histories without modifying circuit or solver state. All recorded',
           'waveform samples match the corresponding unobserved runs. Independently recomputed CKTterr',
           'limits agree with the captured solver timestep where the named capacitor governs.',
           'Equal-minimum capacitor ties are listed explicitly; the summary uses one representative.',
           'Original first collapse: BUF_BASIC_GEN CINT. The tanh trial traverses that transition and',
           'then collapses at C_U3_C1 / E_U3_ABM1, a further ideal switch at ON_INT=0.5.',
           'Other intermediate timestep limits are retained in verification.json, not discarded.','',
           'The capacitor IC=0 declarations were ignored in the earlier OP-start benches; .ic imposes',
           'those two initial values during bias calculation and releases them during transient.',
           'Earlier OP-start runs remain evidence for that initial state, not a fully discharged start.',
           'Correcting the initial state did not remove the numerical problem.','',
           'The tanh contract/expression has nonzero tails; inherited compact-band wording in its',
           'historical runner header does not describe tanh. That failed candidate is not released.',
           'Six early KLU-setting attempts were caught by the engine-mode assertion and are excluded.',
           'Actual KLU runs use the explicit .options klu setting in the saved decks.','',
           f"Protected artifacts verified: {len(protected)}. Both quoted PCBs, production firmware,",
           'accepted models and supplier/print packages remain unchanged.','',
           'NEXT: '+result['next'],'',
           'References: https://ngspice.sourceforge.io/docs/ngspice-manual.pdf (capacitors, IC, smoothing)',
           'https://ngspice.sourceforge.io/docs/ngspice-45-manual.pdf#page=320 (.ic semantics)']
    for family,count in counts.items():lines.append(f"{family}: {count['complete']}/{count['total']} complete")
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-pin-law-matplotlib')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(1,2,figsize=(11.5,4.5),layout='constrained')
    selected=[next(x for x in observations if x['family']=='u10-truncation-trace' and x['case']=='pin-startup'),
              next(x for x in observations if x['family']=='u10-tanh-truncation-trace')]
    names={'c.xu10.x_u2_u43.cint':'Turn-on buffer CINT','c.xu10.c_u3_c1':'Downstream C_U3_C1'}
    colors={'Turn-on buffer CINT':'#187d71','Downstream C_U3_C1':'#b65c27','Other internal capacitor':'#73829a','Unmatched / Newton retry':'#a63644'}
    for ax,d,title in zip(axs,selected,['Original ideal threshold','Single-buffer tanh trial']):
        seen=set()
        for i,e in enumerate(d['events'],1):
            label=names.get(e['limiting_capacitor']['name'],'Other internal capacitor') if e['matches'] else 'Unmatched / Newton retry'
            ax.scatter(i,e['solver_next_s'],s=25,color=colors[label],label=label if label not in seen else None)
            seen.add(label)
        ax.set_yscale('log');ax.set_xlabel('Rejected step index, after 120 µs');ax.set_title(title)
        ax.set_ylabel('Next attempted timestep (seconds)');ax.grid(True,alpha=.17);ax.legend(fontsize=8)
    fig.suptitle('U10 macromodel: measured timestep collapse moves downstream',fontsize=13)
    fig.savefig(OUT/'governing-capacitors.png',dpi=170);plt.close(fig)
    files=[Path(__file__),TOOLS/'read_truncation.c',TOOLS/'read_state.c',TOOLS/'read-truncation-baseline.dylib',TOOLS/'read-truncation-baseline-build.log']
    files.extend(HERE.glob('u10*contract.json'));files.extend(HERE.glob('u10*runner.patch'))
    files.extend(HERE.glob('u10*truncation_trace.py'))
    for name in ['u10_turnon_port_trial.py','u10_initial_state_trial.py','u10_klu_trial.py','u10_klu_deck_trial.py','u10_tanh_turnon_trial.py']:files.append(HERE/name)
    for name in families+['u10-klu-trial','u10-truncation-trace','u10-tanh-truncation-trace','u10-turnon-diagnosis']:
        files.extend(p for p in (HERE/name).rglob('*') if p.is_file() and p.name!='evidence-manifest.json')
    manifest={str(p.relative_to(ROOT)):sha(p) for p in files}
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'trial_counts':counts,'observations':[{k:v for k,v in x.items() if k!='events'} for x in observations],
                      'new_artifacts_hashed':len(manifest),'protected_verified':len(protected),'release_ready':False},indent=2))

if __name__=='__main__':main()
