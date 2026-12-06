"""Audit bounded U10 pin-law trials, retaining failed runs and scope limits."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from datetime import datetime,timezone
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
OUT=HERE/'u10-pin-law-review'


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def cards(text):
    text=text.split('.SUBCKT TPS22950_TRANS',1)[1].split('.ENDS TPS22950_TRANS',1)[0]
    lines=[]
    for line in text.splitlines()[1:]:
        if not line.strip() or line.startswith('*'): continue
        if line.startswith('+'): lines[-1]+=' '+line[1:].strip()
        else: lines.append(line.strip())
    return {line.split()[0]:' '.join(line.split()[1:]) for line in lines}


def main():
    OUT.mkdir(exist_ok=True)
    old=HERE/'u10-transition-review'
    previous=json.loads((old/'verification.json').read_text())
    protected=previous['protected_hashes']
    # The older audit stores project-relative paths.
    for p,h in protected.items(): assert sha(ROOT/p)==h,p
    previous_manifest=json.loads((old/'evidence-manifest.json').read_text())
    for p,h in previous_manifest.items(): assert sha(old/p)==h,p
    parent=HERE/'reference-review/U10-table-port.lib'
    orig_cards=cards(parent.read_text())
    original_deck=(old/'pin-voltage-gain1-step1e-06-load1-init19100-tau0-trap-1e-06/test.cir').read_text()
    original_q3=old/'pin-voltage-gain1-step1e-06-load1-init19100-tau0-trap-1e-06/q3.lib'
    def external(text): return '\n'.join(l for l in text.splitlines() if not l.startswith(('.include','.options')))
    cases=[]; traces={}; inputs={str(parent.relative_to(ROOT)):sha(parent)}
    low_expected=1.18*(19.1**-1.072)
    high_r=1/(1/19100+1/(1210+.048))
    high_expected=1.18*((high_r/1000)**-1.072)
    for family in ['u10-pin-law-trial','u10-smooth-pin-law-trial']:
        for p in sorted((HERE/family).glob('*/result.json')):
            d=json.loads(p.read_text()); folder=p.parent
            for name,h in d['inputs'].items(): assert sha(Path(name))==h,name
            assert sha(folder/'q3.lib')==sha(original_q3)
            assert external((folder/'test.cir').read_text())==external(original_deck)
            trial=cards((folder/'model.lib').read_text())
            assert set(orig_cards)-set(trial)==set()
            assert set(trial)-set(orig_cards)=={'B_U1_PIN_CURRENT'}
            changed={k for k in orig_cards if orig_cards[k]!=trial[k]}
            assert changed=={'G_U1_ABMII2','G_U1_ABMII3','E_U1_ABM15'},changed
            with gzip.open(folder/'trace.json.gz','rt') as f: t=json.load(f)
            assert all(len(a)==len(t['t']) for a in t.values())
            assert all(np.isfinite(a).all() for a in t.values())
            kcl=np.array(t['pin_current_a'])-np.array(t['ilim'])/19100-(np.array(t['ilim'])-np.array(t['q3_drain']))/1210
            assert float(np.max(np.abs(kcl)))<1e-9
            rows=[]
            for w in d['windows']:
                if w['label']=='unplugged': continue
                expected=high_expected if w['label'] in ['high','replug-high'] else low_expected
                relative=(w['isense_a']['mean']-expected)/expected
                rows.append(dict(window=w['label'],mean_a=w['isense_a']['mean'],expected_static_a=expected,
                                 relative_error=relative,within_0p1_percent=abs(relative)<.001))
            completed=bool(d['completed'])
            if completed: assert len(rows)==5 and all(x['within_0p1_percent'] for x in rows)
            log=(folder/'solver.log').read_text()
            failure_lines=[l for l in log.splitlines() if 'Timestep too small' in l or 'aborted' in l]
            if not completed: assert failure_lines,'Missing actual failure evidence'
            ix=int(np.argmax(t['isense_a']))
            case=dict(family=family,case=folder.name,completed=completed,end_s=d.get('end_s'),
                      settings=d['settings'],steady_windows=rows,peak_output_a=t['isense_a'][ix],peak_time_s=t['t'][ix],
                      pin_kcl_max_a=float(np.max(np.abs(kcl))),failure_lines=failure_lines,
                      preserved_original_model_cards=len(orig_cards)-len(changed))
            cases.append(case);traces[(family,folder.name)]=t
            for f in folder.iterdir():
                if f.is_file(): inputs[str(f.relative_to(ROOT))]=sha(f)
    assert len(cases)==12
    finished=[c for c in cases if c['completed']]
    # Algebraic fact at TI's table knots; this does NOT identify silicon V_ILIM.
    knots=[dict(r_ohm=r,limit_a=i,k=k,derived_v=i*r/k) for r,i,k in
           [(624,2,2496),(1190,1,2380),(2300,.5,2300),(20500,.05,2055)]]
    result=dict(status='NOT QUALIFIED; NO MODEL PROMOTED',checked_at_utc=datetime.now(timezone.utc).isoformat(),
        cases=cases,completed=len(finished),failed=len(cases)-len(finished),
        static_expected_a=dict(q3_off=low_expected,q3_on=high_expected),
        static_scope='Nominal datasheet resistor equation; off-state Q3 diode leakage and numerical settling account for small differences. Not hardware accuracy.',
        largest_completed_steady_relative_error=max(abs(w['relative_error']) for c in finished for w in c['steady_windows']),
        completed_peak_range_a=[min(c['peak_output_a'] for c in finished),max(c['peak_output_a'] for c in finished)],
        comparator_hypothesis=dict(voltage_v=.5,source='Inferred from original TI model table knots, not a guaranteed datasheet pin threshold',knots=knots),
        protected_sha256=protected,prior_diagnostic_files_verified=len(previous_manifest),
        inputs_sha256=inputs,
        scope='Actual U10 resistor/Q3/capacitor topology on a component bench. Does not execute MCU firmware, U4, battery-only operation or the whole pager.',
        remaining=['Several settings still produce real solver aborts; successful subsets cannot establish integration readiness.',
                   'The static resistor equation does not uniquely determine dynamic ILIM pin behavior.',
                   'Common startup failure occurs before output current rises; reported trouble node is not proven root cause.',
                   'Q3 nonlinear charge behavior, IC thermal/retry/reverse envelope and whole-board integration remain unqualified.'],
        release_ready=False)
    (OUT/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    lines=['U10 pin-law investigation — 6 December 2026','','STATUS: NOT QUALIFIED; NO MODEL PROMOTED.','',
        'The rejected resistance-inference formulation was replaced in isolated trials',
        'by an explicit nonlinear sense-current law at the actual ILIM pin. A second',
        'trial uses a differentiable signed extension of that same power law.',
        'The 0.5 V comparator level is inferred from TI model knots, not guaranteed',
        'by the datasheet. These are authored hypotheses, not TI-approved models.','',
        'Only three original current-limit cards change; one sense-current observer',
        'is added. TI PMOS/gate-drive/bypass delay/reverse circuits and the actual',
        'R80/R81/Q3/C80/C20 network remain. No GPIO-to-current-limit shortcut or',
        'extra time filter is used. Both complete equation patches are retained.','',
        f"RESULTS: {len(finished)} completed / {len(cases)-len(finished)} failed, out of {len(cases)} runs.",
        f"Completed-run steady limits agree with the nominal resistor equation within {100*result['largest_completed_steady_relative_error']:.5f}%.",
        f"Reference: Q3 off {low_expected*1000:.4f} mA; Q3 on {high_expected:.7f} A.",
        f"Completed-run peak currents span {result['completed_peak_range_a'][0]:.7f}..{result['completed_peak_range_a'][1]:.7f} A.",
        'That peak sensitivity and three solver aborts prevent promotion. A smooth',
        'pin law recovers the 1 us Trap case but still fails 0.25 us Gear at startup.',
        'Current balance at the ILIM pin is checked independently against the two',
        'actual resistor branch voltages. This is numerical consistency only.','',
        'These component tests are not a substitute for full firmware/circuit tests.',
        'No production firmware, PCB, BOM, accepted power model, supplier or print',
        'package changed. The separate connector-fit problem remains unresolved.','',
        f"{len(protected)} older protected hashes and {len(previous_manifest)} prior diagnostic files verified unchanged.",'',
        'NEXT: inspect the zero-current startup failure and obtain/measure dynamic',
        'ILIM behavior before promoting a pin-law implementation. Do not choose',
        'only a passing solver configuration or call steady-state agreement a',
        'transient/hardware validation.','',
        'Datasheet source: https://www.ti.com/lit/ds/symlink/tps22950.pdf (9.3.3).',
        'Model basis: reference-review/U10-table-port.lib, TI 2020 parameter model.','',
        'RUNS']
    lines += [('COMPLETE' if c['completed'] else 'FAILED')+' '+c['family']+'/'+c['case']+f" end={c['end_s']:.12g}s" for c in cases]
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')

    os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-pin-law-matplotlib')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(11,7))
    chosen=[('u10-pin-law-trial','gain1-eps1e-09-trap-step5e-07','First law / Trap 0.5 us'),
            ('u10-smooth-pin-law-trial','gain1-eps1e-09-trap-step1e-06','Smooth law / Trap 1 us'),
            ('u10-smooth-pin-law-trial','gain1-eps1e-09-trap-step5e-07','Smooth law / Trap 0.5 us')]
    for family,name,label in chosen:
        t=traces[(family,name)]; x=np.array(t['t'])*1000;y=np.array(t['isense_a'])
        axes[0].plot(x,y,label=label,linewidth=1)
        mask=(x>=11.00325)&(x<=11.0036)
        axes[1].plot((x[mask]-11)*1000,y[mask],label=label,linewidth=1,marker='.',markersize=3)
    for ax in axes:
        ax.axhline(high_expected,color='gray',linestyle='--',linewidth=.8)
        ax.grid(alpha=.2);ax.set_ylabel('U10 sensed output current (A)')
    axes[0].axhline(low_expected,color='gray',linestyle='--',linewidth=.8)
    axes[0].axvspan(8,10,color='gray',alpha=.12,label='USB disconnected')
    axes[0].set(xlabel='Simulation time (ms)',xlim=(0,14),ylim=(-.02,1.16))
    axes[0].legend(loc='center right',fontsize=8)
    axes[1].set(xlabel='Time after final GPIO ramp begins (us)',title='Actual saved samples at the high-current transition')
    fig.suptitle('U10: steady limits recovered; transient model still unqualified',fontweight='bold')
    fig.text(.5,.025,'9 completed runs, 3 failed. Plot shows three completed runs only; all failures are retained in report.txt.\n'
             'Bench source/load, actual U10 resistor/Q3/capacitor connections. No MCU, U4 or full-pager claim.',ha='center',fontsize=9)
    fig.tight_layout(rect=[0,.075,1,.95]);fig.savefig(OUT/'trial-comparison.png',dpi=150);plt.close(fig)
    files=[p for p in OUT.iterdir() if p.is_file() and p.name!='evidence-manifest.json']
    files += [Path(__file__),HERE/'u10_pin_law_trial.py',HERE/'u10_smooth_pin_law_trial.py',HERE/'u10-smooth-pin-law-runner.patch']
    manifest={**inputs,**{str(p.relative_to(ROOT)):sha(p) for p in files}}
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['status','completed','failed','largest_completed_steady_relative_error','completed_peak_range_a']}),flush=True)


if __name__=='__main__': main()
