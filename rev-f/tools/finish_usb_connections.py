#!/usr/bin/env python3
"""Add the explicit remaining ESD return/CC connection without overwriting prior boards."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import pcbnew as pcb
from check_routes import pad_snapshot
from check_route_candidate import protected_copper

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb/full'
OUT = WORK/'complete'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def vec(xy): return pcb.VECTOR2I(*(pcb.FromMM(v) for v in xy))


def main():
    plan_path = WORK/'finish-plan.json'; plan = json.loads(plan_path.read_text())
    OUT.mkdir(exist_ok=True)
    for vendor in ['jlc', 'pcbway']:
        source = EDA/('Pager-F-full-'+vendor+'-candidate.kicad_pcb')
        proof_path = WORK/(vendor+'-check.json'); proof = json.loads(proof_path.read_text())
        assert proof['DRC_violations'] == 0 and set(proof['open_nets']) == {'GND', 'USB_CC2'}
        for category in ['input_hashes', 'output_hashes']:
            for f, h in proof[category].items(): assert digest(ROOT/f) == h, ('Stale full board', f)
        target = EDA/('Pager-F-complete-'+vendor+'-candidate.kicad_pcb')
        build_path = OUT/(vendor+'-build.json')
        if target.exists(): assert digest(target) == json.loads(build_path.read_text())['output_sha256'], 'External target changes'
        board = pcb.LoadBoard(str(source)); before = pcb.LoadBoard(str(source))
        nets = {n.GetNetname(): n for n in board.GetNetsByNetcode().values()}
        added = []
        for row in plan['routes']:
            for a, b in zip(row['points'], row['points'][1:]):
                t = pcb.PCB_TRACK(board); t.SetStart(vec(a)); t.SetEnd(vec(b))
                t.SetWidth(pcb.FromMM(row['width'])); t.SetLayer({'F.Cu': pcb.F_Cu, 'In2.Cu': pcb.In2_Cu, 'B.Cu': pcb.B_Cu}[row['layer']])
                t.SetNet(nets[row['net']]); t.SetLocked(True); board.Add(t); added.append(t.m_Uuid.AsString())
        for row in plan['vias']:
            v = pcb.PCB_VIA(board); v.SetPosition(vec(row['xy']))
            v.SetWidth(pcb.FromMM(row['diameter'])); v.SetDrill(pcb.FromMM(row['drill']))
            v.SetViaType(pcb.VIATYPE_THROUGH); v.SetLayerPair(pcb.F_Cu, pcb.B_Cu); v.SetNet(nets[row['net']])
            v.SetLocked(True); board.Add(v); added.append(v.m_Uuid.AsString())
        # The conservative via-reservation outline filled the enclosed space
        # between the connector escapes. Open only the occupied GND-via site.
        # Its plated ground barrel has no In1 signal antipad. All ordinary
        # track/pad/drill clearances and native USB-reference checks still apply.
        opening = plan['ground_via_reservation_opening']
        zone = next(z for z in board.Zones() if z.GetIsRuleArea() and z.GetZoneName() == opening['zone'])
        polygon = zone.Outline(); assert polygon.HoleCount(0) == 0
        hole = polygon.NewHole(0)
        for i in range(64):
            angle = 2*math.pi*i/64
            x = opening['center'][0]+opening['radius']*math.cos(angle)
            y = opening['center'][1]+opening['radius']*math.sin(angle)
            polygon.Append(pcb.FromMM(x), pcb.FromMM(y), 0, hole)
        assert pad_snapshot(board) == pad_snapshot(before)
        preserved = protected_copper(before, board)
        pcb.ZONE_FILLER(board).Fill(board.Zones()); pcb.SaveBoard(str(target), board)
        for suffix in ['.kicad_pro', '.kicad_dru']: shutil.copyfile(source.with_suffix(suffix), target.with_suffix(suffix))
        report = {'status': 'complete_candidate_requires_native_checks', 'release_ready': False,
            'added_copper_uuids': added, 'source_copper_preserved': preserved, 'output_sha256': digest(target),
            'occupied_GND_via_opening': opening,
            'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [source, proof_path, plan_path, Path(__file__)]}}
        build_path.write_text(json.dumps(report, indent=2)+'\n')
        print(vendor, 'added', len(added), 'copper items')


if __name__ == '__main__': main()
