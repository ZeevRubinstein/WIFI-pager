"""Datasheet operating-point checks, explicitly NOT transistor-model validation."""
import pathlib,sys,json,subprocess,argparse
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
ap=argparse.ArgumentParser();ap.add_argument('--part',choices=['U2','U3','U5','U6','U7','U8','U9','U10']);a=ap.parse_args()
if not a.part:
 for part in ['U2','U3','U5','U6','U7','U8','U9','U10']:
  subprocess.run([sys.executable,__file__,'--part',part],check=True,timeout=90)
 sys.exit(0)
checks=[];decks=[];s=Spice()
def check(name,value,lo,hi):
 checks.append(dict(check=name,value=value,low=lo,high=hi,passed=lo<=value<=hi))
def solve(body,trans=False):
 d='Qualification '+a.part+'\n.include "'+str(HERE/'models/active.lib')+'"\n'
 if a.part=='U7':d+='.include "'+str(HERE/'models/TLV75728P_TRANS-port.lib')+'"\n'
 d+=body+'\n.options method=gear reltol=.0005\n.save all\n.end\n';decks.append(d)
 s.cmd('destroy all');s.load(d);s.cmd('tran 1u 8m 0 1u uic' if trans else 'op')
 if trans:check('transient completes',s.value('time'),.008,.008001)
if a.part=='U2':
 for e1,e2,expected in [(0,0,.095),(3.3,0,.475),(0,3.3,1525/3650),(3.3,3.3,0)]:
  solve(f'''Vin vin 0 5
Vbat bat 0 3.8
Vout out 0 3.9
Vce ce 0 3.3
Ve1 en1 0 {e1}
Ve2 en2 0 {e2}
Riset iset 0 3.65k
Rilim ilim 0 3.65k
Rts ts 0 10k
XU2 ts bat bat ce en2 en1 pg 0 chg out out ilim vin tmr iterm iset 0 BQ24074_FUNCTIONAL
Rpg vin pg 100k
Rchg vin chg 100k''')
  check(f'EN1={e1} EN2={e2} input-current policy',-s.value('i(Vin)'),max(0,expected-.006),expected+.006)
 for ts,ce,expected in [(10000,0,.244),(10000,3.3,0),(1000,0,0),(40000,0,0)]:
  solve(f'''Vin vin 0 5
Vbat bat 0 3.8
Vout out 0 4.4
Vce ce 0 {ce}
Riset iset 0 3.65k
Rilim ilim 0 3.65k
Rts ts 0 {ts}
XU2 ts bat bat ce vin 0 pg 0 chg out out ilim vin tmr iterm iset 0 BQ24074_FUNCTIONAL
Rpg vin pg 100k
Rchg vin chg 100k''')
  check(f'charge CE={ce}, NTC={ts}',s.value('i(Vbat)'),expected-.002,expected+.002)
elif a.part=='U3':
 for vin in [2.4,3.0,3.8,4.4,5.0]:
  for load in [.01,.35,.65]:
   solve(f'''Vin vin 0 {vin}
XU3 out sw2 0 sw1 vin vin 0 vin 0 fb 0 TPS63000_AVERAGE
L1 sw1 sw2 2.2u
Rtop out fb 56k
Rbot fb 0 10k
Rload out 0 {3.3/load}''')
   v=s.voltage('out');check(f'regulation Vin={vin} I={load}',v,3.135,3.465)
   pin=-s.value('i(Vin)')*vin;pout=v*v/(3.3/load)+v*v/66000
   check(f'assumed efficiency accounting Vin={vin} I={load}',pout/pin,.88,.901)
elif a.part=='U5':
 for current in [.0001,.0005,.001,.015]:
  solve(f'Iref 0 ref {current}\nXU5 ref 0 nc LM4040C25_FUNCTIONAL')
  check(f'reference at {current}A',s.voltage('ref'),2.4875,2.5125)
elif a.part=='U6':
 for rp,bits in [(56000,(1,0)),(22000,(0,1)),(10000,(0,0))]:
  solve(f'''Vin vin 0 5
Vdd vdd 0 3.3
Rhost vin cc {rp}
Rdet vin det 900k
R1 vdd out1 100k
R2 vdd out2 100k
XU6 cc cc2 0 det 0 out3 out1 out2 id 0 0 vdd TUSB320LAI_FUNCTIONAL''')
  check(f'Rp={rp} OUT1',int(s.voltage('out1')>2),bits[0],bits[0]);check(f'Rp={rp} OUT2',int(s.voltage('out2')>2),bits[1],bits[1])
elif a.part=='U7':
 for vin in [3.2,3.3,3.6]:
  for current in [.001,.02,.1]:
   solve(f'''Vin vin 0 PWL(0 0 10u {vin})
Cinput vin 0 1u
Cout out 0 1u
Rload out 0 {2.8/current}
XU7 vin 0 vin out nc TLV75728P_TRANS''',True)
   check(f'corrected model regulation Vin={vin} load={current}',s.voltage('out'),2.772,2.828)
 solve('''Vin vin 0 3.3
Ven en 0 PWL(0 0 10u 3.3 5m 3.3 5.001m 0)
Cout out 0 1u
Rload out 0 140
XU7 en 0 vin out nc TLV75728P_TRANS''',True)
 check('disabled output discharges',s.voltage('out'),-.001,.1)
elif a.part=='U8':
 for vdd in [2.5,2.8,3.3]:
  for level in [0,3.3]:
   for oe in [0,3.3]:
    solve(f'''Vdd vdd 0 {vdd}
Vin sig 0 {level}
Voe oe 0 {oe}
Rout out 0 100k
XU8 sig out oe vdd 0 LVC244_STATIC''')
    expected=vdd if level and not oe else 0
    check(f'static level Vdd={vdd} input={level} OE={oe}',s.voltage('out'),expected-.01,expected+.01)
elif a.part=='U9':
 for e1,e2,total in [(0,0,0),(3.3,0,.01981),(0,3.3,.03962),(3.3,3.3,.05943)]:
  body=f'''Vin vin 0 PWL(0 0 10u 3.3)
Cout out 0 1u
Ve1 en1 0 {e1}
Ve2 en2 0 {e2}
Rset iset 0 10.5k
XU9 iset d5 d4 d3 d2 d1 0 out c2p c1p c1n c2n vin 0 en1 en2 0 TPS60230_AVERAGE
Roff out 0 1meg
Rd5 d5 0 1meg
'''
  for i in range(1,5):body+=f'Bled{i} out d{i} I={{MAX(0,(V(out,d{i})-3.1)/5)}}\n'
  solve(body,True)
  check(f'four-channel LED current EN={e1}/{e2}',s.value('i(v.xu9.vpump)'),total-.0001,total+.0001)
  check(f'charge-pump energy ratio EN={e1}/{e2}',-s.value('i(Vin)'),total*1.5,max(.00001,total*1.5+.0011))
elif a.part=='U10':
 for r,lo,hi in [(19100,.045,.060),(1137,.95,1.10)]:
  solve(f'''Vin vin 0 5
Vout out 0 4
Rlim ilim 0 {r}
XU10 flt 0 ilim vin vin out TPS22950_FUNCTIONAL
Rflt vin flt 10k''')
  check(f'current-limit resistor {r}',-s.value('i(Vin)'),lo,hi)
 solve('''Vin vin 0 0
Vout out 0 5
Rlim ilim 0 19.1k
XU10 flt 0 ilim vin vin out TPS22950_FUNCTIONAL
Rflt out flt 10k''')
 check('reverse current blocked (functional model)',s.value('i(Vin)'),-1e-8,1e-8)
result=dict(part=a.part,scope='limited datasheet-envelope qualification, not complete vendor model validation',checks=checks,passed=all(x['passed'] for x in checks))
(HERE/'qualification'/f'{a.part}-envelope.json').write_text(json.dumps(result,indent=2))
(HERE/'qualification'/f'{a.part}-envelope-decks.txt').write_text('\n\n'.join(decks))
(HERE/'qualification'/f'{a.part}-envelope.log').write_text('\n'.join(s.lines))
print(json.dumps(result,indent=2));sys.exit(0 if result['passed'] else 1)
