"""Verify source preservation, registration, spacing and final render artifacts."""
from pathlib import Path
import hashlib,json
from PIL import Image

HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest=json.loads((HERE/'render-manifest.json').read_text())
board=json.loads((HERE/'board-model-audit.json').read_text())
studio=json.loads((HERE/'studio-scene-audit.json').read_text())
registration=json.loads((HERE/'model-registration.json').read_text())
details=json.loads((HERE/'detail-models-provenance.json').read_text())
checks={
 'source_board_unchanged':sha(ROOT/manifest['source_board'])==manifest['source_board_sha256'],
 'source_stls_unchanged':all(sha(ROOT/r['path'])==r['sha256'] for r in manifest['inputs']),
 'manufacturer_drawings_unchanged':all(sha(ROOT/r['path'])==r['sha256'] for r in details['source_documents']),
 'native_placements_and_pad_nets_unchanged':board['placements_and_pad_nets_unchanged'],
 'U1_and_J4_model_registration':all(r['max_pad_position_error_mm']==0 for r in registration['registration_checks']),
 'all_three_native_mounting_holes_open':len(manifest['mounting_holes_open'])==3 and all(r['covering_triangles']==0 for r in manifest['mounting_holes_open']),
 'five_aligned_layers':len(studio['layer_layout'])==5 and studio['body_centreline_max_error']<1e-4,
 'equal_visible_gaps':all(abs(g-.95)<1e-4 for g in studio['equal_projected_gaps']),
 'keys_installed':studio['presentation']['keys_installed_in_front_shell'],
 'no_floor_shadow':not studio['presentation']['floor_shadow_visible'],
 'native_mesh_triangle_counts_preserved':all(r['source_triangles']==r['render_triangles'] for r in studio['mesh_counts'].values()),
 'full_resolution_render':studio['mode']=='final'
}
image_path=HERE/'jlc-pager-cad-studio.png'
with Image.open(image_path) as im:
 im.verify()
with Image.open(image_path) as im:
 checks['image_dimensions']=im.size==(2100,3220)
checks['image_newer_than_scene_audit']=image_path.stat().st_mtime>=(HERE/'studio-scene-audit.json').stat().st_mtime
assert all(checks.values()),checks
report={'status':'passed','scope':'Rendering and CAD source preservation only; no physical-fit or functional-hardware validation.',
 'checks':checks,'source_board_sha256':manifest['source_board_sha256'],
 'native_footprints':board['footprint_count'],'component_body_models':manifest['component_body_models'],
 'missing_body_models':manifest['missing_body_models']+['M1'],
 'detail_model_limits':details['reconstruction_limits'],
 'artifacts':{n:{'sha256':sha(HERE/n),'bytes':(HERE/n).stat().st_size} for n in ['jlc-pager-cad-studio.png','studio-final.png','jlc-pager-studio.blend']}}
(HERE/'final-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':'passed','checks':len(checks),'image':str(image_path)}))
