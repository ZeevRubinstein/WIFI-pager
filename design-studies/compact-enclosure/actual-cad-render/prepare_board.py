"""Read the source board; attach existing exact-part models only in a render copy.

Run with verify/with_tools.py pcb-python. Never saves the engineering source.
"""
import hashlib, json, sys
from pathlib import Path
import pcbnew

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT/'design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb'
MODELS = ROOT/'.tools/eda/KiCad/KiCad.app/Contents/SharedSupport/3dmodels'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
b = pcbnew.LoadBoard(str(SOURCE))
source_hash = sha(SOURCE)
offset = [float(v) for v in sys.argv[1:4]] if len(sys.argv)>1 else [0.,0.,0.]
added = {
 'U1': {'path': str(HERE/'models/ESP32-S3-WROOM-1U.STEP'), 'offset': offset,
        'source': 'https://www.espressif.com/sites/default/files/3dmodel/ESP32-S3-WROOM-1U%203D%20Model.STEP'},
 'J4': {'path': str(MODELS/'Connector_FFC-FPC.3dshapes/Hirose_FH12-50S-0.5SH_1x50-1MP_P0.50mm_Horizontal.step'), 'offset':[0,0,0],
        'source': 'Installed KiCad exact Hirose FH12-50S-0.5SH model; numbered pad coordinates match standard footprint'},
}
mm = pcbnew.ToMM
def snapshot(board):
 return sorted((f.GetReference(), f.GetPosition().x, f.GetPosition().y, f.GetOrientationDegrees(),
   sorted((p.GetNumber(),p.GetPosition().x,p.GetPosition().y,p.GetNetname(),p.GetSize().x,p.GetSize().y) for p in f.Pads())) for f in board.GetFootprints())
before=snapshot(b)
rows=[]
for f in b.GetFootprints():
 ref=f.GetReference()
 if ref in added:
  assert len(list(f.Models()))==0
  m=pcbnew.FP_3DMODEL();m.m_Filename=added[ref]['path']
  m.m_Offset.x,m.m_Offset.y,m.m_Offset.z=added[ref]['offset']
  f.Add3DModel(m)
 ms=[]
 for m in f.Models():
  path=Path(str(m.m_Filename).replace('${KICAD9_3DMODEL_DIR}',str(MODELS)))
  ms.append({'path':str(path),'exists':path.is_file(),'sha256':sha(path) if path.is_file() else None})
 lines=[]
 for g in f.GraphicalItems():
  if g.GetLayer()==pcbnew.F_Fab and isinstance(g,pcbnew.PCB_SHAPE) and g.GetShape()==pcbnew.SHAPE_T_SEGMENT:
   lines.append([[mm(g.GetStart().x),mm(g.GetStart().y)],[mm(g.GetEnd().x),mm(g.GetEnd().y)]])
 rows.append({'ref':ref,'value':f.GetValue(),'footprint':str(f.GetFPID().GetLibItemName()),
    'at':[mm(f.GetPosition().x),mm(f.GetPosition().y),f.GetOrientationDegrees()],
    'dnp':f.IsDNP(),'models':ms,'fab_lines':lines,
    'pads':[{'number':p.GetNumber(),'xy':[mm(p.GetPosition().x),mm(p.GetPosition().y)]} for p in f.Pads()]})
out=HERE/'Pager-Compact-JLC-render-only.kicad_pcb'
pcbnew.SaveBoard(str(out),b)
again=pcbnew.LoadBoard(str(out))
assert snapshot(again)==before
assert sha(SOURCE)==source_hash
assembly=[r for r in rows if not r['dnp'] and not r['ref'].startswith(('TP','H'))]
missing=[r['ref'] for r in assembly if not r['models'] or not all(m['exists'] for m in r['models'])]
report={'source':str(SOURCE.relative_to(ROOT)),'source_sha256':source_hash,
 'render_copy':out.name,'engineering_source_unchanged':True,'placements_and_pad_nets_unchanged':True,
 'pcb_nominal_thickness_mm':mm(b.GetDesignSettings().GetBoardThickness()),
 'added_render_models':added,'footprints':rows,'footprint_count':len(rows),'assembly_components':len(assembly),
 'missing_body_models':missing,'existing_native_model_count':sum(bool(r['models']) and all(m['exists'] for m in r['models']) for r in assembly)-2,
 'note':'KiCad library package bodies are library CAD, not validated manufacturer tolerances. Missing bodies are left absent; native footprints remain.'}
(HERE/'board-model-audit.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ['footprint_count','assembly_components','existing_native_model_count','missing_body_models','source_sha256']}))
