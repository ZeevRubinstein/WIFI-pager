"""Thicker internal retainers with unchanged PCB position and battery allowances.

Engineering candidate, not a print release. The annular key candidate is used
as the surrounding assembly; its activation/calibration limitation remains.
Only this study directory is written. Original R2 and key studies stay intact.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import trimesh

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
ROOT=BASE.parents[1]
ANNULAR=BASE/'key-review/annular-stop'
R2=BASE/'assembly-r2'
spec=importlib.util.spec_from_file_location('annular_for_battery',ANNULAR/'build.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
b=a.b
DEPTH_INCREASE=1.6
BAR_THICKNESS=4.0


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def protected_hashes():
    paths=[]
    for d in [R2,ANNULAR]:
        paths += [p for p in d.rglob('*') if p.is_file() and '__pycache__' not in p.parts and '.matplotlib' not in p.parts]
    native=json.loads((R2/'native-pcb-envelopes.json').read_text())
    for record in native['boards'].values():
        p=ROOT/record['path'];assert sha(p)==record['sha256'];paths.append(p)
    paths += [BASE/'build.py',ROOT/'rev-f/mechanical/enclosure.py',
              ROOT/'design-studies/compact-radio/quotes/2026-12-04-direct/quote-data.json']
    return {str(p.relative_to(ROOT)):sha(p) for p in paths}


def build():
    # Only in-memory parameters in this isolated imported module are changed.
    previous=(b.DEPTH,b.BACK_INNER,b.BAR_THICK)
    try:
        b.DEPTH=25.9+DEPTH_INCREASE
        b.BACK_INNER=23.5+DEPTH_INCREASE
        b.BAR_THICK=BAR_THICKNESS
        parts,hardware,springs,env,cfg,rings=a.build()
    finally:
        b.DEPTH,b.BACK_INNER,b.BAR_THICK=previous
    # Supersede the obsolete 3 mm cube in this inspection assembly only.
    # This remains a full-part/attachment allowance, not a completed harness.
    env.pop('thermistor')
    back=23.5+DEPTH_INCREASE-1.
    ntc={}
    for thickness in [4.7,5.3,6.36]:
        front=back-thickness
        ntc[str(thickness)]=b.box(33.35,15.,front-.132-2.4,3.8,18.5,2.4)
    return parts,hardware,springs,env,cfg,rings,ntc


def main():
    before=protected_hashes()
    p,h,s,e,c,r,ntc=build()
    out=HERE/'inspection-stl';out.mkdir(exist_ok=True)
    records={}
    for name in ['rear-shell','battery-retainer-1','battery-retainer-2']:
        solid=p[name];m=b.mesh(solid)
        assert len(solid.decompose())==1 and m.is_volume
        path=out/(name+'-assembly.stl');m.export(path)
        actual=trimesh.load(path,force='mesh')
        assert actual.is_volume and actual.is_watertight
        assert abs(actual.volume-solid.volume())<.05
        bed=m.copy()
        if name=='rear-shell':bed.apply_transform(trimesh.transformations.rotation_matrix(math.pi,[1,0,0]))
        bed.apply_translation(-bed.bounds[0])
        print_path=out/(name+'-print-orientation.stl');bed.export(print_path)
        records[name]=dict(assembly_sha256=sha(path),print_orientation_sha256=sha(print_path),
                          bounds_mm=actual.bounds.tolist(),volume_mm3=float(actual.volume),connected=True)
    for name,solid in {'PCB':e['PCB'],'battery-growth':e['battery-growth'],
                        'NTC-growth':ntc['6.36'],**{n:v for n,v in h.items() if n.startswith('battery-')}}.items():
        b.mesh(solid).export(out/(name+'.stl'))
    assert protected_hashes()==before
    report=dict(status='BATTERY RETAINER CANDIDATE; NOT RELEASED / DO NOT PRINT',
        case_mm=[71.7,61.8,26.5+DEPTH_INCREASE],depth_increase_mm=DEPTH_INCREASE,bar_thickness_mm=BAR_THICKNESS,
        unchanged_pcb_front_z_mm=11.45,unchanged_bar_front_z_mm=13.4,
        battery_back_z_mm=23.5+DEPTH_INCREASE-1.,battery_rear_lining_allowance_mm=1.,
        battery_growth_dimensions_mm=[62.7,35.7,6.36],nominal_growth_to_bar_gap_mm=.34,
        parts=records,protected_source_sha256=before,script_sha256=sha(Path(__file__)),release_ready=False)
    (HERE/'geometry.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','case_mm','bar_thickness_mm','parts']}),flush=True)


if __name__=='__main__':main()
