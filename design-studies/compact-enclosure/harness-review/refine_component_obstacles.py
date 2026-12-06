"""Distinguish maximum-envelope warnings from nominal/core-shape collisions.

Actual, unmodified JST plug solids are used. KiCad library parts are explicitly
reference shapes, NOT exact Uniohm or TI models. Drawing-derived body cases keep
their assumptions visible. Nothing in this study qualifies the assembly.
"""
from pathlib import Path
import hashlib
import json
import math
from datetime import datetime, timezone
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.gp import gp_Pnt
from inspect_sh_model import HERE, ROOT, PRIVATE, sha, load, bounds, volume, transform, box, overlap

OUT = PRIVATE/'component-body-review'


def save(shape, name):
    BRepMesh_IncrementalMesh(shape, .005, False, .05, True)
    writer = StlAPI_Writer(); writer.ASCIIMode = False
    path = OUT/(name+'.stl')
    assert writer.Write(shape, str(path))
    return str(path.relative_to(ROOT))


def tapered_body(width, length, bottom, top, waist, draft_deg):
    """Assumed double-drafted moulded body, dimensions explicitly reported."""
    loft = BRepOffsetAPI_ThruSections(True, True, 1e-7)
    for h in [bottom, waist, top]:
        inset = abs(h-waist)*math.tan(math.radians(draft_deg))
        a, b = width/2-inset, length/2-inset
        assert a > 0 and b > 0
        wire = BRepBuilderAPI_MakePolygon()
        for x,y in [(-a,-b),(a,-b),(a,b),(-a,b)]:
            wire.Add(gp_Pnt(32+x,12+y,h))
        wire.Close(); loft.AddWire(wire.Wire())
    loft.Build(); assert loft.IsDone()
    result = loft.Shape(); assert BRepCheck_Analyzer(result).IsValid()
    return result


def main():
    OUT.mkdir(exist_ok=True)
    native = json.loads((HERE/'native-connectors.json').read_text())
    ph_info = json.loads((HERE/'ph-pair-review.json').read_text())
    sh_info = json.loads((HERE/'sh-pair-review.json').read_text())
    lib = ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels'
    resistor_file = lib/'Resistor_SMD.3dshapes/R_0603_1608Metric.step'
    sot_file = lib/'Package_TO_SOT_SMD.3dshapes/TSOT-23-8.step'
    inputs = [HERE/'native-connectors.json', HERE/'ph-pair-review.json', HERE/'sh-pair-review.json',
              PRIVATE/'PHR-2.STEP',PRIVATE/'SHR-02V-S.STEP',resistor_file,sot_file,
              HERE/'sources/uniohm-0603-C22775.pdf',ROOT/'references/shortlist/TLV7042.pdf',
              ROOT/'design-studies/compact-radio/quotes/2026-12-04-direct/quote-data.json']
    for vendor, record in native['boards'].items():
        path = ROOT/record['path']; assert sha(path)==record['sha256']; inputs.append(path)
    before = {str(p.relative_to(ROOT)):sha(p) for p in inputs}
    for ref in ['J1','J2','R70','R71','U4']:
        assert native['boards']['jlc']['connectors'][ref]==native['boards']['pcbway']['connectors'][ref]
    quote = json.loads(inputs[-3].read_text()) if False else json.loads((ROOT/'design-studies/compact-radio/quotes/2026-12-04-direct/quote-data.json').read_text())
    mpns = {r:p['mpn'] for p in quote['parts'] for r in p['designators']}
    assert mpns['U4']=='TLV7042DDFR' and mpns['R70']=='0603WAF1000T5E' and mpns['R71']=='0603WAF1003T5E'
    ph = transform(load(PRIVATE/'PHR-2.STEP'), ph_info['housing_matrix'])
    sh = transform(load(PRIVATE/'SHR-02V-S.STEP'), sh_info['housing_matrices']['B'])
    for name, shape in [('PH-plug',ph),('SH-plug',sh)]: save(shape,name)
    reference_r = load(resistor_file)
    assert all(abs(a-b)<1e-5 for a,b in zip(bounds(reference_r),[-.8,-.4,0,.8,.4,.45]))
    groups = []
    for ref,cy in [('R70',41.75),('R71',45.)]:
        models = []
        for label,length,width,height in [('minimum_box',1.5,.7,.35),('nominal_box',1.6,.8,.45),('maximum_box',1.7,.9,.55)]:
            shape=box(49.5-width/2,cy-length/2,0,width,length,height)
            models.append((label,shape,dict(length_mm=length,width_mm=width,height_mm=height,
                          scope='Drawing-based rectangular body, not detailed manufactured geometry.')))
        # This small rectangular witness is wholly inside an ideal minimum-size
        # flat chip body, away from end terminals and external corners. The source
        # drawing does not specify all coating/edge profiles, so retain that limit.
        models.append(('central_body_witness',box(49.3,cy-.25,.1,.4,.5,.25),
                       dict(scope='Conditional interior witness: assumes the flat central body shown in Uniohm drawing.')))
        models.append(('KiCad_nominal_reference',transform(reference_r,[[0,1,0,49.5],[-1,0,0,cy],[0,0,1,0]]),
                       dict(scope='Rounded/stepped KiCad library reference, not exact Uniohm manufacturer CAD.')))
        groups.append((ref,ph,0,models,5.))
    sot_ref=transform(load(sot_file),[[1,0,0,32],[0,1,0,12],[0,0,1,0]])
    u4=[]
    for label,w,l,b,t,waist,draft in [
        ('nominal_drafted_body',1.6,2.9,.05,1.,.5,10.),
        ('small_drafted_body',1.55,2.85,.1,.8,.45,15.),
        ('low_body_sensitivity',1.55,2.85,.1,.3,.2,15.)]:
        u4.append((label,tapered_body(w,l,b,t,waist,draft),
                   dict(width_mm=w,length_mm=l,bottom_mm=b,top_mm=t,waist_mm=waist,draft_deg=draft,
                        scope='Drawing-derived tapered body only. Body height and waist are explicit assumptions, not TI guarantees.')))
    # Inset core uses maximum 1.1 mm package height, maximum 15-degree draft,
    # minimum 1.55 x 2.85 body. It is deliberately inset beyond .8 x 2.0.
    core_w=1.55-2*1.1*math.tan(math.radians(15))
    core_l=2.85-2*1.1*math.tan(math.radians(15))
    assert core_w>.8 and core_l>2.
    u4.append(('conditional_body_core',box(31.6,11.,.1,.8,2.,.2),
               dict(core_width_bound_mm=core_w,core_length_bound_mm=core_l,
                    scope='Conditional conservative core: assumes body material spans H=0.1..0.3 mm; TI drawing does not specify minimum total body height.')))
    u4.append(('KiCad_TSOT_reference',sot_ref,
               dict(scope='KiCad TSOT-23-8 reference includes leads; NOT exact TI DDF0008A.')))
    groups.append(('U4',sh,1,u4,3.1))
    reports=[]
    for ref,plug,axis,models,travel_max in groups:
        for name,obstacle,details in models:
            mesh_path=save(obstacle,ref+'-'+name)
            for lift in [0.,.1]:
                samples=[]
                for k in range(round(travel_max/.05)+1):
                    travel=k*.05
                    shift=[0.,0.,lift];shift[axis]=travel
                    moved=transform(plug,[[1,0,0,shift[0]],[0,1,0,shift[1]],[0,0,1,shift[2]]])
                    v=overlap(moved,obstacle)
                    samples.append(dict(travel_mm=travel,overlap_mm3=v))
                hits=[s for s in samples if s['overlap_mm3']>1e-7]
                # Refine only an identified contact transition, retaining the
                # coarse sampling. No continuous-clearance claim follows.
                fine=[]
                if hits:
                    start=max(0.,hits[0]['travel_mm']-.05)
                    for k in range(11):
                        travel=start+k*.005
                        shift=[0.,0.,lift];shift[axis]=travel
                        moved=transform(plug,[[1,0,0,shift[0]],[0,1,0,shift[1]],[0,0,1,shift[2]]])
                        fine.append(dict(travel_mm=travel,overlap_mm3=overlap(moved,obstacle)))
                refined=[s for s in fine if s['overlap_mm3']>1e-7]
                row=dict(ref=ref,model=name,details=details,obstacle_mesh=mesh_path,
                         obstacle_volume_mm3=volume(obstacle),obstacle_bounds_mm=bounds(obstacle),
                         entire_plug_pair_lift_mm=lift,samples=samples,refined_first_contact=fine,
                         first_coarse_hit_mm=hits[0]['travel_mm'] if hits else None,
                         first_refined_hit_mm=refined[0]['travel_mm'] if refined else None,
                         maximum_overlap_mm3=max(s['overlap_mm3'] for s in samples),
                         greatest_overlap_sample=max(samples,key=lambda s:s['overlap_mm3']),
                         mated_overlap_mm3=samples[0]['overlap_mm3'])
                reports.append(row)
                print(json.dumps({k:row[k] for k in ['ref','model','entire_plug_pair_lift_mm','first_refined_hit_mm','maximum_overlap_mm3']}),flush=True)
    assert all(sha(ROOT/p)==d for p,d in before.items())
    report=dict(status='COMPONENT-SHAPE SENSITIVITY; NOT ASSEMBLY QUALIFICATION',
                checked_at_utc=datetime.now(timezone.utc).isoformat(),cases=reports,
                source_sha256=before,script_sha256=sha(Path(__file__)),
                pcb_files_unchanged=True,release_ready=False,
                limitations=['Actual intact JST connector solids; no source housing cut, scaled or hollowed.',
                             'Only straight mating motion; no alternate service path is established.',
                             'KiCad models are references, not exact TI/Uniohm CAD.',
                             'Tapered body assumptions and conditional core height are not minimum manufacturer guarantees.',
                             'Solder/placement/connector tolerance stack and physical assembly remain unqualified.',
                             'A numerical collision in a reference body is not proof of every real assembly colliding.',
                             'No PCB, production BOM/firmware, source R2 or vendor file changed.'])
    (HERE/'component-body-review.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
