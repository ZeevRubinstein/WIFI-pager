#!/usr/bin/env python3
"""Independently inspect native 3MF meshes, profiles and exported extrusion paths."""
import hashlib,json,math,re,struct,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
HERE=Path(__file__).resolve().parent;OUT=HERE/'slicing'
NS={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
P='{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(tri):
    # Canonical unordered triangle vertices, with stable micrometre-scale keys.
    rows=[]
    for t in tri:rows.append(sorted(t.tolist(),key=lambda v:tuple(np.round(v,3))))
    return np.array(sorted(rows,key=lambda t:tuple(np.round(t,3).ravel())))
def main():
    project=OUT/'pager-plastics-R1-X1C-0.4-PLA.3mf';sliced=OUT/'pager-plastics-R1-X1C-0.4-PLA.gcode.3mf'
    records=[];inputs=[Path(__file__),project,sliced]
    with zipfile.ZipFile(project) as z:
        assert z.testzip() is None
        model=ET.fromstring(z.read('3D/3dmodel.model'));assert model.get('unit')=='millimeter'
        meta=ET.fromstring(z.read('Metadata/model_settings.config'))
        configs={o.get('id'):o for o in meta.findall('object')}
        objects={o.get('id'):o for o in model.findall('./m:resources/m:object',NS)}
        assert len(model.findall('./m:build/m:item',NS))==9
        for item in model.findall('./m:build/m:item',NS):
            cfg=configs[item.get('objectid')];part=cfg.find('part');attrs={p.get('key'):p.get('value') for p in part.findall('metadata') if p.get('key')}
            filename=attrs['source_file'];path=HERE/'stl'/filename;inputs.append(path)
            source=path.read_bytes();count=struct.unpack_from('<I',source,80)[0]
            original=np.array([struct.unpack_from('<12f',source,84+i*50)[3:] for i in range(count)]).reshape(-1,3,3)
            component=objects[item.get('objectid')].find('./m:components/m:component',NS)
            assert component.get('transform')=='1 0 0 0 1 0 0 0 1 0 0 0'
            meshroot=ET.fromstring(z.read(component.get(P+'path').lstrip('/')))
            vertices=np.array([[float(v.get(k)) for k in ['x','y','z']] for v in meshroot.findall('.//m:vertex',NS)])
            faces=np.array([[int(t.get(k)) for k in ['v1','v2','v3']] for t in meshroot.findall('.//m:triangle',NS)])
            offset=np.array([float(attrs['source_offset_'+a]) for a in 'xyz'])
            actual=vertices[faces]+offset
            assert count==len(actual)
            error=float(np.abs(canonical(original)-canonical(actual)).max());assert error<.00002,(filename,error)
            transform=np.array([float(v) for v in item.get('transform').split()]).reshape(4,3)
            assert np.allclose(transform[:3]@transform[:3].T,np.eye(3),atol=1e-7)
            assert np.allclose(transform[2],[0,0,1],atol=1e-7),'Print orientation changed'
            placed=vertices@transform[:3]+transform[3];lo=placed.min(axis=0);hi=placed.max(axis=0)
            assert abs(lo[2])<.00002 and min(lo[:2])>28 and max(hi[:2])<246
            stats=part.find('mesh_stat').attrib
            assert all(int(v)==0 for k,v in stats.items() if k!='face_count')
            records.append({'source':filename,'triangles':count,'maximum_vertex_difference_mm':error,'plate_bounds_mm':[lo.tolist(),hi.tolist()]})
        settings=json.loads(z.read('Metadata/project_settings.config'))
    with zipfile.ZipFile(sliced) as z:
        assert z.testzip() is None
        saved=json.loads(z.read('Metadata/project_settings.config'))
        keys=['printer_model','nozzle_diameter','layer_height','wall_loops','curr_bed_type','filament_settings_id','enable_support','support_type']
        assert all(saved[k]==settings[k] for k in keys)
        assert settings['printer_model']=='Bambu Lab X1 Carbon' and settings['nozzle_diameter']==['0.4']
        assert settings['layer_height']=='0.2' and settings['wall_loops']=='4'
        plate=ET.fromstring(z.read('Metadata/slice_info.config')).find('plate')
        facts={m.get('key'):m.get('value') for m in plate.findall('metadata')}
        assert facts['outside']=='false' and facts['support_used']=='true'
        assert {o.get('name') for o in plate.findall('object')}=={r['source'] for r in records}
        assert all(o.get('skipped')=='false' for o in plate.findall('object'))
        gbytes=z.read('Metadata/plate_1.gcode');g=gbytes.decode()
        expected_md5=z.read('Metadata/plate_1.gcode.md5').decode().strip()
        assert hashlib.md5(gbytes).hexdigest().lower()==expected_md5.lower()
        warnings=[x.attrib for x in plate.findall('warning')]
    pos=np.zeros(3);layer=None;feature='Custom';segments=[];relative_e=True;last_e=0
    for line in g.splitlines():
        if line.startswith('; Z_HEIGHT:'):layer=float(line.split(':')[1])
        if line.startswith('; FEATURE:'):feature=line.split(':',1)[1].strip()
        if line.startswith('M83'):relative_e=True
        if line.startswith('M82'):relative_e=False
        code=line.split(';')[0].strip()
        if code.startswith('G92 E'):last_e=float(code[5:]);continue
        if not re.match(r'^G[0123]\s',code):continue
        vals={k:float(v) for k,v in re.findall(r'([XYZEFIJ])(-?(?:\d+\.?\d*|\.\d+))',code)}
        end=pos.copy()
        for i,k in enumerate('XYZ'):
            if k in vals:end[i]=vals[k]
        extrusion=vals.get('E',0) if relative_e else vals.get('E',last_e)-last_e
        if 'E' in vals:last_e=vals['E']
        if layer is not None and extrusion>0 and feature!='Custom' and np.linalg.norm(end[:2]-pos[:2])>1e-5:
            points=[pos[:2].copy(),end[:2].copy()]
            if code.startswith(('G2 ','G3 ')):
                center=pos[:2]+[vals.get('I',0),vals.get('J',0)];a=math.atan2(*(pos[:2]-center)[::-1]);b=math.atan2(*(end[:2]-center)[::-1]);delta=(b-a)%(2*math.pi)
                if code.startswith('G2 '):delta=delta-2*math.pi
                r=np.linalg.norm(pos[:2]-center);points=[center+r*np.array([math.cos(t),math.sin(t)]) for t in np.linspace(a,a+delta,12)]
            segments.append((layer,feature,np.array(points)))
        pos=end
    first=[p for z,f,p in segments if abs(z-.2)<1e-7];assert first
    for record in records:
        lo,hi=np.array(record['plate_bounds_mm']);record['first_layer_extrusion_segments']=sum(bool(np.any(np.all((p>=lo[:2]-.5)&(p<=hi[:2]+.5),axis=1))) for p in first)
        assert record['first_layer_extrusion_segments']>0
    im=Image.new('RGB',(1800,1000),'#f4f6f8');draw=ImageDraw.Draw(im)
    font=lambda n:ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n)
    draw.text((35,25),'EXPORTED TOOLPATH CHECK / X1 CARBON 0.4 mm',font=font(30),fill='#233e50')
    allpoints=np.concatenate(first);lo=allpoints.min(axis=0)-3;hi=allpoints.max(axis=0)+3
    scale=min(790/(hi[0]-lo[0]),720/(hi[1]-lo[1]))
    for i,z0 in enumerate([.2,4.2]):
        ox=35+i*900;oy=150
        draw.text((ox,100),f'Z = {z0:g} mm. Supports red; model blue.',font=font(22),fill='#233e50')
        def xy(p):return [(ox+(x-lo[0])*scale,oy+(hi[1]-y)*scale) for x,y in p]
        for p in first:draw.line(xy(p),fill='#d9dee2',width=1)
        selected=[(f,p) for z,f,p in segments if abs(z-z0)<1e-6]
        assert selected
        for f,p in selected:draw.line(xy(p),fill='#c64a3a' if 'Support' in f else '#285f8d',width=2)
    draw.text((35,950),'Geometry/slicer check only. Bambu PLA Basic profile: match your actual spool. No physical print or strength result claimed.',font=font(21),fill='#8a4f19')
    im.save(OUT/'toolpath-check.png')
    report={'status':'PASS_NATIVE_BAMBU_GEOMETRY_AND_TOOLPATHS_WITH_PLA_ADVISORY','release_ready':False,
      'objects':records,'settings':{k:settings[k] for k in keys},'slicer_estimate_seconds':int(facts['prediction']),
      'slicer_estimate_grams':float(facts['weight']),'warnings':warnings,'plate_outside':False,'gcode_md5_verified':True,
      'actual_profile_note':'Bambu Studio 2.4.0.70 GUI slice: Bambu PLA Basic, textured PEI plate 55 C, nozzle 220 C. 0.2 mm model layers with independent support layers. Select the actual PLA/PLA+ spool profile and re-slice before printing if different.',
      'warning_interpretation':'Saved slice flags bed_temperature_too_high_than_filament: 55 C plate versus 45 C profile vitrification setting. No hardware print or thermal qualification claimed.',
      'scope':'Source triangle coordinates preserved within 0.00002 mm numerical comparison tolerance, not manufacturing accuracy. Unit/orientation, bed placement, settings, skipped-object flags, G-code integrity and first-layer path presence checked; no physical print, thermal or strength validation.',
      'input_hashes':{str(p.relative_to(HERE)):sha(p) for p in inputs}}
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','slicer_estimate_seconds','slicer_estimate_grams','warnings']},indent=2))
if __name__=='__main__':main()
