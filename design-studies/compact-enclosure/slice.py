#!/usr/bin/env python3
"""Local Bambu Studio slice only: never connects to or starts a printer."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PROFILES=Path('/Applications/BambuStudio.app/Contents/Resources/profiles/BBL')
APP='/Applications/BambuStudio.app/Contents/MacOS/BambuStudio'

def main():
    root=HERE/'slicing';root.mkdir(exist_ok=True);sources={}
    def flatten(kind,name):
        p=PROFILES/kind/(name+'.json');d=json.loads(p.read_text())
        sources[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
        parent=d.pop('inherits',None);out=flatten(kind,parent) if parent else {}
        out.update(d);return out
    machine=flatten('machine','Bambu Lab X1 Carbon 0.4 nozzle')
    process=flatten('process','0.20mm Standard @BBL X1C')
    filament=flatten('filament','Generic PLA')
    process.update(wall_loops='3',enable_support='1',support_type='normal(auto)',support_on_build_plate_only='0')
    machine['curr_bed_type']='Textured PEI Plate'
    machine['nozzle_volume_type']=['Standard']
    # Resolve the actual standard extruder, as the GUI does. Leaving both
    # Standard/High Flow in flattened X1 presets enters a crashing CLI branch.
    # Upstream reproduction: github.com/bambulab/BambuStudio/issues/11893
    machine['extruder_variant_list']=['Direct Drive Standard']
    machine['printer_extruder_variant']=['Direct Drive Standard']
    filament['filament_colour']=['#7B9BB0']
    for name,d in [('machine',machine),('process',process),('filament',filament)]:
        (root/(name+'.json')).write_text(json.dumps(d,indent=2)+'\n')
    paths=[HERE/'prototype-stl'/n for n in ['front-print.stl','rear-print.stl','key1-print.stl','clearance-coupon-print.stl']]
    cmd=[APP,'--debug','2','--load-settings',str(root/'machine.json')+';'+str(root/'process.json'),
         '--load-filaments',str(root/'filament.json'),'--load-filament-ids','1,1,1,1','--arrange','1','--orient','0',
         '--clone-objects','1,1,4,1','--slice','0','--mstpp','120',
         '--export-3mf','compact-pager-PLA-fit-prototype.3mf','--export-settings',str(root/'effective-settings.json'),
         '--export-slicedata',str(root/'slice-data'),'--outputdir',str(root),*[str(p) for p in paths]]
    request={'scope':'Offline slice only; not sent to a printer','slicer':APP,'command':cmd,
      'user_material':'PLA or PLA+,0.4 mm nozzle','selected_profile':'Generic PLA,0.20 mm,3 walls,normal auto supports',
      'bed_assumption':'Textured PEI Plate; user must choose the actual plate/filament in Bambu Studio before printing',
      'source_profile_hashes':sources,'stl_hashes':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    (root/'request.json').write_text(json.dumps(request,indent=2)+'\n')
    with (root/'slice.log').open('w') as log:
        result=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=150)
    print(json.dumps({'exit_code':result.returncode,'log':str(root/'slice.log')}))
    raise SystemExit(result.returncode)
if __name__=='__main__':main()
