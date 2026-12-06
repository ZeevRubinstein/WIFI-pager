#!/usr/bin/env python3
"""Plan a USB-first top-layer pair corridor; native checks remain mandatory.

KiCad fractured fill rings contain zero-width seams. make_valid reconstructs
area polygons and discards only zero-area lines before testing ground coverage.
"""
import json,math,heapq,time
from pathlib import Path
import numpy as np
from shapely.geometry import Polygon,LineString,Point
from shapely.ops import unary_union
from shapely import contains_xy,make_valid
ROOT=Path(__file__).resolve().parents[2]
p=ROOT/'rev-f/electronics/routing-work/usb';g=json.loads((p/'input.json').read_text())
def pol(v):
 def pieces(g):
  if g.geom_type=='Polygon':return [g]
  return [p for c in getattr(g,'geoms',[]) for p in pieces(c)]
 return unary_union([p for x in v for p in pieces(make_valid(Polygon(x['shell'],x['holes'])))])
def shape(o):
 if 'polys'in o:return pol(o['polys'])
 if 'center'in o:return Point(o['center']).buffer(o['radius']+.001,quad_segs=32)
 return LineString([o['start'],o['end']]).buffer(o['width']/2+.001,quad_segs=16)
half=.414
obs=[shape(o).buffer(o['clearance']+half+.005,quad_segs=8) for o in g['obstacles'] if o['layer']==0 and not o['net'].startswith('USB_D')]
for z in g['keepouts']:
 if 0 in z['layers']:obs.append(pol(z['polys']).buffer(half+.005))
allowed=pol(g['outline']).buffer(-.3-half-.005).intersection(pol(g['ground_reference']).buffer(-half-.02)).difference(unary_union(obs))
step=.1;xs=np.arange(0,90+step/2,step);ys=np.arange(.05,54,step);xx,yy=np.meshgrid(xs,ys);free=contains_xy(allowed,xx,yy)
start=(485,411);goal=(260,121);print('endpoints',xs[start[0]],ys[start[1]],free[start[1],start[0]],xs[goal[0]],ys[goal[1]],free[goal[1],goal[0]],flush=True)
# Save legal corridor geometry for diagnostics and independently inspectable planning.
(p/'corridor.wkt').write_text(allowed.wkt)
dirs=[(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]
def heuristic(x,y):
 dx=abs(x-goal[0]);dy=abs(y-goal[1]);return (max(dx,dy)+(math.sqrt(2)-1)*min(dx,dy))*step
q=[(heuristic(*start),0,start[0],start[1],4)];costs={(start[0],start[1],4):0};prev={};closed=set();found=None;begin=time.monotonic()
while q:
 _,cost,x,y,d=heapq.heappop(q);key=(x,y,d)
 if key in closed:continue
 closed.add(key)
 if (x,y)==goal and d==4:found=key;break
 if time.monotonic()-begin>50:print('TIME_LIMIT',len(closed),flush=True);break
 for nd in [(d-1)%8,d,(d+1)%8]:
  dx,dy=dirs[nd];nx,ny=x+dx,y+dy
  if not(0<=nx<len(xs) and 0<=ny<len(ys)) or not free[ny,nx]:continue
  if dx and dy and not(free[y,nx] and free[ny,x]):continue
  nc=cost+step*math.hypot(dx,dy)+(.04 if nd!=d else 0);nk=(nx,ny,nd)
  if nc<costs.get(nk,float('inf')):
   costs[nk]=nc;prev[nk]=key;heapq.heappush(q,(nc+heuristic(nx,ny),nc,nx,ny,nd))
print('search',len(closed),'seconds',time.monotonic()-begin,'found',bool(found),flush=True)
if found:
 keys=[found]
 while keys[-1] in prev:keys.append(prev[keys[-1]])
 keys=keys[::-1];pts=[[float(xs[x]),float(ys[y])] for x,y,d in keys];reduced=[pts[0]]
 for i in range(1,len(keys)-1):
  if keys[i][2]!=keys[i+1][2]:reduced.append(pts[i])
 reduced.append(pts[-1]);reduced[-1][0]-=.2;print(reduced,flush=True)
 line=LineString(reduced);assert allowed.covers(line),'Continuous corridor invalid'
 (p/'centerline.json').write_text(json.dumps({'points':reduced,'length_mm':line.length,'corridor_half_width_mm':half,'direction_change_cost':.04,'source_sha256':g['source_sha256'],'ground_geometry_method':'make_valid area polygons; zero-area fracture seams discarded'},indent=2)+'\n')

if not found:raise SystemExit('No USB corridor found; no board was changed')
