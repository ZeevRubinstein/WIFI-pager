"""Write explicit draft fabrication constraints without suppressing DRC findings."""
import json
from pathlib import Path

def write_rules(eda):
    eda=Path(eda);c=json.loads((eda/'fabrication.json').read_text())
    rules={
        'min_clearance':c['minimum_clearance_mm'], 'min_track_width':c['minimum_track_width_mm'],
        'min_copper_edge_clearance':c['minimum_copper_edge_mm'],
        'min_through_hole_diameter':c['minimum_drill_mm'],
        'min_via_annular_width':c['minimum_annular_ring_mm'], 'min_via_diameter':c['minimum_via_diameter_mm'],
        'min_hole_clearance':c['minimum_hole_to_copper_mm'], 'min_hole_to_hole':c['minimum_hole_spacing_mm'],
        'min_silk_clearance':c['minimum_silk_clearance_mm'],
        'min_text_height':c['minimum_silk_text_height_mm'], 'min_text_thickness':c['minimum_silk_text_stroke_mm'],
        'min_resolved_spokes':2,'solder_mask_to_copper_clearance':0.0,
    }
    custom='''(version 1)
# TI DDF0008A lands have 0.15 mm gaps. Both vendors publish this capability.
# Restrict the local clearance to two U4 pads; all other objects retain 0.20 mm.
(rule "U4 manufacturer land spacing"
  (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.memberOfFootprint('U4') && B.memberOfFootprint('U4')")
  (constraint clearance (min 0.15mm)))
(rule "Plated slots"
  (condition "A.Type == 'Pad' && A.isPlated() && A.Hole_Size_X != A.Hole_Size_Y")
  (constraint hole_size (min 0.5mm)))
(rule "Nonplated holes"
  (condition "A.Type == 'Pad' && !A.isPlated() && A.Hole_Size_X > 0mm")
  (constraint hole_size (min 0.5mm)))
'''
    for name in ['Pager-F','Pager-F-placement','Pager-F-routed']:
        path=eda/(name+'.kicad_pro');project=json.loads(path.read_text()) if path.exists() else {'meta':{'filename':path.name,'version':1}}
        settings=project.setdefault('board',{}).setdefault('design_settings',{})
        assert not settings.get('drc_exclusions'), 'Refusing to preserve hidden DRC exclusions'
        settings.setdefault('rules',{}).update(rules)
        settings['drc_exclusions']=[];settings['meta']={'version':2}
        net=project.setdefault('net_settings',{});net['meta']={'version':4}
        classes=net.setdefault('classes',[])
        default=next((n for n in classes if n['name']=='Default'),None)
        if default is None:default={'name':'Default'};classes.append(default)
        default.update({'clearance':c['clearance_mm'],'track_width':c['default_track_width_mm'],
                        'via_diameter':c['default_via_diameter_mm'],'via_drill':c['default_via_drill_mm']})
        path.write_text(json.dumps(project,indent=2)+'\n')
        (eda/(name+'.kicad_dru')).write_text(custom)
    return c

if __name__=='__main__':write_rules(Path(__file__).resolve().parents[1]/'electronics')
