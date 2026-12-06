#!/usr/bin/env python3
"""Build the explicit local-routing draft without changing the placement board.

Refuses to overwrite a routed file changed outside this generator. Connectivity,
clearance, plane fill and electrical behavior require independent checks.
"""
import hashlib,json,math
from pathlib import Path
import pcbnew as pcb
from board_rules import write_rules

ROOT=Path(__file__).resolve().parents[2];EDA=ROOT/'rev-f/electronics'
def v(x,y):return pcb.VECTOR2I(pcb.FromMM(x),pcb.FromMM(y))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    source=EDA/'Pager-F-placement.kicad_pcb';target=EDA/'Pager-F-routed.kicad_pcb';report_path=EDA/'routing-build.json'
    if target.exists():
        assert report_path.exists() and digest(target)==json.loads(report_path.read_text())['board_sha256'],'Refusing to overwrite external routing changes'
    process=write_rules(EDA);board=pcb.LoadBoard(str(source));assert not list(board.GetTracks()),'Expected unrouted placement input'
    plan=json.loads((EDA/'local-routes.json').read_text())
    fps={f.GetReference():f for f in board.GetFootprints()};nets={n.GetNetname():n for n in board.GetNetsByNetcode().values()}
    def endpoint(value,net):
        if isinstance(value,list):return value
        ref,pin=value.split('.');candidates=[p for p in fps[ref].Pads() if p.GetNumber()==pin]
        assert candidates,(value,'missing pad')
        assert all(p.GetNetname()==net for p in candidates),(value,'route net mismatch',net)
        # Exposed pad 11 includes four plated thermal holes plus one SMD land.
        candidates.sort(key=lambda p:p.GetSize().x*p.GetSize().y,reverse=True)
        if len(candidates)>1:assert candidates[0].GetSize().x*candidates[0].GetSize().y>candidates[1].GetSize().x*candidates[1].GetSize().y,(value,'ambiguous pad')
        p=candidates[0].GetPosition();return [pcb.ToMM(p.x),pcb.ToMM(p.y)]
    segments=[]
    for route in plan['routes']:
        net=route['net'];points=[endpoint(p,net) for p in route['path']]
        assert route['width']>=process['minimum_track_width_mm']
        for a,b in zip(points,points[1:]):
            assert math.dist(a,b)>1e-6,('zero length route',route)
            t=pcb.PCB_TRACK(board);t.SetStart(v(*a));t.SetEnd(v(*b));t.SetWidth(pcb.FromMM(route['width']));t.SetLayer(pcb.F_Cu);t.SetNet(nets[net]);board.Add(t)
            segments.append({'net':net,'start':a,'end':b,'width':route['width'],'layer':'F.Cu'})
    for item in plan['vias']:
        via=pcb.PCB_VIA(board);via.SetPosition(v(*item['xy']));via.SetWidth(pcb.FromMM(process['default_via_diameter_mm']));via.SetDrill(pcb.FromMM(process['default_via_drill_mm']))
        via.SetViaType(pcb.VIATYPE_THROUGH);via.SetLayerPair(pcb.F_Cu,pcb.B_Cu);via.SetNet(nets[item['net']]);board.Add(via)
    mechanical=json.loads((ROOT/'rev-f/mechanical/layout.json').read_text())
    zone=pcb.ZONE(board);zone.SetLayer(pcb.In1_Cu);zone.SetNet(nets['GND']);zone.SetLocalClearance(pcb.FromMM(.3));zone.SetMinThickness(pcb.FromMM(.2));zone.SetPadConnection(pcb.ZONE_CONNECTION_FULL)
    poly=zone.Outline();poly.NewOutline()
    for x,y in mechanical['pcb']['outline']:poly.Append(pcb.FromMM(x),pcb.FromMM(y))
    board.Add(zone);pcb.ZONE_FILLER(board).Fill(board.Zones())
    for drawing in board.GetDrawings():
        if isinstance(drawing,pcb.PCB_TEXT) and drawing.GetText().startswith('REV F - PLACEMENT'):
            drawing.SetText('REV F - PARTIAL ROUTING / NOT FOR FABRICATION')
    pcb.SaveBoard(str(target),board);write_rules(EDA)
    reread=pcb.LoadBoard(str(target));tracks=list(reread.GetTracks())
    assert len(tracks)==len(segments)+len(plan['vias']),'Tracks lost on save'
    files=[source,EDA/'local-routes.json',Path(__file__),ROOT/'rev-f/tools/board_rules.py',EDA/'fabrication.json',ROOT/'rev-f/mechanical/layout.json',EDA/'Pager-F-routed.kicad_pro',EDA/'Pager-F-routed.kicad_dru']
    report={'status':'partial_routing_draft_saved','release_ready':False,'board':target.name,'track_segments':len(segments),'added_vias':len(plan['vias']),
            'segments':segments,'vias':plan['vias'],'ground_plane':'In1.Cu, filled; connectivity and DRC checked separately',
            'board_sha256':digest(target),'input_hashes':{str(p.relative_to(ROOT)):digest(p) for p in files},
            'remaining':['Independent DRC and routed-subsystem connectivity','Complete remaining PCB routing','Stackup/90-ohm USB qualification','Thermal/paste/process and power-loop review','Full CAM/BOM/CPL/assembly package','Physical first-article tests']}
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','track_segments','added_vias']},indent=2))

if __name__=='__main__':main()
