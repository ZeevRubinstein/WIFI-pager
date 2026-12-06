#!/usr/bin/env python3
"""Render the same front/section datums used by the electrical placement draft."""
import json, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from layout import derive
HERE=Path(__file__).resolve().parent
c=json.loads((HERE/'layout.json').read_text());g=derive(c)
font_path='/System/Library/Fonts/Supplemental/Arial.ttf'
def font(n):return ImageFont.truetype(font_path,n)
im=Image.new('RGB',(1800,1300),'#f8fafc');d=ImageDraw.Draw(im)
def text(x,y,s,n=23,color='#233044'):d.text((x,y),s,font=font(n),fill=color)
text(45,22,'REV F / DISPLAY FOLD AND PCB DATUMS',32)
text(45,64,'Engineering candidate - not approved for manufacture or print fitting',23,'#a54b13')
S=13;OX=55;OY=145
def xy(x,y):return OX+x*S,OY+y*S
def rect(x,y,w,h,fill,outline='#334155',width=2):
    d.rectangle([xy(x,y),xy(x+w,y+h)],fill=fill,outline=outline,width=width)
cw,ch=c['case']['width'],c['case']['height']
d.rounded_rectangle([xy(0,0),xy(cw,ch)],radius=3*S,fill='#e2e8f0',outline='#334155',width=3)
p=c['panel'];px,py,pz=p['origin'];pw,ph,pt=p['size']
rect(px,py,pw,ph,'#b9c1cb')
ax,ay=p['active_offset'];aw,ah=p['active_size']
rect(px+ax,py+ay,aw,ah,'#132b32')
text(*xy(px+ax+1.5,py+ay+3),'Agent X requests access',26,'#edf5ea')
text(*xy(px+ax+1.5,py+ay+7),'to the data grid',26,'#edf5ea')
text(*xy(px+ax+1.5,py+ay+14),'Enable       Prevent',26,'#c4e5b3')
text(*xy(px+ax+1.5,py+ay+23),'48.96 x 36.72 mm active',20,'#97bdc4')
# Dashed underlying connector and flex projection.
jx,jy,_=g['j4_origin'];fy=jy-25.5/2
for yy in [fy,fy+25.5]:
    for xx in range(round(jx*S),round(g['outer_fold_x']*S),14):
        d.line((OX+xx,OY+yy*S,OX+min(xx+7,g['outer_fold_x']*S),OY+yy*S),fill='#deae37',width=2)
rect(jx-1.2,jy-14.05,5.6,28.1,None,'#ffd166',3)
text(*xy(jx+6,jy+14.5),'J4 below LCD',18,'#6b4c04')
for n in [1,2,25,26,49,50]:
    pair=g['pin_pairs'][n-1]
    d.ellipse((xy(jx+1.3,pair['y_mm'])[0]-2,xy(jx+1.3,pair['y_mm'])[1]-2,xy(jx+1.3,pair['y_mm'])[0]+2,xy(jx+1.3,pair['y_mm'])[1]+2),fill='#ffd166')
# Module envelope planning only; actual land audit is explicitly outstanding.
rect(1.5,4.3,5,15.4,'#e9b37e')
rect(6.5,4.3,15.5,15.4,'#c6cbd1')
text(*xy(1.8,6),'RF',20)
text(*xy(7.5,9),'ESP32',21)
text(*xy(2,23),'RF clearance',16)
text(*xy(2,25),'sample test',16)
for n in range(1,5):
    x,y=c['anchors']['K'+str(n)]['xy']
    d.rounded_rectangle([xy(x-3,y-3),xy(x+3,y+3)],radius=8,fill='#50647a',outline='#233044',width=2)
    text(*xy(x-.7,y-1.1),str(n),22,'white')
for x,y in c['pcb']['mounts']:
    a,b=xy(x,y);d.ellipse((a-14,b-14,a+14,b+14),fill='#f8fafc',outline='#334155',width=2)
text(*xy(61.5,48),'motor',20)
text(*xy(47,50),'USB-C',18)
text(1270,145,'Front layout',27)
for i,line in enumerate(['91 x 54 x 18.2 mm candidate','2.4-inch panel, provisional','Four keys at lower left','PCB and battery behind LCD','Antenna projects over cutout','Front area occupied by active','pixels: %.1f%%'%(100*aw*ah/(cw*ch))]):text(1270,195+i*33,line,20)
text(1270,465,'Contact mapping',26)
for i,line in enumerate(['Panel 1 (LEDA) -> J4 pad 50','Panel 2 (K1) -> J4 pad 49','Panel 37 (SCK) -> J4 pad 14','Panel 50 (GND) -> J4 pad 1','All 50 positions checked','Bottom-contact FH12 required']):text(1270,510+i*33,line,20)
text(55,875,'SIDE SECTION THROUGH CABLE (X / Z, enlarged)',25)
# Side section zoomed to panel tail and connector; rear is down.
SX=29;X0=47;SZ=29;ZX=50;ZY=935
def xz(x,z):return ZX+(x-X0)*SX,ZY+(z-1.0)*SZ
def box(a,b,e,f,fill,outline='#233044'):
    d.rectangle([xz(a,b),xz(e,f)],fill=fill,outline=outline,width=2)
box(47,pz,px+pw,pz+pt,'#bec6cf')
box(47,g['pcb_front_z'],89,g['pcb_front_z']+c['pcb']['thickness'],'#8eb7a5')
box(jx-1.2,g['pcb_front_z']-2,jx+4.4,g['pcb_front_z'],'#eacb86')
d.line([xz(x,z) for x,z in g['flex_centerline_xz']],fill='#c76515',width=4)
zret=g['root'][2]+2*c['flex']['fold_radius']
d.line([xz(jx,zret+.15),xz(jx+3.5,zret+.15)],fill='#d7ac13',width=6)
# Open latch reference height, above the insertion end, transparent outline.
box(jx+.6,g['pcb_front_z']-4.8,jx+1.6,g['pcb_front_z']-2,None,'#ad4370')
text(*xz(48,1.6),'LCD: 2.3 mm',18)
text(*xz(48,6),'PCB front Z=9.35',18)
text(1270,900,'27 mm cable budget',24)
for i,line in enumerate(['3.50 mm initial straight','9.42 mm semicircle, R=3','14.08 mm final straight','  includes 4.4 mm insertion','0.90 mm nominal latch gap','Conductor faces PCB (+Z)','Root height/lateral datum','and bend radius need samples']):text(1270,942+i*31,line,18)
text(55,1250,'Rear shell removed for mating; panel stays seated in shallow front frame. Side access requires a real tool trial.',21,'#8b4617')
im.save(HERE/'layout-section.png')
print(HERE/'layout-section.png')
