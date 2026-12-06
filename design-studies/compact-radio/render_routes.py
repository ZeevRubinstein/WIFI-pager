#!/usr/bin/env python3
"""Plot exported native copper for visual inspection, without altering CAD."""
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent;WORK=HERE/'routing'
def main():
    g=json.loads((WORK/'Pager-Compact-full-jlc-geometry.json').read_text())
    audit=json.loads((WORK/'native-audit.json').read_text())
    assert all(v['native_clearance_violations']==0 and v['native_open_connections']==0 for v in audit['vendors'].values())
    counts={v['physical_nets_connected'] for v in audit['vendors'].values()};assert len(counts)==1
    image=Image.new('RGB',(1900,1570),'#f4f6f8');d=ImageDraw.Draw(image)
    font=lambda n:ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n)
    d.text((40,24),'COMPACT PAGER / NATIVE ROUTED CANDIDATE',font=font(30),fill='#203c4c')
    d.text((40,70),f'Both vendor variants: {next(iter(counts))} connected nets, 0 DRC violations, 0 opens. Engineering review remains.',font=font(21),fill='#203c4c')
    panels=[('F.Cu / all front copper',0,(1,1,69.5,55),(40,150,900,620)),
            ('In2.Cu / internal signals',6,(1,1,69.5,55),(990,150,850,620)),
            ('USB / top layer detail',0,(2,17,18,43),(40,870,850,590)),
            ('REGULATOR / top layer detail',0,(27,20,41,35),(990,870,850,590))]
    def color(net):
        if net.startswith('USB_D'):return '#1269b0'
        if net=='GND':return '#53896a'
        if net in {'+3V3','VSYS','VSYS_ANA','VBAT','VBUS','VBUS_RAW','SW1','SW2'}:return '#c3652b'
        return '#8a80a5'
    for title,layer,bounds,frame in panels:
        x0,y0,x1,y1=bounds;ox,oy,pw,ph=frame;s=min(pw/(x1-x0),ph/(y1-y0))
        d.text((ox,oy-42),title,font=font(24),fill='#203c4c')
        canvas=Image.new('RGB',(int(pw),int(ph)),'white');c=ImageDraw.Draw(canvas)
        def point(p):return ((p[0]-x0)*s,(p[1]-y0)*s)
        for polygon in g['outline']:
            c.line([point(p) for p in polygon['shell']+[polygon['shell'][0]]],fill='#243e4e',width=2)
        for t in g['traces']:
            if t['layer']==layer:c.line([point(t['start']),point(t['end'])],fill=color(t['net']),width=max(1,round(t['width']*s)))
        for o in g['obstacles']:
            if o['layer']!=layer:continue
            if 'polys' in o and o['clearance']==.2:
                for polygon in o['polys']:
                    if len(polygon['shell'])>=3:c.polygon([point(p) for p in polygon['shell']],fill=color(o['net']))
            elif 'center' in o and o['clearance']==.2:
                x,y=point(o['center']);r=o['radius']*s;c.ellipse((x-r,y-r,x+r,y+r),fill=color(o['net']))
            if 'center' in o and o['clearance']==.3:
                x,y=point(o['center']);r=o['radius']*s;c.ellipse((x-r,y-r,x+r,y+r),fill='white')
        image.paste(canvas,(ox,oy))
    d.text((40,1515),'Blue: USB data    Orange: regulator / supplies    Green: ground    Purple: other signals',font=font(21),fill='#203c4c')
    d.text((40,1545),'Not for manufacture: power widths/returns, supplier acceptance and physical tests are unfinished.',font=font(18),fill='#9b511c')
    image.save(WORK/'compact-routed-preview.png')
if __name__=='__main__':main()
