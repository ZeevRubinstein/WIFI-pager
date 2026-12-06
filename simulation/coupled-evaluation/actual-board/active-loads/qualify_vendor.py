"""Execute original manufacturer macromodels; report failure without substitution."""
import pathlib,sys,json,argparse,hashlib,threading,os
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
ap=argparse.ArgumentParser();ap.add_argument('part',choices=['U3','U7','U8','U10']);ap.add_argument('--port',action='store_true');ap.add_argument('--op',action='store_true');ap.add_argument('--method',choices=['gear','trap'],default='gear');ap.add_argument('--fet-cap-pf',type=float,default=0);a=ap.parse_args()
files={'U3':HERE/'models/TPS63000_TRANS.lib','U7':HERE/'models/TLV75728P_TRANS.lib','U8':HERE/'models/SN74LVC244A.cir','U10':HERE.parent/'models/TPS22950.lib'}
model=files[a.part];original=model.read_bytes()
if a.port:
 import difflib
 text=original.decode('latin-1').replace('\r\n','\n');ported=text.replace('PARAMS: PARAMS:','PARAMS:')
 if a.part=='U7':
  from model_ports import port_u7
  ported=port_u7(original)
 if a.fet_cap_pf:
  assert a.part=='U3' and ported.count('Cjo=00p')==1
  ported=ported.replace('Cjo=00p',f'Cjo={a.fet_cap_pf}p')
 model=HERE/'models'/(model.stem+'-port'+(f'-{a.fet_cap_pf:g}p' if a.fet_cap_pf else '')+'.lib');model.write_text(ported)
 (model.with_suffix('.patch')).write_text(''.join(difflib.unified_diff(text.splitlines(True),ported.splitlines(True))))
benches={
'U3':'''Vinput vin 0 PWL(0 0 10u 3.4 1m 3.4 1.01m 4.4)
Rana vin vana 100
Cana vana 0 100n
Cinput vin 0 22u
L1 sw1 sw2 2.2u
Cout out 0 22u
Cout2 out 0 22u
Rtop out fb 56k
Rbot fb 0 10k
Cff out fb 39p
Iload out 0 PWL(0 .08 1.5m .08 1.51m .45 2.5m .45 2.51m .08)
XU3 out sw2 0 sw1 vin vin 0 vana 0 fb TPS63000_TRANS
''',
'U7':'''Vinput vin 0 PWL(0 0 10u 3.3)
Cinput vin 0 1u
Cout out 0 1u
Iload out 0 PWL(0 0 2m 0 2.01m .02 4m .02 4.01m .1)
XU7 vin 0 vin out nc TLV75728P_TRANS
''',
'U8':'''Vinput vin 0 2.8
Vsig sig 0 PULSE(0 3.3 100n 1n 1n 50n 100n)
Voe oe 0 PWL(0 0 700n 0 701n 2.8)
Cout out 0 15p
Rload out 0 10k
XU8 out sig oe vin 0 SN74LVC244A
''',
'U10':'''Vinput vin 0 PWL(0 0 10u 5)
Von en 0 PWL(0 0 100u 0 101u 3.3 7m 3.3 7.001m 0)
Rlim ilim 0 19.1k
Cout out 0 2.2u
Rload out 0 250
Isurge out 0 PWL(0 0 4m 0 4.01m .08 6m .08 6.01m 0)
Rpull vin flt 10k
XU10 flt 0 ilim en vin out TPS22950_TRANS PARAMS: RLIM=19.1k
'''}
end={'U3':.003,'U7':.006,'U8':1e-6,'U10':.01}[a.part]
step={'U3':20e-9,'U7':1e-6,'U8':.5e-9,'U10':1e-6}[a.part]
d=f'Original TI {a.part} qualification\n.include "{model}"\n'+benches[a.part]+f'.options method={a.method} reltol=.0005\n.save v(vin) v(out) i(Vinput)\n.end\n'
out=HERE/'qualification';out.mkdir(exist_ok=True);tag=a.part+('-syntax-port' if a.port else '-original')+('-op' if a.op else '')+('-trap' if a.method=='trap' else '')+(f'-{a.fet_cap_pf:g}p' if a.fet_cap_pf else '');(out/(tag+'.cir')).write_text(d)
s=Spice();r={'part':a.part,'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'syntax_port':a.port,'completed':False}
def timeout():
 r['error']='60 second local wall-time limit; no completed result'
 (out/(tag+'.log')).write_text('\n'.join(s.lines));(out/(tag+'.json')).write_text(json.dumps(r,indent=2));os._exit(124)
timer=threading.Timer(60,timeout);timer.daemon=True;timer.start()
try:
 s.load(d);s.cmd(f'tran {step} {end} 0 {step}'+('' if a.op else ' uic'));r['end_s']=s.value('time');r['completed']=abs(r['end_s']-end)<step
 def vec(n):
  v=s.lib.ngGet_Vec_Info(n.encode()).contents
  return [v.real[i] for i in range(v.length)]
 t=vec('time');v=vec('v(out)');iv=vec('i(Vinput)');vin=vec('v(vin)')
 r.update(last_v=v[-1],min_v=min(v),max_v=max(v),last_input_a=-iv[-1],points=len(t))
 stride=max(1,len(t)//5000)
 (out/(tag+'-trace.json')).write_text(json.dumps([{'t':t[i],'out':v[i],'vin':vin[i],'input_a':-iv[i]} for i in range(0,len(t),stride)]))
 if a.part=='U3':
  w=[i for i in range(len(t)) if .0008<t[i]<.00149 or .002<t[i]<.00249];r['regulated_after_startup']=r['completed'] and len(w)>100 and all(3.135<v[i]<3.465 for i in w)
 if a.part=='U7':
  w=[i for i in range(len(t)) if .003<t[i]<.0039 or .005<t[i]];r['regulated_after_startup']=r['completed'] and len(w)>100 and all(2.744<v[i]<2.856 for i in w)
except Exception as e:r['error']=str(e)
finally:
 timer.cancel()
 (out/(tag+'.log')).write_text('\n'.join(s.lines));(out/(tag+'.json')).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
