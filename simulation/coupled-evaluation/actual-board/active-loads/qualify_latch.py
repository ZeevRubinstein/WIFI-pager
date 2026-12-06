"""Compare original TI SR latch truth and delay to its numerical port."""
import pathlib,sys,json,argparse
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
ap=argparse.ArgumentParser();ap.add_argument('--model',choices=['original','port'],required=True);a=ap.parse_args()
model=HERE/'models'/('TLV75728P-dropout-only.lib' if a.model=='original' else 'TLV75728P_TRANS-port.lib')
d=f'''U7 internal reset-priority fault latch qualification
.include "{model}"
Vs s 0 PWL(0 0 100n 0 101n 1 200n 1 201n 0 400n 0 401n 1 600n 1 601n 0 800n 0 801n 1 900n 1 901n 0)
Vr r 0 PWL(0 1 50n 1 51n 0 300n 0 301n 1 500n 1 501n 0 700n 0 701n 1 750n 1 751n 0)
XU s r q qb SRLATCHRHP_BASIC_GEN
.save v(s) v(r) v(q) v(qb)
.end
'''
s=Spice();s.load(d);s.cmd('tran .1n 1u 0 .1n uic')
def vec(n):
 v=s.lib.ngGet_Vec_Info(n.encode()).contents;return [v.real[i] for i in range(v.length)]
t=vec('time');q=vec('v(q)');qb=vec('v(qb)');checks=[]
for ns,want in [(80,0),(150,1),(250,1),(350,0),(450,0),(550,1),(650,1),(730,0),(780,0),(850,1),(950,1)]:
 j=min(range(len(t)),key=lambda j:abs(t[j]-ns*1e-9));checks.append(dict(ns=ns,want=want,q=q[j],qb=qb[j],passed=abs(q[j]-want)<.01 and abs(qb[j]-(1-want))<.01))
edges=[t[j] for j in range(1,len(t)) if (q[j]>.5)!=(q[j-1]>.5)]
res=dict(model=a.model,completed=abs(t[-1]-1e-6)<1e-12,checks=checks,edges_s=edges,passed=all(c['passed'] for c in checks))
(HERE/'qualification'/('U7-latch-'+a.model+'.json')).write_text(json.dumps(res,indent=2));(HERE/'qualification'/('U7-latch-'+a.model+'.log')).write_text('\n'.join(s.lines));print(json.dumps(res,indent=2))
