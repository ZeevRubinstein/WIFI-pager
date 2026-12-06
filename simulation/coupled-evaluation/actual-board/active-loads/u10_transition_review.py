"""Audit and draw the failed U10 transition experiments without hiding failures."""
import bisect
import gzip
import hashlib
import json
from pathlib import Path
import math

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
OUT = HERE / 'u10-transition-review'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

protected = {}
for name, base in [('', PROJECT), ('reference-review', HERE/'reference-review'),
                   ('u10-pin-feedback', HERE/'u10-pin-feedback')]:
    manifest = HERE / name / 'evidence-manifest.json'
    for path, expected in json.loads(manifest.read_text()).items():
        target = base / path
        actual = sha(target)
        assert actual == expected, ('Protected evidence changed', str(target))
        protected[str(target.relative_to(PROJECT))] = actual
known = {
    'design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb':
        'c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379',
    'design-studies/compact-radio/electronics/Pager-Compact-direct-pcbway.kicad_pcb':
        '7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d',
    'design-studies/compact-radio/quotes/2026-12-04-direct/quote-data.json':
        '4df11a99adc74c5bfaabdd7a19b33208144427e80f999ec3c19d50f513c49347',
    'simulation/coupled-evaluation/actual-board/build/pager.bin':
        '47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b',
}
for path, expected in known.items():
    assert sha(PROJECT / path) == expected, path
    protected[path] = expected

cases = []
for path in sorted(OUT.glob('*/result.json')):
    r = json.loads(path.read_text())
    log = (path.parent/'solver.log').read_text()
    for input_path, expected in r['inputs'].items():
        assert sha(Path(input_path)) == expected
    # First six immutable diagnostic records predate the explicit candidate
    # hash field. Their unchanged model hash is already in the input ledger.
    model_input = next(v for k,v in r['inputs'].items() if Path(k).name=='model.lib')
    expected_model = r.get('candidate_model_sha256', model_input)
    assert sha(path.parent/'model.lib') == expected_model
    with gzip.open(path.parent/'trace.json.gz', 'rt') as f:
        trace = json.load(f)
    n = len(trace['t'])
    assert all(len(v) == n and all(math.isfinite(x) for x in v) for v in trace.values())
    assert all(b > a for a, b in zip(trace['t'], trace['t'][1:]))
    assert r['points'] == n and r['end_s'] == trace['t'][-1]
    assert r['completed'] == (abs(trace['t'][-1]-.014) < r['settings']['step'])
    if not r['completed']:
        assert 'Timestep too small' in log
    assert r['pin_kcl_max_a'] < 1e-7
    cases.append({'name': path.parent.name, 'completed': r['completed'],
                  'end_s': r['end_s'], 'settings': r['settings'],
                  'pin_kcl_max_a': r['pin_kcl_max_a'],
                  'result_sha256': sha(path),
                  'trace_sha256': sha(path.parent/'trace.json.gz')})
assert len(cases) == 9
assert sum(c['completed'] for c in cases) == 1

def read_case(gain):
    path = OUT / f'pin-voltage-gain{gain}-step1e-06-load1-init19100-tau0-trap-5e-07'
    with gzip.open(path/'trace.json.gz', 'rt') as f:
        return json.load(f)

t = read_case(1)
first = bisect.bisect_left(t['t'], .011001)
last = len(t['t'])-1
delta_t = t['t'][last]-t['t'][first]
# Q3 stays OFF throughout this witness interval: its modeled turn-on is 1.10 V.
assert max(t['gate'][first:]) < 1.10
assert min(t['q3_drain'][first:]) > .45
charge_cgd = 50e-12 * ((t['gate'][last]-t['q3_drain'][last]) -
                       (t['gate'][first]-t['q3_drain'][first]))
charge_r81 = sum(-.5*(t['r81_a'][i]+t['r81_a'][i+1]) * (t['t'][i+1]-t['t'][i])
                 for i in range(first, last))
# Difference includes Q3's approximately 1 nA reverse diode leakage. This is
# a charge-balance check from separate current integration and voltage change.
charge_relative_error = abs(charge_cgd-charge_r81)/abs(charge_cgd)
assert charge_relative_error < .001
raw_resistance = t['ilim'][last] / t['mirror_a'][last]
assert raw_resistance > 50000 and t['r_inferred'][last] == 20500
assert abs(t['r80_a'][last] - 24.1876964e-6) < 1e-9
witness = {
    'start_s': t['t'][first], 'end_s': t['t'][last],
    'q3_cgd_charge_c': charge_cgd, 'reverse_r81_charge_c': charge_r81,
    'charge_relative_difference': charge_relative_error,
    'average_capacitive_current_a': charge_cgd/delta_t,
    'r80_current_a': t['r80_a'][last], 'mirror_current_a': t['mirror_a'][last],
    'raw_voltage_current_ratio_ohm': raw_resistance,
    'model_inferred_resistance_ohm': t['r_inferred'][last],
    'actual_fitted_r80_ohm': 19100,
}

# Analytic review of the extension's reference curve. In an unclipped active
# limiter, Icmd=I+gain*(Vref-Vpin) forces Vpin=Vref, independently of gain.
# The piecewise TI mirror scale combined with the newer datasheet equation
# gives stationary points; record them, without claiming sole failure cause.
knots = [(0,2500),(624,2496),(1190,2380),(2300,2300),(20500,2055)]
def kscale(resistance):
    for (lo, a), (hi, b) in zip(knots, knots[1:]):
        if lo <= resistance <= hi:
            return a+(b-a)*(resistance-lo)/(hi-lo)
    raise ValueError(resistance)
def vref(resistance):
    return 1.18*(resistance/1000)**-1.072*resistance/kscale(resistance)
stationary = []
for (lo,a),(hi,b) in zip(knots,knots[1:]):
    slope=(b-a)/(hi-lo)
    intercept=a-slope*lo
    root=-.072*intercept/(1.072*slope)
    if max(624,lo) < root < hi:
        eps=root*1e-5
        deriv=(vref(root+eps)-vref(root-eps))/(2*eps)
        assert abs(deriv) < 1e-10
        stationary.append({'resistance_ohm':root,'reference_v':vref(root)})

verification = {
    'status':'NOT QUALIFIED: diagnostic progress, all proposed correction trials rejected',
    'scope':'Component bench; no firmware execution or full-board qualification',
    'cases':cases, 'capacitive_witness':witness, 'reference_stationary_points':stationary,
    'protected_hashes':protected,
    'limits':[
        'A capacitive-current contamination of resistance inference is established.',
        'It is not proved to be the sole cause of every convergence failure.',
        'Q3 capacitances are an authored constant-C approximation, not measured charge curves.',
        'No thermal, auto-retry, reverse-blocking or complete dynamic qualification.',
        'No model from this review is promoted to accepted firmware integration.',
    ],
    'primary_source': 'https://www.ti.com/lit/ds/symlink/tps22950.pdf',
}
(OUT/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')

plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
fig, axes = plt.subplots(2,2,figsize=(12,8),layout='constrained')
for gain,color in [(1,'#be3d32'),(5,'#2576a2')]:
    tr=read_case(gain)
    axes[0,0].plot([x*1000 for x in tr['t']],tr['out'],color=color,
                   ls='--' if gain==1 else '-',zorder=3 if gain==1 else 2,
                   label=f'gain {gain}: '+('stops early' if gain==1 else 'completes; unqualified'))
    if gain==1:
        axes[0,0].plot(tr['t'][-1]*1000,tr['out'][-1],'x',color=color,ms=9,zorder=4)
        axes[0,0].annotate('Stops at 11.00298 ms',
            xy=(tr['t'][-1]*1000,tr['out'][-1]),xytext=(8.2,.35),
            arrowprops={'arrowstyle':'->','color':color},fontsize=9,color=color)
axes[0,0].set(xlabel='Time (ms)',ylabel='Output voltage (V)',title='Same circuit; sensitive to model feedback gain')
axes[0,0].legend(fontsize=8,loc='upper left')
idx=[i for i,x in enumerate(t['t']) if .0109995 <= x <= .0110031]
x=[(t['t'][i]-.011)*1e6 for i in idx]
for key,label,color in [('r80_a','Into R80','#2576a2'),('mirror_a','From U10 mirror','#333333')]:
    axes[0,1].plot(x,[t[key][i]*1e6 for i in idx],label=label,color=color)
axes[0,1].plot(x,[-t['r81_a'][i]*1e6 for i in idx],label='From Q3 branch into ILIM',color='#d17a16')
axes[0,1].set(xlabel='Time from Q3 drive ramp (µs)',ylabel='Current (µA)',title='Q3 capacitive current is comparable to mirror current')
axes[0,1].legend(fontsize=8,loc='upper right')
axes[1,0].plot(x,[t['ilim'][i]/max(t['mirror_a'][i],1e-12)/1000 for i in idx],label='Instantaneous V / I',color='#be3d32')
axes[1,0].plot(x,[t['r_inferred'][i]/1000 for i in idx],label='Clamped model inference',color='#d17a16')
axes[1,0].axhline(19.1,color='#333333',ls='--',label='Fitted R80; Q3 still off')
axes[1,0].set(xlabel='Time from Q3 drive ramp (µs)',ylabel='Resistance (kΩ)',title='The ratio is not the resistor value during the ramp')
axes[1,0].legend(fontsize=8,loc='upper left')
xs=[624+i*(20500-624)/1000 for i in range(1001)]
axes[1,1].plot([x/1000 for x in xs],[vref(x) for x in xs],color='#7251a1')
for point in stationary:
    axes[1,1].plot(point['resistance_ohm']/1000,point['reference_v'],'o',color='#be3d32')
axes[1,1].set(xlabel='Inferred resistance (kΩ)',ylabel='Reference voltage (V)',title='Added loop reference is non-monotonic')
for ax in axes.flat:
    ax.grid(alpha=.18)
fig.suptitle('U10 model diagnosis — no PCB changes; not hardware validation',fontsize=15,fontweight='bold')
fig.savefig(OUT/'transition-diagnosis.png',dpi=170)
plt.close(fig)

rows='\n'.join(f"{'COMPLETE' if c['completed'] else 'FAILED'} {c['name']} end={c['end_s']:.12g}s" for c in cases)
report=f'''U10 current-limit transition diagnosis — 6 December 2026

STATUS: NOT QUALIFIED FOR INTEGRATION. PROPOSED CORRECTION REJECTED.

The unchanged experimental IC model was rerun with trapezoidal and Gear
integration at 1 us and 0.5 us, retaining reltol=0.0005. Five of these six
diagnostic cases fail; the known gain-5 control completes. Switching solver
method or halving the step is not a demonstrated fix.

A separate one-line trial restores TI's limit-current feedforward term in
place of the extension's unity measured-current term. It preserves the TI
PMOS/current mirror/gate/reverse circuits, R80/R81/Q3 and both capacitors.
All three trial cases fail (gain 1 at startup; gain 20 and initialization
1000 ohm around the falling Q3 transition). Patches and logs are retained.
The trial is rejected. No accepted integration model was changed.

NEW DIAGNOSIS
At the last gain-1/0.5-us point before failure, Q3 has not switched on:
gate={t['gate'][last]:.9f} V, turn-on threshold=1.10 V in this Q3 model.
U10's ILIM mirror supplies {witness['mirror_current_a']*1e6:.6f} uA;
R80 draws {witness['r80_current_a']*1e6:.6f} uA. Approximately 16.5 uA
enters through R81 from the Q3 branch while its gate-drain capacitor charges.

Independent endpoint-charge / integrated-current comparison over
{witness['start_s']:.12g}..{witness['end_s']:.12g} s:
  Cgd * change(Vgate-Vdrain) = {charge_cgd*1e12:.9f} pC
  integral(-I_R81)          = {charge_r81*1e12:.9f} pC
  relative difference      = {charge_relative_error:.9g}
The small difference includes modeled reverse diode leakage. The ILIM KCL
checks pass at saved samples (worst across runs <100 nA).

The instantaneous pin V/current ratio is {raw_resistance:.3f} ohm, despite
the fitted R80 remaining 19100 ohm and Q3's resistive channel still off.
The extension clamps this ratio to 20500 ohm. Thus its claimed resistance
inference is contaminated by displacement current. This happens in both
the failed gain-1 run and the completed gain-5 control; convergence alone
cannot qualify the inference or the model's transient response.

The original added current-source law Icmd=I+gain*(Vref-Vpin) also cancels
I in its ideal, unclipped active-limit equation. Its reference curve,
combining TI's old piecewise mirror-scale table with the newer current-limit
equation, has stationary points recorded in verification.json. These are
documented numerical concerns, not proof of the sole cause of every failure.

NEXT
Do not add arbitrary filtering, remove Q3 capacitance or force GPIO-dependent
limits to obtain a pass. A pin-consistent dynamic formulation and qualification
against device behaviour are still required; the datasheet's static resistor
equation alone does not validate such a formulation. Preserve the current
functional firmware evidence as limited in scope. Full U10 physical behaviour
also needs thermal/retry/reverse-blocking and hardware checks.

This bench does not execute ESP32 firmware, U4 or the whole populated board.
Q3 is still an authored constant-capacitance approximation. These failures
do not establish a physical PCB fault or a need to alter its electrical design.
The separate connector mating-clearance issue remains unresolved.

PROTECTED FILES
{len(protected)} pre-existing hashes verified: both quoted boards, quote data,
production binary and prior component/integration evidence. No BOM, production
firmware, supplier request or released print package changed.

PRIMARY SOURCE
TI TPS22950 Rev B, section 9.3.3 for the nominal static equation; sections
9.3.1/9.3.4 for current limiting and reverse blocking. The authored model
extensions and diagnosis are not TI-approved implementations.
https://www.ti.com/lit/ds/symlink/tps22950.pdf

RUN RESULTS
{rows}

REPRODUCE ANALYSIS
.tools/geometry/bin/python simulation/coupled-evaluation/actual-board/active-loads/u10_transition_review.py
Per-run settings are recorded in result.json. The runner refuses to overwrite
existing evidence; reruns need a separate output location or archived tree.
'''
(OUT/'report.txt').write_text(report)
manifest={str(p.relative_to(OUT)):sha(p) for p in OUT.rglob('*')
          if p.is_file() and p.name!='evidence-manifest.json'}
manifest['../u10_transition_diagnostics.py']=sha(HERE/'u10_transition_diagnostics.py')
manifest['../u10_transition_review.py']=sha(HERE/'u10_transition_review.py')
(OUT/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps({'cases':len(cases),'completed':sum(c['completed'] for c in cases),
                  'protected_files':len(protected),'charge_relative_difference':charge_relative_error,
                  'raw_ratio_ohm':raw_resistance,'stationary_points':stationary},indent=2))
