"""Measure every translated TABLE knot/interior/clamp against linear math."""
import pathlib,sys,json,re,math,argparse
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from circuit import Spice
from table_port import port_tables
ap=argparse.ArgumentParser();ap.add_argument('--smoothing',type=float,default=0);args=ap.parse_args()
def number(s):
    m=re.fullmatch(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf]?)',s.lower());assert m,s
    return float(m[1])*{'':1,'t':1e12,'g':1e9,'meg':1e6,'k':1e3,'m':1e-3,'u':1e-6,'n':1e-9,'p':1e-12,'f':1e-15}[m[2]]
tables=[];deck=['TABLE semantic equivalence qualification']
for part in ['U3','U10']:
    data=json.loads((HERE/f'reference-review/{part}-table-port.json').read_text())
    for table in data['tables']:
        i=len(tables);table={**table,'part':part,'i':i};tables.append(table)
        points=' '.join(f'({x},{y})' for x,y in table['pairs']);kind=table['name'][0]
        original=f'{kind}table out 0 TABLE {{V(control)}} ({points})\n'
        port,_=port_tables(original.encode(),args.smoothing)
        deck+=[f'.subckt original{i} control out',original,'.ends',f'.subckt port{i} control out',port,'.ends',f'Vin{i} in{i} 0 0',f'Xoriginal{i} in{i} orig{i} original{i}',f'Xport{i} in{i} port{i} port{i}',f'Ro{i} orig{i} 0 1',f'Rp{i} port{i} 0 1']
deck+=['.save all','.end'];s=Spice();s.cmd('set ngbehavior=psa');s.load('\n'.join(deck));results=[]
for table in tables:
    i=table['i'];p=[tuple(map(number,x)) for x in table['pairs']];assert all(p[j+1][0]>p[j][0] for j in range(len(p)-1))
    def exact(x):
        if x<=p[0][0]:return p[0][1]
        for (x1,y1),(x2,y2) in zip(p,p[1:]):
            if x<=x2:return y1+(x-x1)*(y2-y1)/(x2-x1)
        return p[-1][1]
    probes=[x for x,y in p]+[(a[0]+b[0])/2 for a,b in zip(p,p[1:])]+[p[0][0]-(p[1][0]-p[0][0]),p[-1][0]+p[-1][0]-p[-2][0]]
    # Controlled regularization must stay within one part per million of full
    # table scale. Exact interpolation has the tighter 1e-9 relative check.
    scale=max(abs(y) for x,y in p);tol=max(1e-13,scale*(1e-6 if args.smoothing else 1e-9))
    for x in probes:
        s.cmd(f'alter Vin{i} = {x:.15g}');s.cmd('op');sign=-1 if table['name'].startswith('G') else 1
        value=sign*s.voltage(f'port{i}');old=sign*s.voltage(f'orig{i}');expected=exact(x)
        results.append(dict(part=table['part'],name=table['name'],input=x,expected=expected,original_ngspice=old,ported=value,tolerance=tol,pass_=abs(value-expected)<=tol));s.cmd('destroy all')
out=HERE/'reference-review';stem='table-qualification'+(f'-smooth{args.smoothing:g}' if args.smoothing else '');r=dict(tables=len(tables),tests=len(results),passed=sum(x['pass_'] for x in results),failed=sum(not x['pass_'] for x in results),smoothing=args.smoothing,results=results,scope='Numerical TABLE values only, not whole-IC or physical validation')
(out/(stem+'.json')).write_text(json.dumps(r,indent=2));(out/(stem+'.cir')).write_text('\n'.join(deck));(out/(stem+'.log')).write_text('\n'.join(s.lines))
print(json.dumps({k:v for k,v in r.items() if k!='results'},indent=2))
print(json.dumps([x for x in results if x['name']=='G_U1_G8' and x['input']==0],indent=2))
assert r['failed']==0
