import sys,json,pathlib
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from circuit import Circuit,node
c=Circuit();c.inputs(5,22000,10000,0,3.3,.02)
for n in ['xu4a.x_u1.x_u7.inp','xu4a.x_u1.x_u7.inn','xu4a.x_u1.x_u7.innnew','xu4a.x_u1.x_u7.out','xu4a.x_u1.x_u7.vmid','xu4a.x_u1.v+_buff','xu4a.x_u1.v-_buff']:
 c.cmd('save v('+n+')')
r=c.initial();print('settled',r,flush=True)
c.inputs(0,56000,10000,0,3.3,.02)
try:r=c.advance(.3);print('finished',r)
except Exception as e:
 r=c.sample();r['time_s']=c.value('time')
 for n in ['xu4a.x_u1.x_u7.innnew','xu4a.x_u1.x_u7.out','xu4a.x_u1.x_u7.vmid','xu4a.x_u1.v+_buff','xu4a.x_u1.v-_buff']:
  r[n]=c.voltage(n)
 print('failure',json.dumps(r,indent=2));(HERE/'original-failure.json').write_text(json.dumps({'error':str(e),'values':r},indent=2))
finally:(HERE/'original-ngspice.log').write_text('\n'.join(c.lines))
