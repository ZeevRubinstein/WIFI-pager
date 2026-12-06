"""Create dimensioned templates and assembly notes from checked CAD data."""
import json,re,html
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor,white
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,PageBreak,Table,TableStyle
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
H=Path(__file__).resolve().parent; W,T=A4
def header(c,title,subtitle):
 c.setFillColor(HexColor('#16384a'));c.setFont('Helvetica-Bold',18);c.drawString(36,T-42,title)
 c.setFillColor(HexColor('#526471'));c.setFont('Helvetica',9);c.drawString(36,T-60,subtitle)
def footer(c,p):
 c.setFont('Helvetica',8);c.setFillColor(HexColor('#526471'));c.drawString(36,24,'Wi-Fi pager / Plastics R1 / 4 December 2026');c.drawRightString(W-36,24,str(p))

# True physical scale, with an explicit check bar. No scale-to-page artwork.
c=canvas.Canvas(str(H/'cutting-template.pdf'),pagesize=A4)
header(c,'Adhesive and brass cut template','PRINT AT 100% / ACTUAL SIZE. Verify the 100 mm scale before cutting.')
ox,oy=45*mm,192*mm
c.setFont('Helvetica-Bold',10);c.drawString(36,T-100,'LCD placement: viewed from the front; dimensions in mm')
def rect(x,y,w,h,fill=False):c.rect(ox+x*mm,oy-(y+h)*mm,w*mm,h*mm,stroke=1,fill=int(fill))
c.setStrokeColor(HexColor('#526471'));c.setLineWidth(.5);rect(2,3,59.46,42.72)
c.setDash(2,2);rect(4.9,6,48.96,36.72);c.setDash()
c.setFillColor(HexColor('#77c0d2'));c.setStrokeColor(HexColor('#1d6177'))
for r in [(4.2,3.4,48.6,1.4),(4.2,43.9,48.6,1.4),(2.4,4.9,1.4,39.9),(55,4.9,1.4,39.9)]:rect(*r,True)
c.setFillColor(HexColor('#16384a'));c.setFont('Helvetica',9)
c.drawString(36,140*mm,'Solid outline: panel body. Dashed: active area. Blue: 9472LE adhesive.')
c.drawString(36,134*mm,'Use only the inactive perimeter; do not bridge the window or flex exit.')
c.setFont('Helvetica-Bold',10);c.drawString(36,121*mm,'Separate cut pieces (one pager)')
c.setFont('Helvetica',9);c.drawString(36,114*mm,'3M 9472LE: 0.132 mm thick without liner')
c.setStrokeColor(HexColor('#16384a'));c.setLineWidth(.35)
for i in range(2):c.rect(36,(104-i*6)*mm,48.6*mm,1.4*mm)
c.drawString(190,101*mm,'2 x 48.6 x 1.4')
for i in range(2):c.rect(36,(88-i*6)*mm,39.9*mm,1.4*mm)
c.drawString(170,85*mm,'2 x 39.9 x 1.4')
for i in range(4):c.rect(36+i*12*mm,68*mm,3*mm,2*mm)
c.drawString(36,61*mm,'4 x 3 x 2 mm: cut both brass pads AND matching adhesive patches.')
c.drawString(36,55*mm,'Brass: K&S 0.010 inch (0.254 mm). Deburr flat; no sharp corners or loose chips.')
c.setLineWidth(1);c.line(36,39*mm,36+100*mm,39*mm)
for n in range(0,101,10):c.line(36+n*mm,37*mm,36+n*mm,41*mm)
c.setFont('Helvetica',8);c.drawString(36,32*mm,'100 mm verification bar (must measure 100 mm after printing)')
footer(c,1);c.save()

# Native mesh cross-sections from the same validator, not idealized sketches.
v=json.loads((H/'validation.json').read_text())
colors={'shell':'#386a83','frame':'#ab5c18','key':'#804591','metal':'#535963','spring':'#20857d','pcb':'#239344','battery':'#bd5062','lcd':'#425d91'}
def col(name):
 return colors['shell' if 'shell' in name else 'frame' if 'frame' in name else 'key' if name.startswith('key-') else 'spring' if name.startswith('spring') else 'pcb' if name in ['PCB','K2'] else 'battery' if 'battery' in name else 'lcd' if name=='LCD' else 'metal']
def plot(c,sec,box,limits):
 x,y,w,h=box;lo,hi,zlo,zhi=limits;sc=min(w/(hi-lo),h/(zhi-zlo));ox=x+(w-(hi-lo)*sc)/2;oy=y+(h-(zhi-zlo)*sc)/2
 c.saveState();clip=c.beginPath();clip.rect(x,y,w,h);c.clipPath(clip,stroke=0)
 for name,segments in sec['layers'].items():
  if not segments:continue
  c.setStrokeColor(HexColor(col(name)));c.setLineWidth(.7)
  p=c.beginPath()
  for a,b in segments:p.moveTo(ox+(a[0]-lo)*sc,oy+(zhi-a[1])*sc);p.lineTo(ox+(b[0]-lo)*sc,oy+(zhi-b[1])*sc)
  c.drawPath(p)
 c.restoreState();c.setStrokeColor(HexColor('#c9d1d5'));c.setLineWidth(.4);c.rect(x,y,w,h)
def legend(c,y):
 for i,(text,kind) in enumerate([('Shell','shell'),('Frame','frame'),('Key / wear pad','key'),('Metal hardware','metal'),('Spring envelope','spring'),('PCB / switch','pcb')]):
  x=36+(i%3)*175;yy=y-(i//3)*16;c.setFillColor(HexColor(colors[kind]));c.rect(x,yy,9,9,fill=1,stroke=0);c.setFont('Helvetica',9);c.drawString(x+14,yy,text)
c=canvas.Canvas(str(H/'assembly-sections.pdf'),pagesize=A4)
header(c,'Four identical retained key mechanisms','Actual CAD section at X = 28 mm (key 2). Other keys repeat at X = 14, 42, 56 mm.')
plot(c,v['sections'][1],(72,250,450,455),(45.5,59.5,-1,13.1));legend(c,218)
c.setFillColor(HexColor('#16384a'));c.setFont('Helvetica',10)
for i,t in enumerate(['Front at top; PCB at bottom. Left: stem and annular spring envelope.',
 'Right: brass wear pad, flat-point M2x8 screw, M2 insert and jam nut.',
 'Nominal stop shown at 0.8 mm travel; adjust each key against the real switch.',
 'Installed spring length 4.0 mm; stem is guided by the screwed retaining frame.',
 'This is geometry evidence. It does not measure click force, wear or print strength.']):c.drawString(36,157-i*17,t)
footer(c,1);c.showPage()
header(c,'Screw mounts and battery retention','Actual CAD sections. Dimensions are nominal; hardware details are in hardware-BOM.csv.')
plot(c,v['sections'][0],(36,340,185,360),(59,71.5,-1,24.3))
c.setFillColor(HexColor('#16384a'));c.setFont('Helvetica-Bold',11);c.drawString(242,677,'Case screw / metal standoff')
c.setFont('Helvetica',9)
for i,t in enumerate(['Section through the upper-right PCB hole.', 'Top: front M2x6 socket cap screw.', 'Middle: 6 mm M2 female/female standoff.', 'PCB rests on the standoff datum.', 'Silicone ring clamps from behind.', 'Bottom: rear M2x12 socket cap screw.', '', 'Nominal thread engagement:', 'front 1.73 mm; rear 3.25 mm.', 'Opposing screw tips stay 1.02 mm apart.', '', 'No self-tapping screw in a printed post.']):c.drawString(242,652-i*18,t)
plot(c,v['sections'][2],(36,171,523,138),(-1,72,12.4,25.5))
c.setFont('Helvetica',9)
for i,t in enumerate(['Battery section: low, broad-root guides; two straps close outside the rear shell.', 'Red: reserved maximum battery-growth envelope and strap envelopes, not real pouch deformation.', 'Straps must measure <=0.8 mm thick. Exact pouch, lead exit and grip remain physical checks.', 'The reserved 6.36 mm thickness is not a manufacturer-approved swelling allowance.']):c.drawString(36,145-i*16,t)
footer(c,2);c.save()

styles=getSampleStyleSheet();styles.add(ParagraphStyle(name='GuideBody',fontName='Helvetica',fontSize=9.5,leading=13,spaceAfter=8))
styles.add(ParagraphStyle(name='GuideHeading',fontName='Helvetica-Bold',fontSize=12,leading=15,spaceBefore=12,spaceAfter=7,keepWithNext=True,textColor=HexColor('#16384a')))
story=[]
raw=(H/'ASSEMBLY-GUIDE.txt').read_text()
for block in raw.split('\n\n'):
 lines=block.splitlines()
 if len(lines)==1 and block.isupper():story.append(Paragraph(html.escape(block),styles['GuideHeading']));continue
 if len(lines)>1 and lines[0].isupper():story.append(Paragraph(html.escape(lines.pop(0)),styles['GuideHeading']))
 groups=[];current=[]
 for line in lines:
  if re.match(r'^(?:\d+\. |\[ \]|- )',line) and current:
   groups.append(current);current=[]
  current.append(line)
 if current:groups.append(current)
 for group in groups:
  text=html.escape(' '.join(l.strip() for l in group))
  story.append(Paragraph(text,styles['GuideBody']))
def page(c,d):footer(c,d.page)
SimpleDocTemplate(str(H/'ASSEMBLY-GUIDE.pdf'),pagesize=A4,leftMargin=36,rightMargin=36,topMargin=30,bottomMargin=44).build(story,onFirstPage=page,onLaterPages=page)
print('Created cutting-template.pdf, assembly-sections.pdf and ASSEMBLY-GUIDE.pdf')
