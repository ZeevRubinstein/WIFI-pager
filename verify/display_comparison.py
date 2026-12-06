#!/usr/bin/env python3
"""Print actual pager-render output at three candidate panels' physical active sizes."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'design-studies'
OUT.mkdir(exist_ok=True)
message = {'title':'Pager readability sample',
           'body':'123456789012345678901234567890\nAllow access to the data grid?\nהאם לאפשר גישה לנתונים?\nMeeting at 14:30 / פגישה',
           'choices':['Allow / אפשר','Deny / דחה']}
with tempfile.TemporaryDirectory(prefix='pager-readability-') as tmp:
    executable = Path(tmp) / 'pager-render'
    subprocess.run(['clang','-fobjc-arc','-framework','Foundation','-framework','CoreText','-framework','CoreGraphics',
                    str(ROOT/'api/render.m'),'-o',str(executable)],check=True)
    rendered = subprocess.run([str(executable)],input=json.dumps(message),text=True,capture_output=True,check=True)
    frame = base64.b64decode(json.loads(rendered.stdout)[0])
assert len(frame) == 9600
# Pager protocol: a set bit is black; PIL's one-bit image uses the opposite polarity.
sample = ImageOps.invert(Image.frombytes('1',(320,240),frame).convert('L'))
sample.save(OUT/'readability-sample.png')
(OUT/'readability-message.json').write_text(json.dumps(message,ensure_ascii=False,indent=2)+'\n')
options = [
    {'name':'2.0-inch / ER-TFT020-3','active':(40.8,30.6),'body':(47.8,34.6),'price':4.36,
     'evidence':'Downloaded datasheet pp. 5-6; drawing visually checked.'},
    {'name':'2.4-inch / ER-TFT024IPS-3','active':(48.96,36.72),'body':(59.46,42.72),'price':6.37,
     'evidence':'Archived manufacturer datasheet p. 5; flex mating unresolved.'},
    {'name':'2.8-inch / ER-TFT028A2-4','active':(57.6,43.2),'body':(69.3,50.2),'price':7.08,
     'evidence':'Live manufacturer webpage; engineering drawing still pending.'},
]
pdf = OUT/'display-readability-actual-size.pdf'
c = canvas.Canvas(str(pdf),pagesize=A4)
c.setTitle('Wi-Fi pager: physical display readability comparison')
c.setFont('Helvetica-Bold',16); c.drawString(18*mm,279*mm,'Wi-Fi pager: actual-size text comparison')
c.setFont('Helvetica',10); c.drawString(18*mm,271*mm,'Print at 100% / actual size. Disable Fit to page. Check the 50 mm ruler below.')
c.setFont('Helvetica',9); c.drawString(18*mm,263*mm,'Identical 320 x 240 bitmap from the production Mac renderer. No screen or PCB is selected.')
for option, y in zip(options,[212,145,78]):
    aw, ah = option['active']; bw,bh = option['body']
    c.drawImage(ImageReader(sample),18*mm,y*mm,width=aw*mm,height=ah*mm)
    c.setStrokeColorRGB(.25,.25,.25); c.rect(18*mm,y*mm,aw*mm,ah*mm)
    x = 87*mm
    c.setFillColorRGB(0,0,0); c.setFont('Helvetica-Bold',11); c.drawString(x,(y+ah-2)*mm,option['name'])
    c.setFont('Helvetica',9)
    lines = [f'Active image: {aw:g} x {ah:g} mm', f'Bare panel: {bw:g} x {bh:g} mm (not the enclosure)',
             f'16.5-pixel body font: {16.5*aw/320:.2f} mm nominal em size',
             f'Panel retail: ${option["price"]:.2f}; excludes connector, freight and tax.']
    for i,line in enumerate(lines): c.drawString(x,(y+ah-9-i*5)*mm,line)
    c.setFont('Helvetica',8); c.drawString(18*mm,(y-6)*mm,option['evidence'])
    c.drawString(18*mm,(y-11)*mm,'Panel image only. Glass borders, flex, keys, battery and enclosure are not shown.')
c.setStrokeColorRGB(0,0,0); c.line(18*mm,49*mm,68*mm,49*mm)
for x in [18,28,38,48,58,68]: c.line(x*mm,47*mm,x*mm,51*mm)
c.setFont('Helvetica',9); c.drawString(18*mm,42*mm,'This line must measure 50 mm after printing.')
c.setFont('Helvetica',9)
c.drawString(18*mm,31*mm,'Decision use: compare readability and size before ordering exact-panel validation samples.')
c.drawString(18*mm,25*mm,'Printed contrast cannot prove brightness, viewing angle or real-panel legibility.')
c.drawString(18*mm,19*mm,'Supplier availability is separate: none of these panels is yet qualified at both factories.')
c.save()
manifest = {'renderer_source_sha256':hashlib.sha256((ROOT/'api/render.m').read_bytes()).hexdigest(),
            'frame_sha256':hashlib.sha256(frame).hexdigest(),'options':options,
            'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
            'scope':'Readability study, not PCB/enclosure CAD or a sourcing commitment'}
(OUT/'display-comparison.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(pdf)
