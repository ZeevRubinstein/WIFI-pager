import sys,pathlib,json,argparse,re
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from circuit import Spice,deck,node,NODES
ap=argparse.ArgumentParser();ap.add_argument('variant');a=ap.parse_args()
original=(HERE.parent/'models/TLV7041.lib').read_text()
s=original
if a.variant in ['iq','bias','iq-rc100p','iq-rc1n','iq-normalized']:
 s=s.replace('I_I1         V+ 0 DC 335n', 'B_I1         V+ V- I={335n*LIMIT(V(V+,V-)/.01,0,1)}')
if a.variant=='bias':
 s=s.replace('I_I2         IN+ 0 DC 2p', 'B_I2         IN+ V- I={2p*LIMIT(V(V+,V-)/.01,0,1)}')
 s=s.replace('I_I3         IN- 0 DC 2p', 'B_I3         IN- V- I={2p*LIMIT(V(V+,V-)/.01,0,1)}')
if a.variant in ['normalized','iq-normalized']:
 s=s.replace('IF( ( V(OUT) < V(VMID) ),(V(INN) + (V(VH))),( V(INN) - V(VH) ) )', 'IF( V(STATE)<.5, (V(INN)+V(VH)), (V(INN)-V(VH)) )')
 s=s.replace('EOUT OUT 0 VALUE = { IF( ( V(INP) > V(INNNEW) ), V(VDD), V(VSS) ) }','ESTATE STATE 0 VALUE = { IF(V(INP)>V(INNNEW),1,0) }\nEOUT OUT 0 VALUE = { IF(V(STATE)>.5,V(VDD),V(VSS)) }')
if a.variant=='supply-clamp':
 s=s.replace('X_U1 V+ V- V+_BUFFER V-_BUFFER SUPPLY_BUFFER1','X_U1 V+ V- V+_BUFFER V-_BUFFER SUPPLY_BUFFER_POWER')
 s+='\n.SUBCKT SUPPLY_BUFFER_POWER VP VN BP BN\nEVP BP 0 VALUE={MAX(V(VP),V(VN))}\nEVN BN 0 VALUE={V(VN)}\n.ENDS\n'
if '-rc' in a.variant:
 cap='1e-10' if '100p' in a.variant else '1e-9'
 block='';out=[]
 for line in s.splitlines():
  if line.lower().startswith('.subckt '):block=line.split()[1]
  if line.startswith('C1 ') and block!='SUPPLY_BUFFER1':line=line.replace('1e-12',cap)
  out.append(line)
 s='\n'.join(out)+'\n'
model=HERE/(a.variant+'.lib');model.write_text(s)
d=deck().replace(str(HERE.parent/'models/TLV7041.lib'),str(model))
# Capture the actual model's internal nodes; no external circuit modifications.
d=d.replace('.save ','.save v(xu4a.x_u1.x_u7.innnew) v(xu4a.x_u1.x_u7.out) v(xu4a.x_u1.v+_buff) ')
c=Spice();c.load(d)
for cmd in ['alter Vusb = 5','alter Rhost = 22000','alter Ven2 = 3.3','alter Rload = 165','stop when time > .25','tran .00005 2 0 .00005 uic'] : c.cmd(cmd)
r={'variant':a.variant,'initial_time':c.value('time')}
try:
 for usb,t in [(0,.45),(5,.65),(0,.85),(5,1.05)]:
  c.cmd('alter Vusb = '+str(usb));c.cmd('delete all');c.cmd(f'stop when time > {t}');c.cmd('resume');tt=c.value('time')
  r[str(t)]={'time':tt,**{n:c.voltage(node(n)) for n in ['VBUS','TEMP_OK','CHG_CE_N','VBAT','+3V3']}}
  assert t<=tt<=t+.000051
 r['pass']=True
except Exception as e:r['pass']=False;r['error']=str(e)
(HERE/(a.variant+'-result.json')).write_text(json.dumps(r,indent=2));(HERE/(a.variant+'-log.txt')).write_text('\n'.join(c.lines));print(json.dumps(r,indent=2))
