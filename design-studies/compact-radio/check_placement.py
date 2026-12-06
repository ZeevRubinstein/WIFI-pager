#!/usr/bin/env python3
"""Check actual compact native PCB pads, DRC, critical distances and keepouts."""
import ast,hashlib,json,math,sys,xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as pcb
from outline import configuration
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];OUT=HERE/'electronics'


def overlap(a,b):return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]


def main():
    path=OUT/'Pager-Compact-placement.kicad_pcb';board=pcb.LoadBoard(str(path))
    fps={f.GetReference():f for f in board.GetFootprints()}
    source=pcb.LoadBoard(str(ROOT/'rev-f/electronics/Pager-F-supply-jlc-candidate.kicad_pcb'))
    assert set(fps)=={f.GetReference() for f in source.GetFootprints()}
    root=ET.parse(OUT/'integrated.net.xml').getroot();expected={}
    for net in root.findall('./nets/net'):
        for n in net.findall('node'):expected[n.get('ref'),n.get('pin')]=net.get('name')
    pads={};seen=set();bounds={};physical_pad_count=0
    for ref,fp in fps.items():
        fp.BuildCourtyardCaches();cy=fp.GetCourtyard(pcb.F_CrtYd)
        if cy.OutlineCount():
            b=cy.BBox();bounds[ref]=[pcb.ToMM(b.GetX()),pcb.ToMM(b.GetY()),pcb.ToMM(b.GetRight()),pcb.ToMM(b.GetBottom())]
        else:assert ref.startswith(('H','TP')),('Missing courtyard',ref)
        for p in fp.Pads():
            if not p.GetNumber():continue
            k=(ref,p.GetNumber());assert expected[k]==p.GetNetname(),('Physical net mismatch',k,p.GetNetname(),expected.get(k))
            pads.setdefault(k,[]).append((pcb.ToMM(p.GetPosition().x),pcb.ToMM(p.GetPosition().y),p.GetNetname()))
            seen.add(k);physical_pad_count+=1
    expected_on_board={k for k in expected if k[0] in fps};assert seen==expected_on_board
    script=ROOT/'rev-f/tools/check_placement.py'
    target_node=next(n for n in ast.walk(ast.parse(script.read_text())) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='targets' for t in n.targets))
    targets=ast.literal_eval(target_node.value);distances=[]
    for label,a,pa,b,pb,limit in targets:
        if a=='U1':pa={'3':'2','23':'13','24':'14'}[pa]
        one,two=pads[a,pa],pads[b,pb];assert {p[2] for p in one}=={p[2] for p in two}
        d=min(math.hypot(x-u,y-v) for x,y,_ in one for u,v,_ in two)
        distances.append({'purpose':label,'pins':[a+'.'+pa,b+'.'+pb],
                          'distance_mm':d,'placement_target_mm':limit,'within_target':d<=limit})
    findings=[]
    for ref,b in bounds.items():
        if overlap(b,configuration()['flex_reserved_xy_mm']):findings.append({'ref':ref,'problem':'reserved flex envelope'})
        for n in configuration()['top_edge_notches']:
            if overlap(b,[n['xmin'],2,n['xmax'],n['bottom']]):findings.append({'ref':ref,'problem':n['name']+' notch'})
        for hole in ['H1','H2','H3']:
            p=fps[hole].GetPosition();x,y=pcb.ToMM(p.x),pcb.ToMM(p.y)
            if overlap(b,[x-2.8,y-2.8,x+2.8,y+2.8]):findings.append({'ref':ref,'problem':hole+' post envelope'})
    assert not findings,findings
    project=json.loads(path.with_suffix('.kicad_pro').read_text())
    assert not project.get('board',{}).get('design_settings',{}).get('drc_exclusions')
    drc=json.loads((OUT/'placement-drc.json').read_text())
    assert Path(drc['source']).name==path.name
    assert not drc['violations'],drc['violations']
    assert not list(board.GetTracks()) and drc['unconnected_items'],'Placement must remain explicitly unrouted'
    assert all(d['within_target'] for d in distances),[d for d in distances if not d['within_target']]
    inputs=[Path(__file__),script,path,path.with_suffix('.kicad_pro'),path.with_suffix('.kicad_dru'),
            OUT/'integrated.net.xml',OUT/'placement-drc.json',HERE/'placement.json',HERE/'place.py',HERE/'pack.py',HERE/'outline.py',HERE/'mechanical-inputs.json']
    report={'status':'native_pad_parity_clearance_and_critical_placement_checks_pass_UNROUTED',
      'release_ready':False,'native_footprints':len(fps),'physical_copper_pads_checked':physical_pad_count,
      'unique_physical_pin_assignments_checked':len(seen),'native_DRC_violations':0,
      'unrouted_connections':len(drc['unconnected_items']),'tracks':0,'keepout_findings':findings,
      'direct_pin_distance_checks':distances,'case_front_mm':[70.5,56],
      'scope':'Native pad-net parity, 2D physical clearance and straight-line placement targets only. No routed connectivity, loop/return-path integrity, SI/PI, RF or assembled-height acceptance.',
      'input_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}}
    (HERE/'placement-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['input_hashes','direct_pin_distance_checks']},indent=2))

if __name__=='__main__':main()
