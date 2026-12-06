"""Cross-check R2 key poses from exported meshes and draw actual sections.

This uses the same Manifold kernel through trimesh, with independent input
meshes and NumPy transforms. It is not an independent physics engine.
"""
from pathlib import Path
import hashlib
import json
import math
import os
import numpy as np
import trimesh

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'assembly-r2'
ROOT=HERE.parents[2]
os.environ.setdefault('MPLCONFIGDIR',str(HERE/'.matplotlib'))
os.environ.setdefault('XDG_CACHE_HOME',str(HERE/'.cache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Patch

report=json.loads((HERE/'key-motion-review.json').read_text())
checks=[]
inputs={}


def readmesh(relative):
    path=BASE/relative
    inputs[str(path.relative_to(ROOT))]=hashlib.sha256(path.read_bytes()).hexdigest()
    m=trimesh.load(path,force='mesh')
    assert m.is_watertight and m.is_winding_consistent
    return m


def transform(m, x, y, row, factor=1.):
    q=m.copy()
    mat=trimesh.transformations.rotation_matrix(math.radians(row['tilt_x_deg']*factor),[1,0,0],point=[x,y,8])
    mat[:3,3]+=[0,row['shift_y_mm']*factor,row['stroke_mm']*factor]
    q.apply_transform(mat)
    return q


def common_volume(a,b):
    result=trimesh.boolean.intersection([a,b],engine='manifold')
    value=float(result.volume) if not result.is_empty else 0.
    if not math.isfinite(value):
        raise RuntimeError('Nonfinite intersection volume')
    return max(0,value)


front=readmesh('stl/front-shell-assembly.stl')
frame=readmesh('stl/retaining-frame-assembly.stl')
illustration=None
for result in report['keys']:
    i=result['key'];x=14*i;y=50.7
    pieces=[readmesh('stl/key-%d-assembly.stl'%i),
            readmesh('inspection/key-wear-pad-%d.stl'%i),
            readmesh('inspection/key-pad-film-%d.stl'%i)]
    moving=trimesh.util.concatenate(pieces)
    stop=readmesh('inspection/stop-screw-%d.stl'%i)
    row=result['greatest_free_stop_pose']
    q=transform(moving,x,y,row)
    checks.append(dict(check=f'Key {i} exported deepest tip',passed=bool(abs(q.bounds[1,2]-row['deepest_tip_z_mm'])<1e-5),
                       measured_z_mm=float(q.bounds[1,2]),expected_z_mm=row['deepest_tip_z_mm']))
    overlaps=[]
    for fraction in np.linspace(0.,1.,17):
        pose=transform(moving,x,y,row,float(fraction))
        overlaps.append(dict(fraction=float(fraction),front=common_volume(pose,front),
                             frame=common_volume(pose,frame),stop=common_volume(pose,stop)))
    max_overlap=max(v for r in overlaps for k,v in r.items() if k!='fraction')
    checks.append(dict(check=f'Key {i} exported sampled approach',passed=max_overlap<2e-6,
                       max_overlap_mm3=max_overlap,samples=overlaps))
    beyond=q.copy();beyond.apply_translation([0,0,.02])
    negative=common_volume(beyond,stop)
    checks.append(dict(check=f'Key {i} detects motion beyond stop',passed=negative>1e-4,mm3=negative))
    if i==2: illustration=(moving,stop,result)

assert all(report['source_sha256'].get(name)==digest for name,digest in inputs.items()), 'R2 mesh changed since source review'
verification=dict(scope='Exported STL/independent transform cross-check using same Manifold kernel; no physical qualification',
                  passed=sum(c['passed'] for c in checks),total=len(checks),checks=checks,inputs_sha256=inputs,
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  review_sha256=hashlib.sha256((HERE/'key-motion-review.json').read_bytes()).hexdigest())
(HERE/'key-stl-check.json').write_text(json.dumps(verification,indent=2)+'\n')
assert verification['passed']==verification['total'],checks

moving,stop,result=illustration
fig,axs=plt.subplots(1,2,figsize=(11.8,7.3),dpi=180)
fig.patch.set_facecolor('white')
colors={'front':'#6f7b89','frame':'#a5aeb8','key':'#076c8d','stop':'#bc631f'}


def section(ax,m,color,lw=1.2):
    lines=trimesh.intersections.mesh_plane(m,[1,0,0],[28,0,0])
    if len(lines):ax.add_collection(LineCollection(lines[:,:,[1,2]],colors=color,linewidths=lw))


for ax,row,title in zip(axs,[result['upright'],result['greatest_free_stop_pose']],
                        ['Straight press at the stop','Tilted press at the same stop']):
    posed=transform(moving,28,50.7,row)
    for shape,col in [(front,colors['front']),(frame,colors['frame']),(posed,colors['key']),(stop,colors['stop'])]:
        section(ax,shape,col,1.25)
    ax.axhline(10.2,color='#b03845',linestyle='--',linewidth=1.0)
    ax.set(xlim=(46.5,58),ylim=(11.3,-1.2),aspect='equal',xlabel='Case Y (mm)',ylabel='Case Z (mm; press downward)')
    ax.grid(alpha=.12)
    ax.set_title(title,fontsize=12,pad=12,fontweight='bold')
    ax.text(47.,-.65,f"Tilt {row['tilt_x_deg']:.0f}°  |  travel {row['stroke_mm']:.3f} mm",fontsize=10,
            bbox=dict(facecolor='white',edgecolor='none',pad=3))
    ax.annotate(f"Tip Z {posed.bounds[1,2]:.3f} mm",xy=(50.7,posed.bounds[1,2]),xytext=(53.8,10.8),
                fontsize=9,arrowprops=dict(arrowstyle='->',color='#076c8d'),color='#076c8d')
axs[1].text(47.,9.0,'Extra tip travel\n0.149 mm',color='#b03845',fontweight='bold',fontsize=11)
fig.suptitle('R2 key stop allows extra switch travel when the key tilts',fontsize=16,fontweight='bold',y=.975)
fig.text(.5,.918,'Actual exported parts, section through Key 2. The same result occurs on all four keys.',ha='center',fontsize=10)
fig.legend(handles=[Patch(facecolor=colors[k],label=l) for k,l in [('front','Front shell'),('frame','Retaining frame'),('key','Key and wear pad'),('stop','M2 stop screw')]],
           loc='lower center',bbox_to_anchor=(.5,.065),ncol=4,frameon=False,fontsize=10)
fig.text(.5,.035,'Dashed line: straight-press tip reference. Switch compliance, friction and loads are not modeled.',ha='center',fontsize=9,color='#414b58')
fig.subplots_adjust(left=.07,right=.98,top=.86,bottom=.18,wspace=.24)
fig.savefig(HERE/'key-stop-sections.png',facecolor='white')
print(json.dumps(dict(passed=verification['passed'],total=verification['total'],image='key-stop-sections.png')))
