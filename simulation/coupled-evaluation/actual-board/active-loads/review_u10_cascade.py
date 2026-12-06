"""Audit archived cascade trials without changing any model, circuit or trace."""
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re

import numpy as np
os.environ.setdefault('MPLCONFIGDIR', '/tmp/pager-pin-law-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from review_u10_turnon_diagnostics import cap_limits

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUT = HERE/'u10-cascade-review'
RUNS = HERE/'u10-cascade-trial'
REPLAYS = HERE/'u10-cascade-serialized-trial'
CONTRACT = HERE/'u10-cascade-contract.json'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cards(text):
    records = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('*') or line.lower().startswith('.func u10_ns'):
            continue
        if line.startswith('+'):
            assert records
            records[-1] += ' ' + line[1:].strip()
        else:
            records.append(line)
    return [' '.join(line.split()) for line in records]


def integrate(y, t):
    return float(np.sum((y[:-1]+y[1:])*0.5*np.diff(t)))


def window_mean(t, v, window):
    a,b = window
    tt = np.concatenate(([a],t[(t>a)&(t<b)],[b]))
    return integrate(np.interp(tt,t,v),tt)/(b-a)


def crossings(t, v):
    i = np.where(((v[:-1]<=.5)&(v[1:]>.5)) | ((v[:-1]>=.5)&(v[1:]<.5)))[0]
    return t[i]+(.5-v[i])*(t[i+1]-t[i])/(v[i+1]-v[i])


def compare(a, b, limits):
    t = np.union1d(a['t'],b['t'])
    out_delta = float(np.max(np.abs(np.interp(t,a['t'],a['out'])-np.interp(t,b['t'],b['out']))))
    current_difference = np.abs(np.interp(t,a['t'],a['input_a'])-np.interp(t,b['t'],b['input_a']))
    current_index = int(np.argmax(current_difference))
    current_delta = float(current_difference[current_index])
    peaks = []
    for d in (a,b):
        i = int(np.argmin(d['input_a']))
        peaks.append(dict(time_s=float(d['t'][i]),source_a=float(-d['input_a'][i]),vin_v=float(d['vin'][i]),
                          bench_ohmic_prediction_a=float((5-d['vin'][i])/.151)))
    charges = [integrate(-d['input_a'],d['t']) for d in (a,b)]
    charge_delta = abs(charges[0]-charges[1])
    charge_limit = limits['input_charge_difference_absolute_c']+limits['input_charge_difference_relative']*max(map(abs,charges))
    ca,cb = [crossings(d['t'],d['on']) for d in (a,b)]
    crossing_delta = float(np.max(np.abs(ca-cb))) if len(ca)==len(cb) and len(ca)>0 else None
    windows = []
    for w in limits['steady_windows_s']:
        means = [window_mean(d['t'],d['out'],w) for d in (a,b)]
        allowed = limits['steady_vout_difference_absolute_v']+limits['steady_vout_difference_relative']*max(map(abs,means))
        windows.append(dict(window=w,means_v=means,difference_v=abs(means[0]-means[1]),allowed_v=allowed,pass_=abs(means[0]-means[1])<=allowed))
    gates = {
        'vout':out_delta<=limits['max_vout_difference_v'],
        'input_current':current_delta<=limits['max_input_current_difference_a'],
        'charge':charge_delta<=charge_limit,
        'on_crossings':crossing_delta is not None and crossing_delta<=limits['on_int_half_crossing_time_difference_s'],
        'steady_windows':all(w['pass_'] for w in windows),
    }
    return dict(max_vout_difference_v=out_delta,max_input_current_difference_a=current_delta,
                max_current_difference_time_s=float(t[current_index]),source_peaks=peaks,
                source_peak_time_difference_s=abs(peaks[0]['time_s']-peaks[1]['time_s']),
                source_peak_difference_a=abs(peaks[0]['source_a']-peaks[1]['source_a']),
                input_charges_c=charges,input_charge_difference_c=charge_delta,input_charge_allowed_c=charge_limit,
                on_crossings_s=[ca.tolist(),cb.tolist()],crossing_difference_s=crossing_delta,
                steady_windows=windows,gates=gates,passed=all(gates.values()))


def main():
    OUT.mkdir(exist_ok=True)
    contract = json.loads(CONTRACT.read_text())
    protected = json.loads((HERE/'u10-pin-law-review/verification.json').read_text())['protected_sha256']
    for p,h in protected.items():
        assert sha(ROOT/p)==h,p
    prior_manifests = {}
    for folder in ['u10-turnon-diagnosis','u10-solver-diagnosis','u10-solver-comparison','u10-pin-law-review']:
        manifest = json.loads((HERE/folder/'evidence-manifest.json').read_text())
        for p,h in manifest.items():
            assert sha(ROOT/p)==h,p
        prior_manifests[folder] = len(manifest)
    results,traces,archives = {},{},{}
    counts = Counter()
    expected = Counter(['E_U3_ABM1','E_U3_ABM2','E_U1_ABM4','E_U1_ABM16','E_U1_ABM3',
                        'G_U1_ABMII4','E_U1_ABM15','E_U2_ABM6','E_U2_ABM5',
                        'E_ABMGATE','E_ABMGATE','E_ABMGATE','E_ABMGATE','EHYS','EOUT'])
    for f in sorted(RUNS.glob('*/result.json'))+sorted(REPLAYS.glob('*/result.json')):
        p = f.parent
        r = json.loads(f.read_text())
        for path,h in r['inputs'].items():
            assert sha(Path(path))==h,(p.name,path)
        assert sha(p/'model.lib')==r['model_sha256']
        original = [Path(x) for x in r['inputs'] if x.endswith('/model.lib') or x.endswith('/U10-table-port.lib')]
        assert len(original)==1
        old,new = cards(original[0].read_text()),cards((p/'model.lib').read_text())
        assert len(old)==len(new)
        changed = [(a,b) for a,b in zip(old,new) if a!=b]
        assert Counter(a.split()[0] for a,b in changed)==expected
        assert all(a.split()[:3]==b.split()[:3] for a,b in changed)
        olddeck = [Path(x) for x in r['inputs'] if x.endswith('/test.cir')]
        assert len(olddeck)==1
        reconstructed = (p/'test.cir').read_text().replace(str(p/'model.lib'),str(original[0]))
        reconstructed = reconstructed.replace(f".options method={r['settings']['method']} reltol=.0005",'.options method=gear reltol=.0005')
        reconstructed = reconstructed.replace('.ic v(xu10.u2_cap)=0 v(xu10.u2_n14682998)=0\n','')
        assert reconstructed==olddeck[0].read_text()
        timeout = 'watchdog' in str(r.get('error')).lower()
        r['reported_completed'] = r['completed']
        if timeout:
            r['completed'] = False
        status = 'timeout' if timeout else ('completed' if r['completed'] else 'aborted')
        log = (p/'solver.log').read_text()
        trouble = re.findall(r'Timestep too small;[^\n]+',log)
        r['status'] = status
        r['trouble'] = trouble[-1] if trouble else None
        r['unchanged_original_cards'] = len(old)-15
        if (p/'trace.json.gz').exists() and not timeout:
            d = {k:np.asarray(v,dtype=float) for k,v in json.loads(gzip.decompress((p/'trace.json.gz').read_bytes())).items()}
            assert all(v.shape==d['t'].shape and np.isfinite(v).all() for v in d.values())
            assert np.all(np.diff(d['t'])>0)
            assert r['completed']==bool(abs(d['t'][-1]-.014)<=1e-12)
            assert abs(d['cap'][0])<1e-12 and abs(d['delay_node'][0])<1e-12
            width = r['settings']['width']
            sb = .5*(1+np.tanh((d['cap']-.5)/width))
            sq = d['vin']*.5*(1+np.tanh((d['on']-.5)/width))
            r['saved_source_equation_max_residual_v'] = {
                'buffer_drive':float(np.max(np.abs(d['buffer_drive']-sb))),
                'quiescent_drive':float(np.max(np.abs(d['quiescent_drive']-sq)))}
            r['last_sample'] = {k:float(v[-1]) for k,v in d.items()}
            traces[p.name] = d
        else:
            assert status=='timeout',p
        if p.name in results:
            assert p.parent==REPLAYS and results[p.name]['status']=='timeout'
            original_dir = RUNS/p.name
            assert (p/'model.lib').read_bytes()==(original_dir/'model.lib').read_bytes()
            replay_deck = (p/'test.cir').read_text().replace(str(p/'model.lib'),str(original_dir/'model.lib'))
            assert replay_deck==(original_dir/'test.cir').read_text()
            archives[p.name] = results[p.name]
            r['identical_model_and_deck_replay'] = True
        results[p.name] = r
    assert len(results)==18, len(results)
    assert len(archives)==3, len(archives)
    counts = Counter(r['status'] for r in results.values())
    comparisons = []
    name = lambda m,w,method,step:f'{m}-w{w:g}-{method}-s{step:g}'
    for m in ('parent','pin','smooth'):
        pairs = []
        for step in (2.5e-7,1.25e-7):
            pairs.append(('width',name(m,1e-4,'gear',step),name(m,1e-5,'gear',step)))
        for w in (1e-4,1e-5):
            pairs.append(('step',name(m,w,'gear',2.5e-7),name(m,w,'gear',1.25e-7)))
        pairs.append(('method',name(m,1e-5,'gear',1.25e-7),name(m,1e-5,'trap',1.25e-7)))
        pairs.append(('coarse_width_diagnostic',name(m,1e-3,'gear',2.5e-7),name(m,1e-4,'gear',2.5e-7)))
        for label,a,b in pairs:
            rr = dict(model=m,kind=label,cases=[a,b],available=results[a]['completed'] and results[b]['completed'])
            if rr['available']:
                rr.update(compare(traces[a],traces[b],contract['acceptance']))
            comparisons.append(rr)
    required = [r for r in comparisons if r['kind']!='coarse_width_diagnostic']
    accepted = counts['completed']==18 and all(r.get('passed',False) for r in required)
    observations = []
    for p in sorted((HERE/'u10-cascade-truncation-trace').glob('*/retries.json')):
        d = json.loads(p.read_text())
        assert d['all_prior_trace_samples_identical']
        for f,h in d['inputs'].items():
            assert sha(Path(f))==h,f
        events,hits = [],Counter()
        for e in d['events']:
            if not e['capacitors']:
                continue
            limits = cap_limits(e)
            best = limits[0]
            matches = abs(best['step_s']/e['next_step_s']-1)<1e-10
            if matches:
                hits[best['name']]+=1
            events.append(dict(time_s=e['time_s'],attempt_s=e['attempted_step_s'],next_s=e['next_step_s'],
                               matches=matches,minimum=best,
                               equal_minima=[r['name'] for r in limits if abs(r['step_s']/best['step_s']-1)<1e-10],
                               largest_rhs_change=sorted(e['rows'],key=lambda r:r['ratio'],reverse=True)[0]))
        observations.append(dict(case=d['case'],rejected_steps=d['rejected_steps_observed'],
                                 all_trace_samples_identical=True,reconstructed_capacitor_steps=dict(hits),events=events))
    assert len(observations)==2
    summary = dict(created_at_utc=datetime.now(timezone.utc).isoformat(),
                   scope=contract['scope'], numerical_candidate_accepted=accepted,release_ready=False,
                   counts=dict(counts),protected_hash_count=len(protected),protected_sha256=protected,
                   cases=results,comparisons=comparisons,archived_timeouts=archives,
                   read_only_observations=observations,prior_manifests_verified=prior_manifests,
                   notes=['A timeout is not proof of nonconvergence.',
                          'No full-board/MCU/U4/battery-only execution.',
                          'Unqualified dynamic ILIM laws remain unqualified even when a run completes.',
                          'No changed source is promoted to the accepted circuit model.',
                          'The source-current maximum difference includes an ideal external cable-switch discontinuity. Sub-picosecond event offsets can yield large pointwise differences at this jump; peak amplitudes/times and integrated charge are reported separately. This does not override the original gate or cure incomplete runs.',
                          'The approximately 30.8 A input spike charges C80 through the bench 0.15 ohm source resistance plus 0.001 ohm cable switch; it is not the current through U10 or a validated real USB source model.',
                          'In the 10 uV pin-law startup observation, C_U3_C1 still governs late timestep reductions despite a continuous drive, followed by clamp-source branch residual growth. In the 1 mV parent observation, Q3 Cgs governs final matched reductions at GPIO ramp start, followed by current-comparator source branch residual growth. This is numerical diagnosis, not a physical PCB fault.',
                          'Next inspect ideal-source equation conditioning and event handling; do not promote a passing width or repeat the same global width sweep.'])
    (OUT/'verification.json').write_text(json.dumps(summary,indent=2)+'\n')
    fig,axes = plt.subplots(2,3,figsize=(15,7),sharex=True)
    colors = {1e-3:'#226caa',1e-4:'#dc7c21',1e-5:'#27845b'}
    for j,m in enumerate(('parent','pin','smooth')):
        for w in (1e-3,1e-4,1e-5):
            key = name(m,w,'gear',2.5e-7)
            r = results[key]
            label = f'{w*1e6:g} µV: {r["status"]}'
            if key in traces:
                d = traces[key]
                axes[0,j].plot(d['t']*1000,d['out'],color=colors[w],label=label,lw=1.1)
                axes[1,j].plot(d['t']*1000,-d['input_a'],color=colors[w],lw=1.1)
                if not r['completed']:
                    axes[0,j].plot(d['t'][-1]*1000,d['out'][-1],'x',color=colors[w],ms=8)
            else:
                axes[0,j].plot([],[],color=colors[w],label=label)
        axes[0,j].set_title({'parent':'Original fixed-RLIM TI parent','pin':'Authored ILIM law','smooth':'Authored smooth ILIM law'}[m])
        axes[0,j].legend(loc='upper right',fontsize=8)
        for ax in axes[:,j]:
            ax.axvline(8,color='#888888',lw=.6,ls='--')
            ax.axvline(10,color='#888888',lw=.6,ls='--')
            ax.grid(alpha=.18)
            ax.set_xlim(0,14)
        axes[1,j].set_xlabel('Time (ms); unplug 8 ms / replug 10 ms')
    axes[0,0].set_ylabel('U10 output (V)')
    axes[1,0].set_ylabel('Source current (A)')
    fig.suptitle('U10 coherent-logic experiment — actual saved traces\nNumerical candidate NOT accepted; no full-board or silicon qualification',fontsize=13)
    fig.tight_layout(rect=(0,0,1,.92))
    fig.savefig(OUT/'cascade-results.png',dpi=160)
    plt.close(fig)
    lines = ['U10 cascade numerical review — '+datetime.now(timezone.utc).isoformat(),
             'NUMERICAL CANDIDATE ACCEPTED: '+str(accepted),
             'Counts: '+str(dict(counts)),
             '15 behavioral source equations changed; all other cards, passive values and connections preserved.',
             'Protected artifacts verified: '+str(len(protected)),
             'No full-board, firmware, U4, battery-only, silicon or print qualification.','']
    lines.extend(f'{k}: {v["status"]}, end={v.get("end_s")}, {v.get("trouble")}' for k,v in results.items())
    lines.append('\nConsistency comparisons:')
    for r in comparisons:
        lines.append(f'{r["model"]}/{r["kind"]}: '+('unavailable: incomplete run' if not r['available'] else f'pass={r["passed"]}, max dV={r["max_vout_difference_v"]:.8g}, max dI={r["max_input_current_difference_a"]:.8g}, gates={r["gates"]}'))
        if r['available']:
            lines.append(f'  Source peak delta={r["source_peak_difference_a"]:.8g} A, event delta={r["source_peak_time_difference_s"]:.8g} s, charge delta={r["input_charge_difference_c"]:.8g} C; maximum pointwise current difference at {r["max_current_difference_time_s"]:.16g} s.')
    lines.append('\nRead-only failure observations:')
    for observation in observations:
        lines.append(f'{observation["case"]}: {observation["rejected_steps"]} rejected steps observed; identical original traces; reconstructed capacitor minima {observation["reconstructed_capacitor_steps"]}')
    lines.extend(['',*summary['notes']])
    (OUT/'report.txt').write_text('\n'.join(lines)+'\n')
    files = [Path(__file__),CONTRACT,HERE/'u10_cascade_trial.py',HERE/'u10_cascade_serialized_trial.py',
             HERE/'u10-cascade-replay-contract.json',HERE/'u10-cascade-serialization-fix.patch']
    files += [HERE/'u10_cascade_truncation_trace.py',HERE/'review_u10_turnon_diagnostics.py']
    files += list((HERE/'u10-cascade-truncation-trace').rglob('*'))
    files += list(RUNS.rglob('*'))+list(REPLAYS.rglob('*'))+[OUT/'verification.json',OUT/'report.txt',OUT/'cascade-results.png']
    manifest = {str(p.relative_to(ROOT)):sha(p) for p in files if p.is_file()}
    (OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(dict(counts=dict(counts),accepted=accepted,protected=len(protected),manifest_files=len(manifest))))


if __name__ == '__main__':
    main()
