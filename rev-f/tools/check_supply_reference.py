from pathlib import Path
import sys,json,hashlib
sys.path.insert(0,'rev-f/tools')
import pcbnew as pcb
from check_routes import physical_graph,uid
r=Path.cwd()
for vendor in ['jlc','pcbway']:
 before=pcb.LoadBoard(str(r/f'rev-f/electronics/Pager-F-components-{vendor}-candidate.kicad_pcb'))
 after=pcb.LoadBoard(str(r/f'rev-f/electronics/Pager-F-supply-{vendor}-candidate.kicad_pcb'))
 def plane(board):
  zones=[]
  for z in board.Zones():
   if z.GetIsRuleArea():continue
   poly=z.GetFilledPolysList(pcb.In1_Cu)
   ring=lambda line:[(line.CPoint(i).x,line.CPoint(i).y) for i in range(line.PointCount())]
   zones.append([{'outer':ring(poly.Outline(i)),'holes':[ring(poly.Hole(i,j)) for j in range(poly.HoleCount(i))]} for i in range(poly.OutlineCount())])
  return zones
 assert plane(before)==plane(after),'Ground reference geometry changed'
 items,graph,_=physical_graph(after)
 report=json.loads((r/f'rev-f/electronics/routing-work/current-supply/{vendor}/check.json').read_text())
 rows=[]
 xy=lambda p:[pcb.ToMM(p.x),pcb.ToMM(p.y)]
 for row in report['flagged_long_narrow_segments']:
  t=items[row['uuid']]
  rows.append(dict(row,start=xy(t.GetStart()),end=xy(t.GetEnd()),locked=t.IsLocked(),neighbours=[{'uuid':k,'type':items[k].Type(),'position':xy(items[k].GetPosition())} for k in graph[row['uuid']]]))
 d={'vendor':vendor,'ground_fill_exact_geometry_unchanged':True,'flagged_segments':rows,'board_sha256':hashlib.sha256((r/f'rev-f/electronics/Pager-F-supply-{vendor}-candidate.kicad_pcb').read_bytes()).hexdigest(),'scope':'Filled In1 copper polygon parity; no RF/EMI assertion.'}
 (r/f'rev-f/electronics/routing-work/current-supply/{vendor}/geometry-review.json').write_text(json.dumps(d,indent=2)+'\n')
 print(json.dumps(d))
