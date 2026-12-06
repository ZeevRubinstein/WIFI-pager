#!/usr/bin/env python3
"""Plan a 0.8 mm 3V3 shortcut across signal layers, preserving In1 ground."""
import hashlib,heapq,json,math,time
from pathlib import Path
import numpy as np
from shapely import contains_xy
from shapely.geometry import Point,LineString
from shapely.ops import unary_union
from plan_usb import shape,polygons
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'supply'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    gp=HERE/'routing/Pager-Compact-supply-jlc-geometry.json';g=json.loads(gp.read_text());assert sha(ROOT/g['source'])==g['source_sha256']
    width=.8;start=[29.5,24.45];end=[8,7.86];layers=[0,2,6];factors=[1,1,35/15.2]
    boundary=polygons(g['outline']);objects=[(o,shape(o)) for o in g['obstacles']]
    allowed=[boundary.buffer(-.3-width/2-.008).difference(unary_union([s.buffer(width/2+o['clearance']+.008,quad_segs=8) for o,s in objects if o['layer']==layer and o['net']!='+3V3'])) for layer in layers]
    blocked=[]
    for o,s in objects:
        if o['net']!='+3V3':blocked.append(s.buffer(.3+o['clearance']+.008,quad_segs=8))
        if o['clearance']==.3:blocked.append(s.buffer(.15+.3+.008,quad_segs=8))
        if 'polys' in o and o['layer']==0 and o['clearance']==.2:blocked.append(s.buffer(.31,quad_segs=8))
    blocked += [polygons(z['polys']).buffer(.31) for z in g['keepouts']]
    blocked += [LineString([t['start'],t['end']]).buffer(t['width']/2+.62,quad_segs=8) for t in g['traces'] if t['net'].startswith('USB_D')]
    via_allowed=boundary.buffer(-.61).difference(unary_union(blocked))
    step=.05;xs=np.arange(0,70.0001,step);ys=np.arange(0,56.0001,step);xx,yy=np.meshgrid(xs,ys)
    free=[contains_xy(a,xx,yy) for a in allowed];vf=contains_xy(via_allowed,xx,yy)
    s=(590,489);goal=(160,157);assert allowed[0].covers(LineString([[31,24.45],start]));assert allowed[0].covers(LineString([end,[6.25,7.86]]))
    dirs=[(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]
    def heuristic(x,y):
        dx=abs(x-goal[0]);dy=abs(y-goal[1]);return (max(dx,dy)+(math.sqrt(2)-1)*min(dx,dy))*step
    initial=[(*s,l,d) for l in range(3) for d in range(8) if free[l][s[1],s[0]] and (l==0 or vf[s[1],s[0]])]
    costs={k:0 if k[2]==0 else 4 for k in initial};q=[(cost+heuristic(*s),cost,*k) for k,cost in costs.items()];heapq.heapify(q)
    previous={};closed=set();found=None;begin=time.monotonic()
    while q:
        _,cost,x,y,layer,d=heapq.heappop(q);key=(x,y,layer,d)
        if key in closed:continue
        closed.add(key)
        if (x,y)==goal and (layer==0 or vf[y,x]):found=key;break
        assert time.monotonic()-begin<55,('Search limit; no board changed',len(closed))
        candidates=[]
        for nd in [(d-1)%8,d,(d+1)%8]:
            dx,dy=dirs[nd];nx,ny=x+dx,y+dy
            if not(0<=nx<len(xs) and 0<=ny<len(ys)) or not free[layer][ny,nx]:continue
            if dx and dy and not(free[layer][y,nx] and free[layer][ny,x]):continue
            candidates.append(((nx,ny,layer,nd),step*math.hypot(dx,dy)*factors[layer]+(.08 if nd!=d else 0)))
        if vf[y,x]:candidates += [((x,y,nl,d),4) for nl in range(3) if nl!=layer and free[nl][y,x]]
        for nk,extra in candidates:
            nc=cost+extra
            if nc<costs.get(nk,float('inf')):costs[nk]=nc;previous[nk]=key;heapq.heappush(q,(nc+heuristic(nk[0],nk[1]),nc,*nk))
    assert found,'No wide feed route'
    keys=[found]
    while keys[-1] in previous:keys.append(previous[keys[-1]])
    keys.reverse();routes=[];vias=[];current_layer=keys[0][2];points=[start]
    if current_layer!=0:vias.append(start)
    for i,k in enumerate(keys[1:],1):
        x,y,l,d=k;pt=[float(xs[x]),float(ys[y])]
        if l!=current_layer:
            if points[-1]!=pt:points.append(pt)
            routes.append({'layer':layers[current_layer],'points':points});vias.append(pt);points=[pt];current_layer=l
        elif i==len(keys)-1 or d!=keys[i+1][3] or l!=keys[i+1][2]:points.append(pt)
    points[-1]=end;routes.append({'layer':layers[current_layer],'points':points})
    if current_layer!=0:vias.append(end)
    routes=[r for r in routes if len(r['points'])>1 and LineString(r['points']).length>1e-5]
    for r in routes:assert allowed[layers.index(r['layer'])].covers(LineString(r['points'])),('Continuous clearance failed',r)
    assert all(via_allowed.covers(Point(p)) for p in vias)
    assert all(math.dist(a,b)>=.61 for i,a in enumerate(vias) for b in vias[i+1:]),'New vias too close'
    routes += [{'layer':0,'points':[[31,24.45],start]},{'layer':0,'points':[end,[6.25,7.86]]}]
    result={'status':'wide_multilayer_feed_plan_native_checks_required','release_ready':False,'net':'+3V3','width_mm':width,'routes':routes,
        'vias':vias,'via_diameter_mm':.6,'via_drill_mm':.3,'reserved_ground_layer':'In1.Cu','total_trace_length_mm':sum(LineString(r['points']).length for r in routes),
        'source_pin':'C32.1','destination_pin':'U1.2','search_seconds':time.monotonic()-begin,
        'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [gp,Path(__file__),HERE/'plan_usb.py']}}
    (WORK/'direct-plan.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
