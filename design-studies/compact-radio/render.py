#!/usr/bin/env python3
"""Render measured front datums and native courtyard placements as a study."""
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent


def main():
    r=json.loads((HERE/'placement-export.json').read_text())
    p={e['ref']:e for e in r['entries']}
    im=Image.new('RGB',(1800,1060),'#f4f6f8');d=ImageDraw.Draw(im)
    def text(x,y,s,size=22,color='#243d50'):
        d.text((x,y),s,fill=color,font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',size))
    text(42,25,'COMPACT PAGER / POPULATED PLACEMENT STUDY',32)
    text(42,75,'70.5 x 56 mm case candidate. Same screen and text size. All 115 footprints included.',23)
    scale=10.3;y0=195;x0=42;x1=950
    def box(b,x):return tuple((x if i%2==0 else y0)+v*scale for i,v in enumerate(b))
    text(x0,138,'Front geometry',27);text(x1,138,'Native PCB placement — routing pending',27)
    d.rounded_rectangle(box([0,0,70.5,56],x0),radius=30,fill='#dbe2e8',outline='#425b70',width=3)
    d.rectangle(box([2,3,61.46,45.72],x0),fill='#9daab6')
    d.rectangle(box([4.9,6,53.86,42.72],x0),fill='#15383a')
    for i,line in enumerate(['PAGER 03','New message received','','Previous    OK    Back']):text(x0+7*scale,y0+(9+i*7)*scale,line,24,'#eef8e9')
    for n,label in enumerate(['<','>','OK','Back'],1):
        x,y,_=p['K'+str(n)]['at']
        d.rounded_rectangle(box([x-3,y-3,x+3,y+3],x0),radius=8,fill='#405a70')
        text(x0+(x-1.8)*scale,y0+(y-.9)*scale,label,17,'white')
    cfg=json.loads((HERE/'mechanical-inputs.json').read_text())
    d.polygon([(x1+x*scale,y0+y*scale) for x,y in r['outline_mm']],fill='#e1eee5',outline='#33674c',width=3)
    d.rectangle(box(cfg['flex_reserved_xy_mm'],x1),fill='#eadbba',outline='#9f804d',width=2)
    text(x1+59*scale,y0+17*scale,'FLEX',17,'#81632e')
    text(x1+59*scale,y0+20*scale,'SPACE',17,'#81632e')
    for ref in ['H1','H2','H3']:
        x,y,_=p[ref]['at'];d.ellipse(box([x-2.8,y-2.8,x+2.8,y+2.8],x1),fill='#f7f8fa',outline='#5b6976',width=2)
    for e in sorted(r['entries'],key=lambda e:e['ref']):
        ref=e['ref'];b=e['courtyard_bbox']
        if ref.startswith('H'):continue
        color='#587d9b' if ref in ['U1','J4','J1','J2','J3','M1'] or ref.startswith('K') else '#a4bcae'
        d.rectangle(box(b,x1),fill=color,outline='#486152',width=1)
        x,y,_=e['at'];text(x1+x*scale-10,y0+y*scale-7,ref,12,'#102c27')
    text(42,820,'45.5% active display area; 19.7% smaller face than the 91 x 54 mm case.',24)
    text(42,866,'Zero clearance violations is not a routed or working PCB. Electrical routing and full 3D fit remain open.',23,'#8a4f19')
    text(42,911,'Antenna, coax, battery/probe/harness, key mechanisms and physical tests are not qualified by this drawing.',22)
    text(42,974,'Engineering study only — do not fabricate or print a final enclosure from this placement.',22,'#8a4f19')
    im.save(HERE/'compact-populated-study.png')

if __name__=='__main__':main()
