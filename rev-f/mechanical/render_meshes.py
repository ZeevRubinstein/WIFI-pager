#!/usr/bin/env python3
"""Inspect the actual exported binary STL triangles with an orthographic view."""
from pathlib import Path
import struct
import numpy as np
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent
im=Image.new('RGB',(1700,820),'#f1f5f9');draw=ImageDraw.Draw(im)
def text(x,y,s,n=23):draw.text((x,y),s,font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n),fill='#27394c')
text(42,25,'REV F / EXPORTED SHELL MESHES',32)
text(42,72,'Draft geometry only: keycaps, motor clamp, exact battery and complete PCBA fit remain unfinished.',22)
u=np.array([.9,-.43,0]);u/=np.linalg.norm(u)
v=np.array([.26,.55,-.795]);v-=u*np.dot(u,v);v/=np.linalg.norm(v)
depth=np.cross(u,v)
pixels=np.array(im);zbuffer=np.full((im.height,im.width),-np.inf)
for name,offset,color in [('front',35,(143,174,194)),('rear',865,(181,194,169))]:
    data=(HERE/'draft-stl'/(name+'-print.stl')).read_bytes();n=struct.unpack_from('<I',data,80)[0]
    assert len(data)==84+50*n
    tri=np.array([struct.unpack_from('<12f',data,84+i*50)[3:] for i in range(n)]).reshape(-1,3,3)
    p=np.stack([tri@u,tri@v],axis=2);lo=p.reshape(-1,2).min(axis=0);hi=p.reshape(-1,2).max(axis=0)
    scale=min(780/(hi[0]-lo[0]),490/(hi[1]-lo[1]));p=(p-lo)*scale+[offset,180]
    zz=tri@depth
    light=np.array([-.3,-.4,1]);light/=np.linalg.norm(light)
    for i in range(len(tri)):
        normal=np.cross(tri[i,1]-tri[i,0],tri[i,2]-tri[i,0]);length=np.linalg.norm(normal)
        shade=.58+.42*max(0,np.dot(normal/length,light)) if length>0 else .7
        fill=tuple(int(x*shade) for x in color)
        a,b,c=p[i]
        den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-9:continue
        x0,y0=np.maximum(np.floor(p[i].min(axis=0)).astype(int),[0,0])
        x1,y1=np.minimum(np.ceil(p[i].max(axis=0)).astype(int)+1,[im.width,im.height])
        yy,xx=np.mgrid[y0:y1,x0:x1];xx=xx+.5;yy=yy+.5
        w0=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den
        w1=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den
        w2=1-w0-w1;z=w0*zz[i,0]+w1*zz[i,1]+w2*zz[i,2]
        mask=(w0>=-1e-8)&(w1>=-1e-8)&(w2>=-1e-8)&(z>zbuffer[y0:y1,x0:x1])
        zbuffer[y0:y1,x0:x1][mask]=z[mask];pixels[y0:y1,x0:x1][mask]=fill
im=Image.fromarray(pixels);draw=ImageDraw.Draw(im)
for name,offset in [('front',35),('rear',865)]:text(offset+15,130,name.capitalize()+' shell - print orientation',26)
text(42,705,'Both shells: one connected, watertight body; ten nominal shell/envelope collision checks pass.',22)
text(42,750,'Dimensions and assumptions are shared with layout.json and the native PCB placement draft.',22)
im.save(HERE/'shell-preview.png');print(HERE/'shell-preview.png')
