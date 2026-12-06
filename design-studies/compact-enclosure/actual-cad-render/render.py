"""Render the extracted real meshes with deterministic orthographic cameras.

Run with the bundled Python providing numpy and Pillow. This script renders CAD
geometry; it neither edits nor uses the earlier AI-generated illustration.
"""
import hashlib,json,struct,subprocess
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
data=np.load(HERE/'scene-triangles.npz')
manifest=json.loads((HERE/'render-manifest.json').read_text())
audit=json.loads((HERE/'board-model-audit.json').read_text())
parts={p['name']:p for p in manifest['parts']}
W,H=3200,3000
BG=(246,248,250)
canvas=Image.new('RGB',(W,H),BG)
draw=ImageDraw.Draw(canvas)
FONT='/System/Library/Fonts/Supplemental/Arial.ttf'
BOLD='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
def text(x,y,s,size=30,fill='#273e4b',bold=False):
 draw.multiline_text((x,y),s,font=ImageFont.truetype(BOLD if bold else FONT,size),fill=fill,spacing=9)
def camera(u,v):
 u=np.array(u,dtype=float);u/=np.linalg.norm(u)
 v=np.array(v,dtype=float);v-=u*np.dot(u,v);v/=np.linalg.norm(v)
 return np.stack([u,v,-np.cross(u,v)],axis=1)
ISO=camera([.90,-.435,0],[.25,.52,.82])
TOP=camera([1,0,0],[0,1,0])
BACK=camera([.9,-.435,0],[-.25,-.52,.82])
def render(names,frame,basis=ISO,exploded=False,tag='view',ss=2):
 triangles=[];colors=[]
 for name in names:
  tri=data[name+'_tri'].astype(float)
  if exploded:tri+=np.array(parts[name]['shift'])
  triangles.append(tri);colors.append(data[name+'_color'])
 triangles=np.concatenate(triangles);colors=np.concatenate(colors).astype(float)
 projected=triangles@basis
 lo=projected[:,:,:2].min((0,1));hi=projected[:,:,:2].max((0,1))
 x,y,w,h=frame
 scale=min((w-30)/(hi[0]-lo[0]),(h-30)/(hi[1]-lo[1]))
 origin=np.array([(w-(hi[0]-lo[0])*scale)/2,(h-(hi[1]-lo[1])*scale)/2])-lo*scale
 projected[:,:,:2]=(projected[:,:,:2]*scale+origin)*ss
 n=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0])
 length=np.linalg.norm(n,axis=1);n/=np.maximum(length[:,None],1e-20)
 n[np.dot(n,basis[:,2])<0]*=-1
 light=np.array([-.25,-.35,-1.]);light/=np.linalg.norm(light)
 shade=.57+.43*np.maximum(0,n@light)
 colors=np.clip(colors*shade[:,None]+4,0,255)
 records=np.concatenate([projected.reshape(-1,9),colors],axis=1).astype('<f4')
 inp=HERE/(tag+'.triangles.tmp');raw=HERE/(tag+'.rgba.tmp')
 with inp.open('wb') as f:
  f.write(struct.pack('<III',w*ss,h*ss,len(records)));f.write(records.tobytes())
 subprocess.run([str(HERE/'raster'),str(inp),str(raw)],check=True)
 image=Image.frombytes('RGBA',(w*ss,h*ss),raw.read_bytes()).resize((w,h),Image.Resampling.LANCZOS)
 canvas.paste(image,(x,y),image)
 inp.unlink();raw.unlink()
 def point(p):return tuple((np.array(p)@basis)[:2]*scale+origin+[x,y])
 return point,{'camera_basis':basis.tolist(),'scale_pixels_per_mm':scale,'frame':frame,'names':names,'exploded':exploded}

text(70,42,'WI-FI PAGER / ACTUAL CAD EXPLODED VIEW',59,bold=True)
text(72,127,'JLCPCB board + existing STL meshes  |  70.5 × 56 × 22 mm case  |  no generated geometry',31)
draw.line((70,196,3130,196),fill='#ccd5db',width=3)
text(70,227,'01  ASSEMBLY GEOMETRY',28,bold=True)
text(2070,227,'02  ACTUAL COMPONENT PLACEMENT',28,bold=True)
text(2070,278,'Orthographic front view of the same PCB',26)

main,main_spec=render(list(parts),(440,290,1490,2485),exploded=True,tag='exploded')
pcb,pcb_spec=render(['board'],(2050,360,1080,930),basis=TOP,tag='board-detail')
labels=[
 ('Printed front shell','Exact STL / key-mechanism candidate',(2,44,0),0),
 ('LCD + folded flex','Existing envelope meshes',(2,33,35.35),0),
 ('Four keycaps','Exact key STLs',(14,50.7,59.1),-48),
 ('Spring spaces','Envelope cylinders, not coil models',(14,50.7,71),0),
 ('Guide / stop carriers','Exact carrier STLs',(14,50.7,81),43),
 ('Single populated PCB','Native KiCad geometry + body models',(2,37,150.45),0),
 ('Battery + reservations','Existing battery, antenna and NTC meshes',(4,39,193),0),
 ('Printed rear shell','Exact STL / key-mechanism candidate',(1,42,234),0),
]
for title,subtitle,p,dy in labels:
 px,py=main(p);y=py+dy
 draw.line([(392,y),(425,y),(px,py)],fill='#647c8a',width=2)
 draw.ellipse((px-5,py-5,px+5,py+5),fill='#425e70')
 text(70,y-37,title,30,bold=True)
 # wrap subtitles in the deliberately reserved left label column.
 wraps={
 'Exact STL / key-mechanism candidate':'Exact STL / current\nkey-mechanism candidate',
 'Existing battery, antenna and NTC meshes':'Existing battery, antenna\nand NTC envelope meshes',
 'Native KiCad geometry + body models':'Native KiCad geometry\nand body models',
 'Envelope cylinders, not coil models':'Existing envelope cylinders',
 }
 text(70,y+8,wraps.get(subtitle,subtitle),23,fill='#617280')

# Footprint-centre flags explicitly identify absent 3D bodies, without inventing
# heights or changing any part positions. Native fab lines remain on their plane.
missing=audit['missing_body_models']
for r in audit['footprints']:
 if r['ref'] not in missing+['M1']:continue
 for a,b in r['fab_lines']:
  draw.line([pcb([*a,11.43]),pcb([*b,11.43])],fill='#c06825',width=3)
 x,y=pcb([*r['at'][:2],11.43])
 draw.ellipse((x-8,y-8,x+8,y+8),outline='#c06825',width=3)
 text(x+12,y-26,r['ref']+'*',22,fill='#a95016',bold=True)

# Native-coordinate labels, including U4; annotation positions do not locate parts.
for ref,label,offset in [('U1','U1 · ESP32-S3-WROOM-1U',(-95,-90)),('U4','U4',(18,-45)),('J4','J4 · 50-pin FPC',(-195,80))]:
 r=next(r for r in audit['footprints'] if r['ref']==ref)
 x,y=pcb([*r['at'][:2],11.4]);tx,ty=x+offset[0],y+offset[1]
 # White backing keeps labels legible over the native mesh.
 f=ImageFont.truetype(BOLD,23);box=draw.textbbox((tx,ty),label,font=f)
 draw.rectangle((box[0]-6,box[1]-5,box[2]+6,box[3]+5),fill='#f6f8fa')
 draw.text((tx,ty),label,font=f,fill='#263e4b')
 draw.line([(tx+10,ty+28),(x,y)],fill='#526978',width=2)

text(2070,1330,f"{audit['assembly_components']-len(missing)} component bodies / {audit['assembly_components']} populated placements",30,bold=True)
text(2070,1380,'All 115 native footprints retained, including U4.',27)
text(2070,1440,'* Missing body CAD — footprints shown:',28,fill='#a95016',bold=True)
text(2070,1486,'J1 · battery connector     L1 · inductor\nU2 · charger     U3 · regulator\nU6 · USB controller     U10 · load switch\nM1 · separate case-installed motor',26,fill='#8d4e22')
text(2070,1680,'ESP32: official Espressif STEP model.\nHirose J4: exact-part KiCad library model.\nOther bodies: existing board-linked KiCad models.',25)

text(2070,1850,'03  SHELL INTERIORS / EXACT STLs',28,bold=True)
fview,f_spec=render(['front'],(2050,1930,520,420),basis=BACK,tag='front-inside')
rview,r_spec=render(['rear'],(2600,1930,520,420),basis=ISO,tag='rear-inside')
text(2100,2370,'Front / guides + posts',25)
text(2645,2370,'Rear / rails + ledges',25)
draw.rounded_rectangle((2040,2480,3130,2780),radius=12,fill='#eaf0f3')
text(2070,2510,'SOURCE STATUS',27,bold=True)
text(2070,2562,'Solid mesh geometry comes directly from source files.\nEnvelope colors identify unfinished hardware geometry.\nKey mechanics remain an unqualified prototype.\nExploded separation is for visibility only.',25)

draw.line((70,2850,3130,2850),fill='#ccd5db',width=3)
text(70,2880,'Source: Pager-Compact-direct-jlc.kicad_pcb  +  compact-enclosure/key-mechanism/stl  +  prototype-stl',26)
text(70,2924,'Board and source meshes unchanged. Missing CAD is exposed; this render is not a physical-fit validation.',25,fill='#617280')
output=HERE/'jlc-pager-actual-exploded.png'
canvas.save(output)
canvas.resize((1600,1500),Image.Resampling.LANCZOS).save(HERE/'jlc-pager-actual-exploded-preview.png')
checks={
 'board_source_unchanged':hashlib.sha256((ROOT/audit['source']).read_bytes()).hexdigest()==audit['source_sha256'],
 'stl_sources_unchanged':all(hashlib.sha256((ROOT/r['path']).read_bytes()).hexdigest()==r['sha256'] for r in manifest['inputs']),
 'placement_and_pad_net_equality':audit['placements_and_pad_nets_unchanged'],
 'source_footprints':audit['footprint_count'],'populated_placements':audit['assembly_components'],
 'body_models':audit['assembly_components']-len(missing),'missing_bodies_explicitly_marked':missing+['M1'],
 'mounting_hole_rays':manifest['mounting_holes_open'],
 'output':output.name,'image_pixels':[W,H],
 'cameras':{'exploded':main_spec,'board':pcb_spec,'front_interior':f_spec,'rear_interior':r_spec}}
assert checks['board_source_unchanged'] and checks['stl_sources_unchanged'] and checks['placement_and_pad_net_equality']
(HERE/'render-verification.json').write_text(json.dumps(checks,indent=2)+'\n')
print(output)
