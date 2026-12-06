#!/usr/bin/env python3
"""Render exported STL triangles and sections of the generated solids."""
import json,struct
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent
BG='#f2f5f7'
im=Image.new('RGB',(1900,1550),BG);draw=ImageDraw.Draw(im)
def text(x,y,s,n=24,fill='#263e50'):
    draw.text((x,y),s,font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n),fill=fill)
text(40,25,'COMPACT PAGER / ACTUAL MESHES AND ASSEMBLY SECTIONS',32)
text(40,76,'70.5 x 56 x 22 mm. Geometry prototypes; wiring, key mechanics, printing and hardware tests remain open.',23)
u=np.array([.9,-.43,0]);u/=np.linalg.norm(u)
v=np.array([.26,.55,-.795]);v-=u*np.dot(u,v);v/=np.linalg.norm(v);depth=np.cross(u,v)
pixels=np.array(im);zbuffer=np.full((im.height,im.width),-np.inf)
for name,offset,color in [('front',30,(111,151,178)),('rear',955,(146,169,135))]:
    data=(HERE/'prototype-stl'/(name+'-print.stl')).read_bytes();n=struct.unpack_from('<I',data,80)[0]
    assert len(data)==84+50*n
    tri=np.array([struct.unpack_from('<12f',data,84+i*50)[3:] for i in range(n)]).reshape(-1,3,3)
    p=np.stack([tri@u,tri@v],axis=2);lo=p.reshape(-1,2).min(axis=0);hi=p.reshape(-1,2).max(axis=0)
    scale=min(850/(hi[0]-lo[0]),440/(hi[1]-lo[1]));p=(p-lo)*scale+[offset,178];zz=tri@depth
    light=np.array([-.3,-.4,1]);light/=np.linalg.norm(light)
    for i in range(len(tri)):
        normal=np.cross(tri[i,1]-tri[i,0],tri[i,2]-tri[i,0]);length=np.linalg.norm(normal)
        shade=.58+.42*max(0,np.dot(normal/length,light)) if length>0 else .7
        fill=tuple(int(x*shade) for x in color);a,b,c=p[i]
        den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-9:continue
        x0,y0=np.maximum(np.floor(p[i].min(axis=0)).astype(int),[0,0]);x1,y1=np.minimum(np.ceil(p[i].max(axis=0)).astype(int)+1,[im.width,im.height])
        yy,xx=np.mgrid[y0:y1,x0:x1];xx=xx+.5;yy=yy+.5
        w0=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den
        w1=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den;w2=1-w0-w1
        z=w0*zz[i,0]+w1*zz[i,1]+w2*zz[i,2]
        mask=(w0>=-1e-8)&(w1>=-1e-8)&(w2>=-1e-8)&(z>zbuffer[y0:y1,x0:x1])
        zbuffer[y0:y1,x0:x1][mask]=z[mask];pixels[y0:y1,x0:x1][mask]=fill
im=Image.fromarray(pixels);draw=ImageDraw.Draw(im)
text(40,131,'Front: display stops, guides, motor cradle',27)
text(960,131,'Rear: battery rails, screw posts, USB opening',27)
colors={'front':'#6f97b2','rear':'#92a987','panel-envelope':'#315367','pcb-envelope':'#3c7850',
 'battery-envelope':'#e7b859','component-envelopes':'#646b76','flex-envelope':'#df7b3c','motor-pad-envelope':'#b393b9'}
names=['LCD, fold and battery','Motor cradle and display edge','Keys and mounting posts']
for i,sec in enumerate(json.loads((HERE/'sections.json').read_text())):
    y0=740+i*250;x0=55;scale=8.5
    text(x0,y0-45,names[i]+f" — Y={sec['y_mm']:g} mm",24)
    for layer in sec['layers']:
        polys=[]
        for poly in layer['polygons_x_minus_z']:
            a=np.array(poly);area=np.sum(a[:,0]*np.roll(a[:,1],-1)-a[:,1]*np.roll(a[:,0],-1))/2
            polys.append((area,poly))
        # Positive oriented loops are material, negative loops are holes.
        for area,poly in sorted(polys,key=lambda x:-x[0]):
            fill=colors.get(layer['part'],'#8b649c') if area>0 else BG
            draw.polygon([(x0+x*scale,y0-z*scale) for x,z in poly],fill=fill)
    text(690,y0+25,'Front surface: Z = 0 mm',20)
    text(690,y0+65,'PCB front: Z = 11.45 mm',20)
    if i==0:
        text(1040,y0+10,'Orange: folded LCD flex',22)
        text(1040,y0+50,'Yellow: maximum battery body',22)
        text(1040,y0+90,'Grey: component clearance proxies',22)
    elif i==1:
        text(1040,y0+10,'Motor working envelope: 6.0 mm',22)
        text(1040,y0+50,'Foam and spring force need a real sample.',22)
    else:
        text(1040,y0+10,'Purple: loose plunger fit samples',22)
        text(1040,y0+50,'No qualified return / overload stop yet.',22)
text(40,1500,'Prototype geometry only. Supports, material shrinkage, full tolerances, cables and assembly forces are not validated.',22,'#8a4f19')
im.save(HERE/'compact-enclosure-preview.png')
print(HERE/'compact-enclosure-preview.png')
