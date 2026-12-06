#!/usr/bin/env python3
"""Read both authoritative boards without saving or modifying them."""
import hashlib,json
from pathlib import Path
import pcbnew as pcb
H=Path(__file__).resolve().parent;R=H.parents[2]
old=json.loads((R/'design-studies/compact-radio/placement-export.json').read_text())
ref={x['ref']:x for x in old['entries']}
boards={};changes={}
for vendor in ['jlc','pcbway']:
 path=R/'design-studies/compact-radio/electronics'/f'Pager-Compact-direct-{vendor}.kicad_pcb'
 digest=hashlib.sha256(path.read_bytes()).hexdigest();board=pcb.LoadBoard(str(path));entries=[]
 for f in board.GetFootprints():
  f.BuildCourtyardCaches();cy=f.GetCourtyard(pcb.F_CrtYd)
  bb=cy.BBox() if cy.OutlineCount() else f.GetBoundingBox(False,False)
  p=f.GetPosition();at=[pcb.ToMM(p.x),pcb.ToMM(p.y),f.GetOrientationDegrees()]
  entries.append({'ref':f.GetReference(),'value':f.GetValue(),'at':at,'flipped':f.IsFlipped(),
   'courtyard_bbox':[pcb.ToMM(bb.GetX()),pcb.ToMM(bb.GetY()),pcb.ToMM(bb.GetRight()),pcb.ToMM(bb.GetBottom())],
   'pads':[{'number':a.GetNumber(),'xy':[pcb.ToMM(a.GetPosition().x),pcb.ToMM(a.GetPosition().y)],'drill_mm':[pcb.ToMM(a.GetDrillSize().x),pcb.ToMM(a.GetDrillSize().y)]} for a in f.Pads()]})
  assert not f.IsFlipped(),f.GetReference()
 edges=sorted([[d.GetStart().x,d.GetStart().y,d.GetEnd().x,d.GetEnd().y] for d in board.GetDrawings() if d.GetLayer()==pcb.Edge_Cuts])
 boards[vendor]={'path':str(path.relative_to(R)),'sha256':digest,'entries':entries,'outline_nm':edges}
 changes[vendor]=[e['ref'] for e in entries if e['at']!=ref[e['ref']]['at'] or e['courtyard_bbox']!=ref[e['ref']]['courtyard_bbox']]
 assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
assert boards['jlc']['outline_nm']==boards['pcbway']['outline_nm']
for refname in ['K1','K2','K3','K4','H1','H2','H3','J3']:
 a=[e for e in boards['jlc']['entries'] if e['ref']==refname][0]
 z=[e for e in boards['pcbway']['entries'] if e['ref']==refname][0]
 assert a['at']==z['at'] and a['pads']==z['pads'],refname
report={'status':'native_boards_read_only','boards':boards,'changes_from_old_placement':changes}
(H/'native-pcb-envelopes.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'footprints':{k:len(v['entries']) for k,v in boards.items()},'changes_from_old_placement':changes},indent=2))
