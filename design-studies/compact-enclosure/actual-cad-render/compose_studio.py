"""Typeset the native CAD ray-trace without altering its geometry or placement."""
from pathlib import Path
import json,sys
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent
mode=sys.argv[1] if len(sys.argv)>1 else 'final'
raw=Image.open(HERE/f'studio-{mode}.png').convert('RGBA')
scale=raw.width/2100
header=round(190*scale);footer=round(230*scale)
im=Image.new('RGB',(raw.width,raw.height+header+footer),'white')
im.paste(raw,(0,header),raw)
d=ImageDraw.Draw(im)
regular='/System/Library/Fonts/Supplemental/Arial.ttf'
bold='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
def text(x,y,s,size=28,color='#354b59',heavy=False):
 d.multiline_text((round(x*scale),round(y*scale)),s,font=ImageFont.truetype(bold if heavy else regular,round(size*scale)),fill=color,spacing=round(8*scale))
text(70,38,'WI-FI PAGER',62,heavy=True)
text(72,116,'JLCPCB version  /  actual CAD exploded view',30)
text(1560,62,'70.5 × 56 × 22 mm',29)
text(1560,106,'SOURCE GEOMETRY',22,color='#6d8290')
audit=json.loads((HERE/'studio-scene-audit.json').read_text())
labels=audit['projected_labels']
secondary={'front':'Keys and guides fitted in place','lcd':'Actual backend sample on screen',
 'board':'99 component body models','battery':'Protected 3.7 V / 1200 mAh candidate','rear':'Printed STL'}
for name in ['front','lcd','board','battery','rear']:
 r=labels[name];u,v=r['uv'];x=u*raw.width;y=(1-v)*raw.height+header
 left=72*scale;end=385*scale
 yy=y
 # Leader lines and labels use camera-projected native mesh anchors.
 d.line([(end,yy),(x-22*scale,yy),(x,y)],fill='#8c9da7',width=max(1,round(2*scale)))
 d.ellipse((x-4*scale,y-4*scale,x+4*scale,y+4*scale),fill='#536b7b')
 text(72,yy/scale-40,r['label'],30,heavy=True)
 text(72,yy/scale+5,secondary[name],22,color='#6d8290')
for name,label,dy in [('U1','ESP32-S3\nWROOM-1U',-55),('U4','U4 · TLV7042',75)]:
 u,v=labels[name]['uv'];x=u*raw.width;y=(1-v)*raw.height+header
 tx=1700*scale;ty=y+dy*scale
 d.line([(x,y),(tx-25*scale,ty+16*scale),(tx-8*scale,ty+16*scale)],fill='#8c9da7',width=max(1,round(2*scale)))
 d.ellipse((x-4*scale,y-4*scale,x+4*scale,y+4*scale),fill='#536b7b')
 text(1700,ty/scale,label,26,heavy=True)
y=(header+raw.height)/scale+25
d.line((70*scale,(y-15)*scale,2030*scale,(y-15)*scale),fill='#dbe2e6',width=max(1,round(scale)))
text(72,y,'JLCPCB and plastics: source CAD. LCD and battery: detailed models reconstructed from manufacturer drawings.',23)
text(72,y+42,'Battery remains a candidate. Spring/antenna spaces remain envelopes. Free cable pose is for presentation.',23,color='#6d8290')
text(72,y+84,'Missing body CAD: J1, L1, U2, U3, U6, U10 and case-installed M1. Their footprints remain in the board.',23,color='#6d8290')
out=HERE/('jlc-pager-cad-studio.png' if mode=='final' else 'jlc-pager-cad-studio-preview.png')
im.save(out)
print(out)
