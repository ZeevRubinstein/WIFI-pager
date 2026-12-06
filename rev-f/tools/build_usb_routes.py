#!/usr/bin/env python3
"""Save separate USB-first boards, retaining the verified regulator baseline."""
import hashlib
import json
from pathlib import Path
import shutil
import pcbnew as pcb
from check_routes import pad_snapshot

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb'


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    data = json.loads((WORK/'input.json').read_text())
    source = ROOT/data['source']
    for name, h in data['input_hashes'].items(): assert digest(ROOT/name) == h, ('Stale geometry', name)
    for vendor in ['jlc', 'pcbway']:
        plan_path = WORK/(vendor+'-plan.json')
        plan = json.loads(plan_path.read_text())
        for name, h in plan['input_hashes'].items(): assert digest(ROOT/name) == h, ('Stale trace plan', name)
        assert digest(source) == plan['source_sha256']
        target = EDA/('Pager-F-usb-'+vendor+'-candidate.kicad_pcb')
        report_path = WORK/(vendor+'-build.json')
        if target.exists():
            assert report_path.exists() and digest(target) == json.loads(report_path.read_text())['output_sha256'], 'External target edits'
        board = pcb.LoadBoard(str(source))
        before = pad_snapshot(board)
        nets = {n.GetNetname(): n for n in board.GetNetsByNetcode().values()}
        added = []
        for route in plan['traces']:
            for start, end in zip(route['points'], route['points'][1:]):
                if start == end: continue
                track = pcb.PCB_TRACK(board)
                track.SetStart(pcb.VECTOR2I(*(pcb.FromMM(v) for v in start)))
                track.SetEnd(pcb.VECTOR2I(*(pcb.FromMM(v) for v in end)))
                track.SetWidth(pcb.FromMM(route['width_mm']))
                track.SetLayer(pcb.F_Cu)
                track.SetNet(nets[route['net']])
                track.SetLocked(True)
                board.Add(track)
                added.append(track.m_Uuid.AsString())
        layers = pcb.LSET()
        for layer in [pcb.F_Cu, pcb.In1_Cu, pcb.In2_Cu, pcb.B_Cu]: layers.AddLayer(layer)
        for index, points in enumerate(plan['via_keepout_outlines']):
            zone = pcb.ZONE(board)
            zone.SetIsRuleArea(True); zone.SetLayerSet(layers)
            zone.SetZoneName('USB reference corridor '+str(index+1))
            zone.SetDoNotAllowVias(True); zone.SetDoNotAllowTracks(False)
            zone.SetDoNotAllowPads(False); zone.SetDoNotAllowFootprints(False)
            zone.SetDoNotAllowCopperPour(False)
            outline = zone.Outline(); outline.NewOutline()
            for x, y in points: outline.Append(pcb.FromMM(x), pcb.FromMM(y))
            board.Add(zone)
        assert before == pad_snapshot(board)
        pcb.ZONE_FILLER(board).Fill(board.Zones())
        pcb.SaveBoard(str(target), board)
        for suffix in ['.kicad_pro', '.kicad_dru']:
            shutil.copyfile(source.with_suffix(suffix), target.with_suffix(suffix))
        report = {'status': 'USB_first_candidate_requires_independent_checks', 'release_ready': False,
                  'vendor': vendor, 'added_trace_uuids': added, 'added_vias': 0,
                  'USB_via_keepout_regions': len(plan['via_keepout_outlines']),
                  'output_sha256': digest(target),
                  'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [source, plan_path, Path(__file__),
                      WORK/'input.json', source.with_suffix('.kicad_pro'), source.with_suffix('.kicad_dru')]}}
        report_path.write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'vendor': vendor, 'added_USB_segments': len(added), 'added_USB_vias': 0}))


if __name__ == '__main__': main()
