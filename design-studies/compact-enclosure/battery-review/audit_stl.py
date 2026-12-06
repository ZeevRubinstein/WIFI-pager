"""Measure critical dimensions from exported STL using triangle ray intersections."""
import importlib.util
import json
from pathlib import Path
import numpy as np
import trimesh
import hashlib

H=Path(__file__).resolve().parent
source=H.parent/'assembly-r2/audit_export.py'
spec=importlib.util.spec_from_file_location('original_ray_audit',source)
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)


def main():
    folder=H/'inspection-stl'
    paths={n:folder/(n+'.stl') for n in ['rear-shell-assembly','battery-retainer-1-assembly','battery-retainer-2-assembly','PCB','battery-growth']}
    meshes={n:trimesh.load(p,force='mesh') for n,p in paths.items()}
    rows=[]
    for x in [18.5,53.]:
        for y in [5.2,48.5]:
            hits=r.hits(meshes['rear-shell-assembly'],x,y)
            assert hits==[22.1,27.5],(x,y,hits)
            rows.append(dict(xy=[x,y],hits_mm=hits,solid_below_blind_pilot_mm=hits[-1]-hits[0]))
    samples=[]
    for i,x in enumerate([18.5,53.],1):
        for y in [18.,25.,32.]:
            hits=r.hits(meshes[f'battery-retainer-{i}-assembly'],x,y)
            assert hits==[13.4,17.4],hits
            pcb=r.hits(meshes['PCB'],x,y)
            battery=r.hits(meshes['battery-growth'],x,y)
            assert abs(pcb[-1]-12.65)<1e-4 and abs(battery[0]-17.74)<1e-4
            samples.append(dict(xy=[x,y],bar_hits_mm=hits,bar_thickness_mm=hits[-1]-hits[0],
                                PCB_gap_mm=hits[0]-pcb[-1],growth_gap_mm=battery[0]-hits[-1]))
    # End screws bear on a 2 mm seat: probe within head radius but outside
    # the central through bore. It must remain despite the thicker centre.
    seats=[]
    for i,x in enumerate([18.5,53.],1):
        for y in [5.2,48.5]:
            hits=r.hits(meshes[f'battery-retainer-{i}-assembly'],x+1.5,y)
            assert hits==[15.4,17.4],hits
            seats.append(dict(xy=[x+1.5,y],hits_mm=hits,bearing_thickness_mm=hits[-1]-hits[0]))
    report=dict(status='EXPORTED DIMENSIONS AGREE; NOT PHYSICAL QUALIFICATION',blind_pilots=rows,
        bar_dimensions=samples,screw_seats=seats,source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*paths.values(),source,Path(__file__)]},release_ready=False)
    (H/'stl-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(status=report['status'],blind_pilots=len(rows),bar_samples=len(samples),screw_seats=len(seats))),flush=True)


if __name__=='__main__':main()
