#!/usr/bin/env python3
"""Find a top-layer USB pair corridor from exported native geometry."""
import hashlib,heapq,json,math,time
from pathlib import Path
import numpy as np
from shapely import contains_xy,make_valid
from shapely.geometry import Polygon,LineString,Point
from shapely.ops import unary_union
HERE=Path(__file__).resolve().parent;WORK=HERE/'routing';ROOT=HERE.parents[1]
def polygons(rows):
    def pieces(g):
        if g.geom_type=='Polygon':return [g]
        return [p for c in getattr(g,'geoms',[]) for p in pieces(c)]
    return unary_union([p for r in rows for p in pieces(make_valid(Polygon(r['shell'],r['holes'])))])
def shape(o):
    if 'polys' in o:return polygons(o['polys'])
    if 'center' in o:return Point(o['center']).buffer(o['radius']+.001,quad_segs=32)
    return LineString([o['start'],o['end']]).buffer(o['width']/2+.001,quad_segs=16)
def main():
    p=WORK/'Pager-Compact-usb-seed-jlc-geometry.json';g=json.loads(p.read_text());half=.414
    obs=[shape(o).buffer(o['clearance']+half+.005,quad_segs=8) for o in g['obstacles'] if o['layer']==0 and not o['net'].startswith('USB_D')]
    allowed=polygons(g['outline']).buffer(-.3-half-.005).intersection(polygons(g['ground_reference']).buffer(-half-.02)).difference(unary_union(obs))
    step=.05;xs=np.arange(0,22+step/2,step);ys=np.arange(20,40+step/2,step);xx,yy=np.meshgrid(xs,ys);free=contains_xy(allowed,xx,yy)
    start=(257,290);goal=(58,106);dirs=[(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]
    assert free[start[1],start[0]] and free[goal[1],goal[0]]
    def heuristic(x,y):
        dx=abs(x-goal[0]);dy=abs(y-goal[1]);return (max(dx,dy)+(math.sqrt(2)-1)*min(dx,dy))*step
    q=[(heuristic(*start),0,*start,6)];costs={(*start,6):0};prev={};closed=set();found=None;begin=time.monotonic()
    while q:
        _,cost,x,y,d=heapq.heappop(q);key=(x,y,d)
        if key in closed:continue
        closed.add(key)
        if (x,y)==goal and d==6:found=key;break
        assert time.monotonic()-begin<55,'USB corridor search limit; no board changed'
        for nd in [(d-1)%8,d,(d+1)%8]:
            dx,dy=dirs[nd];nx,ny=x+dx,y+dy
            if not(0<=nx<len(xs) and 0<=ny<len(ys)) or not free[ny,nx]:continue
            if dx and dy and not(free[y,nx] and free[ny,x]):continue
            nc=cost+step*math.hypot(dx,dy)+(.12 if nd!=d else 0);nk=(nx,ny,nd)
            if nc<costs.get(nk,float('inf')):costs[nk]=nc;prev[nk]=key;heapq.heappush(q,(nc+heuristic(nx,ny),nc,nx,ny,nd))
    assert found,'No corridor'
    keys=[found]
    while keys[-1] in prev:keys.append(prev[keys[-1]])
    keys.reverse();pts=[[float(xs[x]),float(ys[y])] for x,y,d in keys];reduced=[pts[0]]
    for i in range(1,len(keys)-1):
        if keys[i][2]!=keys[i+1][2]:reduced.append(pts[i])
    reduced.append(pts[-1]);assert allowed.covers(LineString(reduced))
    reduced += [[2.9,24.45],[3.6,23.75],[4,23.75]]
    line=LineString(reduced)
    for vendor,width in [('jlc',.2906),('pcbway',.254)]:
        traces=[];ends={}
        for net,sign in [('USB_DP',1),('USB_DM',-1)]:
            pair=line.offset_curve(sign*(width+.2)/2,join_style=2)
            points=[list(p) for p in pair.coords]
            assert math.dist(points[0],[12.85+sign*(width+.2)/2,34.5])<1e-6
            traces.append({'net':net,'points':points,'width_mm':width,'purpose':'coupled trunk'});ends[net]=points[-1]
        # The tails fit between the oppositely oriented resistor input pads.
        for net,y in [('USB_DM',22.825),('USB_DP',24.675)]:
            traces.append({'net':net,'points':[ends[net],[4,y]],'width_mm':width,'purpose':'resistor input tail'})
        # Balance the two reversible-connector paths around their midpoint.
        # This adds 5.325947 mm to the original D- escape, independently
        # checked against native centerline paths for both plug orientations.
        original_dm=.35+math.sqrt(2)*.655+1.245
        turn_y=(math.sqrt(2)*(.4+.35)+20.775+.6+21.48+.9-original_dm-5.325947)/2
        traces += [
            {'net':'USB_DM_MCU','points':[[4,21.175],[4.4,20.775],[4.4,turn_y],[5,turn_y],[5,21.48],[5.35,21.83],[6.25,21.83]],'width_mm':.2,'purpose':'MCU D- length-balanced escape'},
            {'net':'USB_DP_MCU','points':[[4,26.325],[4.4,26.325],[5,25.725],[5,23.5],[5.4,23.1],[6.25,23.1]],'width_mm':.2,'purpose':'MCU D+ escape'}]
        oldplan=ROOT/'rev-f/electronics/routing-work/usb'/(vendor+'-plan.json')
        purposes={'ESD D+ escape','ESD D- escape','reversed connector D-','connector D-','connector D+ join','connector D+ to ESD'}
        seed=[[[54-y,x-14] for x,y in r['points']] for r in json.loads(oldplan.read_text())['traces'] if r['purpose'] in purposes]
        # Reserve reference copper below the escapes too, not just the trunk.
        # Via copper edge is kept >=0.32 mm beyond trace copper, exceeding
        # the ground plane's 0.30 mm antipad clearance by a small margin.
        reservation=unary_union([LineString(r['points']).buffer(r['width_mm']/2+.32,join_style=2) for r in traces]+
                                [LineString(points).buffer(width/2+.32,join_style=2) for points in seed])
        regions=[reservation] if reservation.geom_type=='Polygon' else list(reservation.geoms)
        result={'status':'paired_trace_plan_native_verification_required','release_ready':False,'vendor':vendor,'width_mm':width,'edge_gap_mm':.2,
                'centerline':reduced,'traces':traces,'new_USB_vias':0,
                'via_keepout_outlines':[list(map(list,r.exterior.coords))[:-1] for r in regions],
                'input_hashes':{str(z.relative_to(ROOT)):hashlib.sha256(z.read_bytes()).hexdigest() for z in [p,Path(__file__),oldplan,ROOT/'rev-f/electronics/stackup-evidence.json']}}
        (WORK/(vendor+'-usb-plan.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'centerline':reduced,'length_mm':line.length,'search_seconds':time.monotonic()-begin,'states':len(closed)},indent=2))
if __name__=='__main__':main()
