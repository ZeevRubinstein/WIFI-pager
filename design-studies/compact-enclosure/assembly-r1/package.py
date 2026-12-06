"""Seal only checked deliverables; reject stale mesh/slice/PCB evidence."""
from pathlib import Path
import json,hashlib,zipfile
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
sha=lambda b:hashlib.sha256(b).hexdigest()
v=json.loads((H/'validation.json').read_text());s=json.loads((H/'slicing/verification.json').read_text())
assert v['status']=='PASS_WITH_PHYSICAL_QUALIFICATION_PENDING'
assert s['status']=='PASS_NATIVE_BAMBU_GEOMETRY_AND_TOOLPATHS_WITH_PLA_ADVISORY'
assert len(v['mesh_checks'])==9 and len(s['objects'])==9
for name,r in v['mesh_checks'].items():
 assert sha((H/'stl'/f'{name}-assembly.stl').read_bytes())==r['sha256'],('stale mesh check',name)
for path,digest in s['input_hashes'].items():
 assert sha((H/path).read_bytes())==digest,('stale slice check',path)
audit=json.loads((H.parent/'physical-review/audit.json').read_text())
for path,digest in audit['protected_source_sha256'].items():
 assert sha((ROOT/path).read_bytes())==digest,('protected source changed',path)
names=['START-HERE.txt','ASSEMBLY-GUIDE.txt','ASSEMBLY-GUIDE.pdf','hardware-BOM.csv','hardware.json',
 'cutting-template.pdf','assembly-sections.pdf','geometry.json','validation.json','native-pcb-envelopes.json',
 'slicing/pager-plastics-R1-X1C-0.4-PLA.3mf','slicing/pager-plastics-R1-X1C-0.4-PLA.gcode.3mf',
 'slicing/verification.json','slicing/toolpath-check.png']
files={n:(H/n).read_bytes() for n in names}
for p in sorted((H/'stl').glob('*-print.stl')):files['stl/'+p.name]=p.read_bytes()
for p in sorted((H/'stl').glob('*-assembly.stl')):files['stl/'+p.name]=p.read_bytes()
files['SHA256SUMS.json']=(json.dumps({n:sha(b) for n,b in files.items()},indent=2)+'\n').encode()
archive=H/'Pager-Plastics-R1-X1C-Package.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
 for n,b in files.items():z.writestr(n,b)
with zipfile.ZipFile(archive) as z:
 assert z.testzip() is None
 for n,b in files.items():assert z.read(n)==b,n
 report={'status':'PASS_PACKAGE_INTEGRITY','archive':archive.name,'archive_sha256':sha(archive.read_bytes()),
  'members':len(files),'protected_files_unchanged':len(audit['protected_source_sha256']),
  'print_ready_scope':'one physical fit print with actual filament profile',
  'production_qualified':False,'physical_acceptance_complete':False,
  'checks':['STL report hashes current','Bambu report hashes current','protected sources unchanged','ZIP CRC and each member readback'],'member_hashes':json.loads(files['SHA256SUMS.json'])}
(H/'package-verification.json').write_text(json.dumps(report,indent=2)+'\n')
with zipfile.ZipFile(H/'Four-Revised-Keys-STL.zip','w',zipfile.ZIP_DEFLATED) as z:
 for i in range(1,5):z.write(H/'stl'/f'key-{i}-print.stl',f'key-{i}-print.stl')
print(json.dumps({k:v for k,v in report.items() if k!='member_hashes'},indent=2))
