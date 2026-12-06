"""Cross-check selected mesh path poses against original STEP BRep solids."""
from pathlib import Path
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
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, transform, box, overlap, volume
from register_sh_pair import intersection_parts
from refine_component_obstacles import tapered_body


def main():
    report_path=HERE/'connector-path-review.json'
    report=json.loads(report_path.read_text())
    assert all(sha(ROOT/p)==h for p,h in report['source_sha256'].items())
    ph=json.loads((HERE/'ph-pair-review.json').read_text())
    sh=json.loads((HERE/'sh-pair-review.json').read_text())
    assert all(sha(PRIVATE/p)==h for p,h in ph['source_hashes'].items())
    assert sha(PRIVATE/'SM02B-SRSS-TB.STEP')==sh['header_source_sha256']
    assert sha(PRIVATE/'SHR-02V-S.STEP')==sh['housing_source_sha256']
    resistor_path=ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels/Resistor_SMD.3dshapes/R_0603_1608Metric.step'
    resistor=load(resistor_path)
    source_files=[PRIVATE/p for p in ['PHR-2.STEP','S2B-PH-SM4-TB.STEP','SHR-02V-S.STEP','SM02B-SRSS-TB.STEP']]
    source_files += [resistor_path,HERE/'refine_component_obstacles.py']
    source_hashes={str(p.relative_to(ROOT)):sha(p) for p in source_files}
    models={
      'PH':dict(header=transform(load(PRIVATE/'S2B-PH-SM4-TB.STEP'),ph['header_matrix']),
        plug=transform(load(PRIVATE/'PHR-2.STEP'),ph['housing_matrix']),
        regions=[box(42.04999,y-.25001,2.84999,3.90002,.50002,.50002) for y in [40.75,42.75]],
        obstacles={ref:transform(resistor,[[0,1,0,49.5],[-1,0,0,y],[0,0,1,0]]) for ref,y in [('R70',41.75),('R71',45.)]}),
      'SH':dict(header=transform(load(PRIVATE/'SM02B-SRSS-TB.STEP'),sh['header_matrix']),
        plug=transform(load(PRIVATE/'SHR-02V-S.STEP'),sh['housing_matrices']['B']),
        regions=[box(x-.10001,5.07499,1.64999,.20002,1.75002,.48002) for x in [30.5,31.5]],
        obstacles={'U4':tapered_body(1.6,2.9,.05,1.,.5,10.)})
    }
    checks=[]
    for case in report['results']:
        model=models[case['kind']]
        samples=case['samples']
        selected={0,len(samples)-1}
        if case['kind']=='PH' and case['path']['name']=='pitch_ramp_5deg':
            selected.add(48)  # The failed float32 intermediate-round-trip pose.
        fields=[lambda s:s['header_outside_contact_regions_mm3']]
        fields += [(lambda s,r=r:s['component_overlap_mm3'][r]) for r in model['obstacles']]
        for field in fields:
            selected.add(max(range(len(samples)),key=lambda i:field(samples[i])))
            positive=[i for i,s in enumerate(samples) if field(s)>1e-5]
            if positive: selected.add(positive[0])
        for i in sorted(selected):
            s=samples[i]
            moving=transform(model['plug'],s['matrix'][:3])
            common,_=intersection_parts(moving,model['header'])
            total=volume(common)
            external=common
            for region in model['regions']:
                op=BRepAlgoAPI_Cut(external,region);op.Build();assert op.IsDone()
                external=op.Shape()
            outside=max(0.,volume(external))
            expected={'header_total':s['header_total_mm3'],'header_external':s['header_outside_contact_regions_mm3'],
                      'substrate':s['substrate_overlap_mm3'],**s['component_overlap_mm3']}
            actual={'header_total':total,'header_external':outside,'substrate':overlap(moving,box(-10.,-20.,-1.2,100.,100.,1.2)),
                    **{r:overlap(moving,m) for r,m in model['obstacles'].items()}}
            for field,a in actual.items():
                delta=abs(a-expected[field])
                assert math.isfinite(a) and delta<.001,(case['kind'],case['path']['name'],s['travel_mm'],field,a,expected[field])
                if a>.001: assert expected[field]>.001
                checks.append(dict(kind=case['kind'],path=case['path']['name'],travel_mm=s['travel_mm'],
                    field=field,brep_mm3=a,mesh_mm3=expected[field],difference_mm3=delta))
        print(case['kind'],case['path']['name'],'poses',len(selected),'crosschecked',flush=True)
    assert all(sha(ROOT/p)==h for p,h in source_hashes.items())
    result=dict(status='BRep/mesh sample agreement; NOT ASSEMBLY RELEASE',
        comparisons=len(checks),poses=len({(r['kind'],r['path'],r['travel_mm']) for r in checks}),
        checks=checks,maximum_volume_difference_mm3=max(r['difference_mm3'] for r in checks),
        source_sha256={**source_hashes,str(report_path.relative_to(ROOT)):sha(report_path),
                       str(Path(__file__).relative_to(ROOT)):sha(Path(__file__))},release_ready=False)
    (HERE/'connector-path-verification.json').write_text(json.dumps(result,indent=2)+'\n')

    fig,axs=plt.subplots(2,2,figsize=(13,9.5))
    for row,kind in enumerate(['PH','SH']):
        prefix='JST-'+kind
        header=trimesh.load(PRIVATE/(prefix+'-header-registered.stl'),force='mesh')
        plug=trimesh.load(PRIVATE/(prefix+'-housing-registered'+('-B' if kind=='SH' else '')+'.stl'),force='mesh')
        body=trimesh.load(PRIVATE/('component-body-review/'+('R70-KiCad_nominal_reference.stl' if kind=='PH' else 'U4-nominal_drafted_body.stl')),force='mesh')
        section_axis=1 if kind=='PH' else 0
        plane=np.eye(3)[section_axis]
        origin=plane*(41.75 if kind=='PH' else 32.)
        axes=[k for k in range(3) if k!=section_axis]
        for col,path in enumerate(['straight','pitch_ramp_2deg' if kind=='PH' else 'pitch_ramp_10deg']):
            ax=axs[row,col]
            case=next(c for c in report['results'] if c['kind']==kind and c['path']['name']==path)
            s=next(s for s in case['samples'] if abs(s['travel_mm']-1.)<1e-8)
            moving=plug.copy();moving.apply_transform(s['matrix'])
            for label,m,color in [('Fixed header',header,'#336a9f'),('Moving plug',moving,'#d48b13'),('Component model',body,'#8e396d')]:
                lines=trimesh.intersections.mesh_plane(m,plane,origin)
                ax.add_collection(LineCollection(lines[:,:,axes],colors=color,linewidths=1.6,label=label))
            ax.axhline(0,color='#2f5c4a',linewidth=2)
            ax.set_aspect('equal');ax.grid(alpha=.12)
            ax.set_title(('J1 battery' if kind=='PH' else 'J2 temperature sensor')+' — '+('straight' if col==0 else ('2°' if kind=='PH' else '10°')+' trial pitch'),loc='left',weight='bold',fontsize=12)
            ax.set_xlim((38.,51.) if kind=='PH' else (3.,14.5))
            ax.set_ylim(-.2,5.8 if kind=='PH' else 4.1)
            ax.set_xlabel('Board '+('X' if kind=='PH' else 'Y')+' (mm)');ax.set_ylabel('Height above PCB (mm)')
            if row==0 and col==0:ax.legend(loc='upper right',fontsize=8)
    fig.suptitle('Lifting or tilting the plug also encounters the fixed header',fontsize=15,weight='bold',y=.98)
    fig.text(.5,.04,'All four views: 1.0 mm withdrawal. Actual intact JST source geometry.\n'
             'R70 is a library reference; U4 body height/draft are assumed. Trial motion is not an approved assembly method.',ha='center',fontsize=10)
    fig.tight_layout(rect=[.02,.10,.99,.94],h_pad=3,w_pad=2)
    fig.savefig(PRIVATE/'path-review/connector-path-sections.png',dpi=160)
    plt.close(fig)
    print(json.dumps({k:result[k] for k in ['status','comparisons','poses','maximum_volume_difference_mm3']}),flush=True)


if __name__=='__main__':main()
