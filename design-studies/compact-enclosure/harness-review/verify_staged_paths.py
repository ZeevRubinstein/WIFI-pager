"""Check staged-path failure witnesses against original STEP solids."""
from pathlib import Path
import json
import math
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, transform, box, overlap, volume
from register_sh_pair import intersection_parts
from refine_component_obstacles import tapered_body


def main():
    out=HERE/'staged-path-review'
    report_path=out/'results.json'
    report=json.loads(report_path.read_text())
    assert all(sha(ROOT/p)==h for p,h in report['source_sha256'].items())
    ph=json.loads((HERE/'ph-pair-review.json').read_text())
    sh=json.loads((HERE/'sh-pair-review.json').read_text())
    assert all(sha(PRIVATE/p)==h for p,h in ph['source_hashes'].items())
    assert sha(PRIVATE/'SM02B-SRSS-TB.STEP')==sh['header_source_sha256']
    assert sha(PRIVATE/'SHR-02V-S.STEP')==sh['housing_source_sha256']
    resistor_path=ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels/Resistor_SMD.3dshapes/R_0603_1608Metric.step'
    resistor=load(resistor_path)
    inputs=[PRIVATE/p for p in ['PHR-2.STEP','S2B-PH-SM4-TB.STEP','SHR-02V-S.STEP','SM02B-SRSS-TB.STEP']]
    inputs += [resistor_path,HERE/'refine_component_obstacles.py',Path(__file__),report_path]
    hashes={str(p.relative_to(ROOT)):sha(p) for p in inputs}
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
    checks=[]; poses=[]
    for case in report['results']:
        kind=case['kind']; model=models[kind]; selected={}
        def add(row,why):
            key=tuple(round(x,12) for line in row['matrix'] for x in line)
            if key not in selected: selected[key]=(row,why)
        ctrl=case['straight_control']
        index=next(i for i,r in enumerate(ctrl) if r['blocked_by'])
        for i in {0,index-1,index,len(ctrl)-1}: add(ctrl[i], 'straight control')
        delays=sorted({t['delay_mm'] for t in case['trials']})
        for t in case['trials']:
            if t['delay_mm'] not in (delays[0],delays[-1]): continue
            if t['target_pitch_deg'] not in (1.,30.): continue
            if t['ramp_mm'] not in (.25,1.): continue
            add(t['last_clear'],'last clear before staged failure')
            add(t['first_blocked'],'staged failure witness')
        for s,why in selected.values():
            moving=transform(model['plug'],s['matrix'][:3])
            common,_=intersection_parts(moving,model['header'])
            outside=common
            for region in model['regions']:
                op=BRepAlgoAPI_Cut(outside,region);op.Build();assert op.IsDone()
                outside=op.Shape()
            actual={'header_total':volume(common),'header_external':max(0.,volume(outside)),
                    'substrate':overlap(moving,box(-10.,-20.,-1.2,100.,100.,1.2)),
                    **{r:overlap(moving,m) for r,m in model['obstacles'].items()}}
            expected={'header_total':s['header_total_mm3'],'header_external':s['header_external_mm3'],
                      'substrate':s['substrate_mm3'],**s['component_mm3']}
            for field,a in actual.items():
                delta=abs(a-expected[field])
                assert math.isfinite(a) and delta<2e-5,(kind,why,field,a,expected[field])
                checks.append(dict(kind=kind,why=why,travel_mm=s['travel_mm'],pitch_deg=s['pitch_deg'],
                                   field=field,brep_mm3=a,mesh_mm3=expected[field],difference_mm3=delta))
            blocked=(["header"] if actual['header_external']>1e-5 else [])
            blocked+=(["PCB"] if actual['substrate']>1e-5 else [])
            blocked += [r for r in model['obstacles'] if actual[r]>1e-5]
            assert blocked==s['blocked_by'],(kind,why,blocked,s['blocked_by'])
            poses.append(dict(kind=kind,why=why,matrix=s['matrix'],blocked_by=blocked))
        print(json.dumps(dict(kind=kind,selected_poses=len(selected),comparisons=len(checks))),flush=True)
    assert all(sha(ROOT/p)==h for p,h in {**hashes,**report['source_sha256']}.items())
    result=dict(status='Selected mesh/STEP failure witnesses agree; NOT ASSEMBLY RELEASE',
                poses=poses,comparisons=checks,pose_count=len(poses),comparison_count=len(checks),
                maximum_volume_difference_mm3=max(c['difference_mm3'] for c in checks),
                source_sha256={**report['source_sha256'],**hashes},release_ready=False)
    (out/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['status','pose_count','comparison_count','maximum_volume_difference_mm3']}),flush=True)


if __name__=='__main__': main()
