"""Independent mesh-kernel cross-check and actual geometry section drawing."""
from pathlib import Path
import hashlib
import json
import math
import os
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).parent/'.matplotlib'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
P=HERE/'private-jst-cad/component-body-review'


def load(path):
    m=trimesh.load(path,force='mesh')
    assert m.is_watertight and m.is_winding_consistent and m.volume>0
    return m


def main():
    record=json.loads((HERE/'component-body-review.json').read_text())
    assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==s for p,s in record['source_sha256'].items())
    ph,sh=load(P/'PH-plug.stl'),load(P/'SH-plug.stl')
    checks=[]
    for case in record['cases']:
        plug=sh if case['ref']=='U4' else ph
        axis=1 if case['ref']=='U4' else 0
        body=load(ROOT/case['obstacle_mesh'])
        assert abs(body.volume-case['obstacle_volume_mm3'])<.001
        assert np.allclose(body.bounds,np.array(case['obstacle_bounds_mm']).reshape(2,3),atol=2e-5)
        times={0.,case['samples'][-1]['travel_mm'],case['greatest_overlap_sample']['travel_mm']}
        if case['first_coarse_hit_mm'] is not None:
            times|={case['first_coarse_hit_mm'],max(0.,case['first_coarse_hit_mm']-.05)}
        for t in sorted(times):
            m=plug.copy();delta=[0.,0.,case['entire_plug_pair_lift_mm']];delta[axis]=t;m.apply_translation(delta)
            common=trimesh.boolean.intersection([m,body],engine='manifold')
            v=float(common.volume);assert math.isfinite(v)
            expected=min(case['samples'],key=lambda s:abs(s['travel_mm']-t))['overlap_mm3']
            difference=abs(v-expected)
            assert difference<.0003,(case['ref'],case['model'],t,v,expected)
            if expected>.001:assert v>.001
            if expected==0.:assert abs(v)<1e-6
            checks.append(dict(ref=case['ref'],model=case['model'],lift_mm=delta[2],travel_mm=t,
                               occ_volume_mm3=expected,manifold_volume_mm3=v,difference_mm3=difference))
    # Deliberately separated component control is a check of the calculation,
    # never a proposed moved component or new board layout.
    displaced=load(P/'U4-nominal_drafted_body.stl');displaced.apply_translation([10.,0.,0.])
    moving=sh.copy();moving.apply_translation([0.,1.5,0.])
    assert abs(trimesh.boolean.intersection([moving,displaced],engine='manifold').volume)<1e-8

    def draw(ax,plug,body,axis,section,travel,travelaxis,title):
        q=plug.copy();delta=[0.,0.,0.];delta[travelaxis]=travel;q.apply_translation(delta)
        normal=np.eye(3)[axis];origin=normal*section
        axes=[j for j in range(3) if j!=axis]
        for name,m,color in [('Actual JST plug',q,'#d48b13'),('Component reference',body,'#8e396d')]:
            lines=trimesh.intersections.mesh_plane(m,normal,origin)[:,:,axes]
            ax.add_collection(LineCollection(lines,colors=color,linewidths=1.7,label=name))
        ax.axhline(0,color='#2f5c4a',linewidth=2)
        ax.set_title(title,fontsize=12,weight='bold',loc='left',pad=12)
        ax.set_aspect('equal');ax.grid(alpha=.15)
        ax.set_ylabel('Height above PCB (mm)')
    fig,axs=plt.subplots(2,2,figsize=(13,10))
    r70=load(P/'R70-KiCad_nominal_reference.stl')
    body=load(P/'U4-nominal_drafted_body.stl')
    for ax,t in zip(axs[0],[0.,1.5]):
        draw(ax,ph,r70,1,41.75,t,0,'Battery plug: '+('seated' if t==0 else '1.5 mm withdrawn'))
        ax.set_xlim(41.5,51.2);ax.set_ylim(-.2,5.1);ax.set_xlabel('Board X (mm)')
        ax.text(.02,.94,'0603 nominal library shape; not Uniohm CAD',transform=ax.transAxes,va='top',fontsize=9,
                bbox=dict(facecolor='white',edgecolor='none',alpha=.92,pad=2))
    for ax,t in zip(axs[1],[0.,1.5]):
        draw(ax,sh,body,0,32.,t,1,'Sensor plug: '+('seated' if t==0 else '1.5 mm withdrawn'))
        ax.set_xlim(4.8,14.2);ax.set_ylim(-.2,3.35);ax.set_xlabel('Board Y (mm)')
        ax.text(.02,.94,'U4 tapered-body model; height/draft assumed',transform=ax.transAxes,va='top',fontsize=9,
                bbox=dict(facecolor='white',edgecolor='none',alpha=.92,pad=2))
    fig.suptitle('Connector interference persists with nominal and tapered component models',fontsize=15,weight='bold',y=.985)
    fig.text(.5,.025,'Orange: intact downloaded JST geometry. Purple: explicitly identified component models.\n'
             'No PCB movement or changed plug geometry. These sections are not a physical assembly qualification.',ha='center',fontsize=10)
    fig.tight_layout(rect=[.02,.095,.99,.94],h_pad=4.,w_pad=2.5)
    fig.savefig(P/'component-body-sections.png',dpi=160)
    plt.close(fig)
    report=dict(status='NUMERICAL CROSS-CHECK PASS; NOT ASSEMBLY RELEASE',
                checked_samples=len(checks),cases=len(record['cases']),checks=checks,
                maximum_volume_difference_mm3=max(c['difference_mm3'] for c in checks),
                kernel_comparison='OpenCascade BRep vs Manifold triangulated STL',
                displaced_component_fault_control='10 mm offset control is clear; no PCB file modified',
                source_sha256={'component-body-review.json':hashlib.sha256((HERE/'component-body-review.json').read_bytes()).hexdigest(),
                               'verify_component_bodies.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},release_ready=False)
    (HERE/'component-body-verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','checked_samples','cases','maximum_volume_difference_mm3']}),flush=True)


if __name__=='__main__':main()
