"""Actual Q2/R70/R71/D3/C70/M1 topology; stalled motor and assumed L bounds."""
import pathlib,sys,json
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice,pins,node,VALUES
s=Spice();checks=[];rows=[]
for mh in [.1,1,10]:
 lines=['Actual motor branch qualification',f'.include "{HERE}/models/active.lib"',f'Vrail {node("+3V3")} 0 3.3',f'Ven {node("MOTOR_EN")} 0 PWL(0 0 1m 0 1.0001m 3.3 5m 3.3 5.0001m 0)']
 for ref in ['R70','R71','C70','C71']:lines.append(f'{ref} {pins(ref,[1,2])} {VALUES[ref]}')
 lines += [f'XQ2 {pins("Q2",[1,2,3])} AO3400A_SWITCH',f'D3 {pins("D3",[2,1])} SS14_BOUND','.model SS14_BOUND D(Is=20u N=1.2 Rs=.1 Cjo=100p)',f'Rmotor {node("+3V3")} ml 28',f'Lmotor ml {node("MOTOR_N")} {mh}m','.save all','.options method=gear reltol=.0005','.end']
 d='\n'.join(lines);(HERE/'qualification'/f'motor-{mh:g}mH.cir').write_text(d);s.cmd('destroy all');s.load(d);s.cmd('tran .1u 10m 0 .1u')
 def vec(n):
  v=s.lib.ngGet_Vec_Info(n.encode()).contents;return [v.real[i] for i in range(v.length)]
 t=vec('time');i=vec('i(Lmotor)');vd=vec('v('+node('MOTOR_N')+')');vg=vec('v('+node('MOTOR_GATE')+')')
 c=[dict(check='completed',passed=abs(t[-1]-.01)<1e-7),dict(check='stalled current within Rmin bound',value=max(i),passed=.115<max(i)<.12),dict(check='D3 clamps positive flyback',value=max(vd),passed=3.3<max(vd)<3.9),dict(check='off current decays',value=i[-1],passed=abs(i[-1])<1e-6)]
 checks.extend(dict(inductance_mh=mh,**x) for x in c)
 rows.extend(dict(inductance_mh=mh,t=t[j],motor_a=i[j],drain_v=vd[j],gate_v=vg[j]) for j in range(0,len(t),100))
(HERE/'qualification/motor.json').write_text(json.dumps(dict(scope='Rmin from motor sheet; L, diode and FET dynamic parameters assumed; no mechanical/back-EMF qualification',checks=checks,passed=all(x['passed'] for x in checks)),indent=2))
(HERE/'qualification/motor-trace.json').write_text(json.dumps(rows));(HERE/'qualification/motor.log').write_text('\n'.join(s.lines));print(json.dumps(checks,indent=2))
