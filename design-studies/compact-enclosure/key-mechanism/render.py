#!/usr/bin/env python3
"""Draw actual exported STL triangles and an actual-mesh key cross-section."""
import json
import struct
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE=Path(__file__).resolve().parent
im=Image.new('RGB',(1800,1400),'#f2f5f7');draw=ImageDraw.Draw(im)
def text(x,y,s,size=23,color='#253d4b'):
    draw.text((x,y),s,font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',size),fill=color)
def triangles(name):
    data=(HERE/'stl'/f'{name}-assembly.stl').read_bytes()
    n=struct.unpack_from('<I',data,80)[0]
    return np.array([struct.unpack_from('<12f',data,84+50*i)[3:] for i in range(n)]).reshape(-1,3,3)
text(35,25,'COMPACT PAGER / CAPTURED SPRING-RETURN KEY CANDIDATE',31)
text(35,72,'Actual STL geometry. Nominal fit passes; tolerance, force, printing and life are not qualified.',23)
colors={'front':(109,151,180),'rear':(138,165,132),'key1':(140,92,169),'carrier1':(218,143,64),'spring1-envelope':(76,152,153)}
u=np.array([.88,-.47,0.]);u/=np.linalg.norm(u)
v=np.array([.31,.57,-.76]);v-=u*np.dot(u,v);v/=np.linalg.norm(v);depth=np.cross(u,v)
pixels=np.array(im);zbuffer=np.full((1400,1800),-np.inf)
for name,offset in [('front',35),('rear',925)]:
    tri=triangles(name)
    if name=='rear':tri=tri*np.array([1,-1,-1])
    p=np.stack([tri@u,tri@v],axis=2);lo=p.reshape(-1,2).min(0);hi=p.reshape(-1,2).max(0)
    scale=min(820/(hi[0]-lo[0]),420/(hi[1]-lo[1]));p=(p-lo)*scale+[offset,165];zz=tri@depth
    for i in range(len(tri)):
        a,b,c=p[i];den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-9:continue
        x0,y0=np.maximum(np.floor(p[i].min(0)).astype(int),[0,0]);x1,y1=np.minimum(np.ceil(p[i].max(0)).astype(int)+1,[1800,1400])
        yy,xx=np.mgrid[y0:y1,x0:x1];xx=xx+.5;yy=yy+.5
        w0=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den
        w1=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den;w2=1-w0-w1
        z=w0*zz[i,0]+w1*zz[i,1]+w2*zz[i,2]
        mask=(w0>=-1e-8)&(w1>=-1e-8)&(w2>=-1e-8)&(z>zbuffer[y0:y1,x0:x1])
        normal=np.cross(tri[i,1]-tri[i,0],tri[i,2]-tri[i,0]);n=np.linalg.norm(normal)
        shade=.55+.45*abs(normal[2]/n) if n else .7
        pixels[y0:y1,x0:x1][mask]=[int(q*shade) for q in colors[name]];zbuffer[y0:y1,x0:x1][mask]=z[mask]
im=Image.fromarray(pixels);draw=ImageDraw.Draw(im)
text(35,120,'Front shell: guide-carrier registration rails',26)
text(925,120,'Rear shell: four ledges receive stop loads',26)
text(35,630,'Key 1 section through X = 14 mm',27)
text(35,669,'Front surface at top; PCB below. One removable carrier and spring per key.',21)
# Intersect triangles directly with X=14. No schematic shapes substituted for
# the exported shell/carrier/cap; spring is deliberately only an envelope.
ox,oy,scale=70,730,43
def screen(y,z):return (ox+(y-45)*scale,oy+z*scale)
for name in ['rear','front','carrier1','spring1-envelope','key1']:
    for tri in triangles(name):
        hit=[]
        for a,b in zip(tri,np.roll(tri,-1,axis=0)):
            if abs(b[0]-a[0])<1e-10:continue
            t=(14-a[0])/(b[0]-a[0])
            if -1e-8<=t<=1+1e-8:hit.append(a+t*(b-a))
        if len(hit)>=2:
            a,b=hit[:2]
            if min(a[1],b[1])<45 or max(a[1],b[1])>56.01 or max(a[2],b[2])>12:continue
            draw.line([screen(a[1],a[2]),screen(b[1],b[2])],fill=colors[name],width=3)
draw.line([screen(46,11.45),screen(54,11.45)],fill='#3b7352',width=7)
# The switch datum and travel are annotated, not shown as a fabricated CAD body.
draw.line([screen(49.5,9.95),screen(51.9,9.95)],fill='#555f68',width=5)
text(660,750,'Purple: recessed key, 1 mm nominal stroke',23)
text(660,798,'Orange: removable guide and 3 mm stop plate',23)
text(660,846,'Teal: spring-space envelope (not a printed part)',23)
text(660,894,'Green: rear ledge; press load goes into the shell',23)
text(660,942,'Spring candidate: 0.15 N rest / 0.40 N at stop',23)
text(660,990,'Nominal switch closes at 0.95 mm key travel',23)
text(660,1050,'CALIBRATION REQUIRED',25,'#a75b25')
text(660,1097,'9 / 32 tolerance corners fail closure with one fixed tip.',22,'#8e4926')
text(660,1140,'Conservative alignment screen: 0.645 mm vs 0.3 mm limit.',22,'#8e4926')
text(660,1183,'Safe overtravel and printed guide friction remain unproven.',22,'#8e4926')
text(35,1310,'Separate prototype STLs preserve the saved Bambu plate and both uploaded PCB quotations.',23)
text(35,1350,'No print, spring purchase, force test or switch-life claim. Dimensions in millimetres.',22)
im.save(HERE/'key-mechanism-preview.png')
print(HERE/'key-mechanism-preview.png')
