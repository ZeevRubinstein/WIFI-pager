"""Measure charger presence thresholds against SLUS810N, including direction."""
import json,sys,pathlib
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
s=Spice();checks=[];results=[]
for name,lo,hi,bat,rise,fall,inverted in [('UVLO',2.8,3.5,2.5,3.3,3.05,False),('input-detect',3.64,3.72,3.6,3.68,3.66,False),('OVP',10.2,10.7,3.8,10.5,10.325,True)]:
 d=f'''BQ24074 {name} qualification
.include "{HERE}/models/active.lib"
Vin vin 0 PWL(0 {lo} 1m {lo} 3m {hi} 4m {hi} 6m {lo})
Vbat bat 0 {bat}
Vout out 0 4.4
Riset iset 0 3.65k
Rilim ilim 0 3.65k
Rts ts 0 10k
Vpull pull 0 3.3
Rpg pull pg 100k
Rchg pull chg 100k
XU2 ts bat bat vin vin 0 pg 0 chg out out ilim vin tmr iterm iset 0 BQ24074_FUNCTIONAL
.options method=trap reltol=.0005
.save v(vin) v(xu2.present)
.end
'''
 s.cmd('destroy all');s.load(d);s.cmd('tran 1u 6m 0 1u')
 def vec(n):
  v=s.lib.ngGet_Vec_Info(n.encode()).contents;return [v.real[i] for i in range(v.length)]
 t=vec('time');vin=vec('v(vin)');state=vec('v(xu2.present)');edges=[dict(t=t[i],vin=vin[i],present=state[i]>.5) for i in range(1,len(t)) if (state[i]>.5)!=(state[i-1]>.5)]
 checks.append(dict(check=name+' completes',passed=abs(t[-1]-.006)<1e-9))
 checks.append(dict(check=name+' exactly two transitions (no chatter)',passed=len(edges)==2,value=edges))
 if len(edges)==2:
  checks.append(dict(check=name+' rising threshold',passed=abs(edges[0]['vin']-rise)<.002,value=edges[0]['vin']))
  checks.append(dict(check=name+' falling threshold',passed=abs(edges[1]['vin']-fall)<.002,value=edges[1]['vin']))
  checks.append(dict(check=name+' output polarity',passed=edges[0]['present']==(not inverted) and edges[1]['present']==inverted))
 results.append(dict(name=name,edges=edges));(HERE/'qualification'/('U2-'+name+'-hysteresis.cir')).write_text(d)
r=dict(checks=checks,passed=all(c['passed'] for c in checks),results=results)
(HERE/'qualification/U2-hysteresis.json').write_text(json.dumps(r,indent=2));(HERE/'qualification/U2-hysteresis.log').write_text('\n'.join(s.lines));print(json.dumps(r,indent=2));sys.exit(0 if r['passed'] else 1)
