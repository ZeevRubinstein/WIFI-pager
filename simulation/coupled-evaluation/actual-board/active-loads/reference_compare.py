"""Derive refinement checks from the current raw case outputs, never stale totals."""
from pathlib import Path
import json,bisect
P=Path(__file__).resolve().parent/'reference-review'
load=lambda name:json.loads((P/(name+'.json')).read_text())
coarse='U10-table-port-trap-dcr0';fine='U10-table-port-trap-dcr0-step5e-07'
a=load(coarse+'-trace');b=load(fine+'-trace')
def interpolator(rows):
 times=[x['t'] for x in rows]
 def f(t):
  i=bisect.bisect_right(times,t)-1;assert 0<=i<len(rows)-1
  x,y=rows[i:i+2]
  return x['out']+(y['out']-x['out'])*(t-x['t'])/(y['t']-x['t'])
 return f
f,g=interpolator(a),interpolator(b)
samples=[dict(t=i*.00005,coarse_v=f(i*.00005),fine_v=g(i*.00005)) for i in range(1,199)]
for v in samples:v['difference_v']=abs(v['coarse_v']-v['fine_v'])
checks={}
for name in [coarse,fine]:
 r=load(name);checks[name+' complete']=r['completed'];assert r['completed'],name
 checks[name+' on']=4.99<r['windows'][0]['min_v']<5.01
 checks[name+' off']=abs(r['last_v'])<.001
 checks[name+' load response']=.5<r['windows'][1]['min_v']<2
 checks[name+' no substantial overshoot']=r['max_v']<5.01 and r['min_v']>-.01
maximum=max(x['difference_v'] for x in samples);checks['50us comparison-grid agreement under 5mV']=maximum<.005
(P/'u10-transition-qualification.json').write_text(json.dumps(dict(checks=checks,passed=sum(checks.values()),total=len(checks),max_sample_difference_v=maximum,sample_count=len(samples),scope='Model transients only, RLIM model still fails actual-circuit requirements',samples=samples),indent=2))
assert all(checks.values()),checks
prefix='U3-table-port-trap-dcr0.02135'
a=load(prefix+'-smooth1e-06-wall150-actual-passives');b=load(prefix+'-step1e-08-smooth1e-06-wall240-actual-passives')
assert a['completed'] and b['completed']
for name in [prefix+'-smooth1e-07-wall240-actual-passives','U3-original-trap-dcr0.02135-wall240-actual-passives']:assert load(name)['completed'],name
r={'coarse_max_step_s':a['step_s'],'fine_max_step_s':b['step_s'],'both_completed':True,'peak_difference_v':abs(a['max_v']-b['max_v']),'coarse_peak_v':a['max_v'],'fine_peak_v':b['max_v'],'heavy_load_min_difference_v':abs(a['windows'][1]['min_v']-b['windows'][1]['min_v']),'heavy_load_max_difference_v':abs(a['windows'][1]['max_v']-b['windows'][1]['max_v']),'interpretation':'Peak is reproduced near 3.49V. Not full waveform convergence: light-load switching phase changes. Scope is the stated component bench.'}
(P/'u3-step-refinement.json').write_text(json.dumps(r,indent=2));print('Derived current model comparisons; full electrical qualification is NOT complete.')
