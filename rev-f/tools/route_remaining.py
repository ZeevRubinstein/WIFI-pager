#!/usr/bin/env python3
"""Prepare/import a separate routing candidate; never overwrite the local draft.

Run with the project-local KiCad Python. The router's result is only a candidate
until independently checked in KiCad. USB data nets are reserved for manual
differential routing. All existing regulator tracks/vias are exported fixed.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil

import pcbnew as pcb
from sexpr import Atom as A, parse, dump, child, children, form as f
from check_routes import pad_snapshot

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work'
SOURCE = EDA/'Pager-F-routed.kicad_pcb'
TARGET = EDA/'Pager-F-route-candidate.kicad_pcb'
USB = {'USB_DP', 'USB_DM', 'USB_DP_MCU', 'USB_DM_MCU'}
POWER = {'+3V3', 'VSYS', 'VBAT', 'VBUS', 'VBUS_RAW'}
LOADS = {'LCD_2V8', 'LCD_LEDA', 'MOTOR_N', 'BL_C1P', 'BL_C1N', 'BL_C2P', 'BL_C2N'}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def dump_dsn(node, depth=0):
    # Unlike KiCad's property records, a DSN pin can place (rotate ...) between
    # its padstack name and pin number. Preserve the exact mixed child order.
    if not isinstance(node,list):
        return dump(node)
    out='('
    for index,item in enumerate(node):
        if index:
            out += '\n'+'  '*(depth+1) if isinstance(item,list) else ' '
        out += dump_dsn(item,depth+1)
    return out+')'


def prepare():
    WORK.mkdir(exist_ok=True)
    proof = json.loads((EDA/'routing-build.json').read_text())
    assert digest(SOURCE) == proof['board_sha256'], 'Source was changed outside the local router'
    board = pcb.LoadBoard(str(SOURCE))
    for item in board.GetTracks():
        item.SetLocked(True)
    raw = WORK/'Pager-F-locked.dsn'
    assert pcb.ExportSpecctraDSN(board, str(raw))
    dsn = parse(raw.read_text().replace('(string_quote ")', '(string_quote DQUOTE)'))
    structure = child(dsn, 'structure')
    # Pad positions are fixed and already checked under KiCad's full rules.
    # DSN cannot express the U4-only pad/pad exception. Use 150 um for fixed
    # pad pairs, but retain 200 um for every newly routed track/via clearance.
    # Native KiCad DRC after import still applies 200 um except U4 pad pairs.
    # Validate against the complete native rules after import. Isolated checks
    # also found the router's hole-clearance override inflated fixed SMD
    # clearances; that override is deliberately absent from the runner.
    rule = child(structure, 'rule')
    rule[:] = f('rule', f('width', 200), f('clearance', 200),
               f('clearance',150,f('type',A('smd_smd'))))
    network = child(dsn, 'network')
    old_classes = children(network, 'class')
    assert len(old_classes) == 1
    original = old_classes[0]
    nets = {n[1] for n in children(network, 'net')}
    assert USB | POWER | LOADS <= nets
    network.remove(original)
    classified = set()
    for name, selected, width in [
        ('USB_Manual', USB, 200), ('Power', POWER, 500),
        ('Loads', LOADS, 300), ('Default', nets-USB-POWER-LOADS, 200)
    ]:
        assert not classified.intersection(selected)
        classified.update(selected)
        network.append(f('class', A(name), *sorted(selected),
                         copy.deepcopy(child(original, 'circuit')),
                         f('rule', f('width', width), f('clearance', 200))))
    assert classified == nets
    for wire in children(child(dsn, 'wiring'), 'wire'):
        assert child(wire, 'type')[1] == 'fix', 'Existing trace was not locked'
    for via in children(child(dsn, 'wiring'), 'via'):
        assert child(via, 'type')[1] == 'fix', 'Existing via was not locked'
    result = WORK/'Pager-F-routing.dsn'
    rendered=dump_dsn(dsn)
    def normalized(node):
        if isinstance(node,list): return [normalized(x) for x in node]
        return dump(node) if isinstance(node,(int,float)) else str(node)
    assert normalized(parse(rendered))==normalized(dsn), 'DSN serialization changed positional fields'
    assert child(parse(rendered),'library')==child(dsn,'library'), 'Footprint geometry changed during serialization'
    result.write_text(rendered.replace('(string_quote DQUOTE)', '(string_quote ")')+'\n')
    inputs = [SOURCE, EDA/'Pager-F-routed.kicad_pro', EDA/'Pager-F-routed.kicad_dru',
              EDA/'fabrication.json', Path(__file__), ROOT/'rev-f/tools/sexpr.py',
              ROOT/'.tools/freerouting/source.json']
    report = {'status':'routing_input_prepared', 'release_ready':False,
              'fixed_native_track_items':len(list(board.GetTracks())),
              'manual_usb_nets':sorted(USB),
              'routable_layers':['F.Cu', 'In2.Cu', 'B.Cu'],
              'reserved_ground_layer':'In1.Cu',
              'net_classes_um':{'Default':200,'Power':500,'Loads':300,'USB_Manual':200},
              'minimum_neck_width_um':150, 'clearance_um':200,
              'fixed_pad_pair_clearance_um':150,
              'native_rules_retained':'200 um except the U4 pad-pair exception; validate after import',
              'input_hashes':{str(p.relative_to(ROOT)):digest(p) for p in inputs},
              'dsn_sha256':digest(result)}
    (WORK/'input-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


def import_session(session):
    proof=json.loads((WORK/'input-check.json').read_text())
    for name,h in proof['input_hashes'].items():
        assert digest(ROOT/name)==h, ('Routing input changed',name)
    assert digest(WORK/'Pager-F-routing.dsn')==proof['dsn_sha256']
    if TARGET.exists():
        old=json.loads((WORK/'import-check.json').read_text())
        assert digest(TARGET)==old['output_sha256'], 'Refusing to overwrite external candidate edits'
    board=pcb.LoadBoard(str(SOURCE))
    before=pad_snapshot(board)
    # Specctra SES contains newly routed copper and omits the fixed input
    # copper. KiCad retains locked source tracks on import. Match the locking
    # used during DSN export before applying that delta to the original board.
    for item in board.GetTracks():
        item.SetLocked(True)
    assert pcb.ImportSpecctraSES(board,str(session.resolve()))
    assert pad_snapshot(board)==before, 'Import moved/reassigned a component pad'
    pcb.ZONE_FILLER(board).Fill(board.Zones())
    for drawing in board.GetDrawings():
        if isinstance(drawing,pcb.PCB_TEXT) and drawing.GetText().startswith('REV F - PARTIAL ROUTING'):
            drawing.SetText('REV F - ROUTING CANDIDATE / NOT FOR FABRICATION')
    pcb.SaveBoard(str(TARGET),board)
    # SaveBoard may create generic settings. Restore the real constraints after
    # the save, including the U4-only 0.15 mm exception and all physical minima.
    for suffix in ['.kicad_pro','.kicad_dru']:
        shutil.copyfile(SOURCE.with_suffix(suffix),TARGET.with_suffix(suffix))
    reread=pcb.LoadBoard(str(TARGET))
    assert pad_snapshot(reread)==before
    report={'status':'candidate_imported_verification_pending','release_ready':False,
            'session':str(session.relative_to(ROOT)) if session.is_absolute() else str(session),
            'session_sha256':digest(session),'source_sha256':digest(SOURCE),
            'output':str(TARGET.relative_to(ROOT)),'output_sha256':digest(TARGET),
            'track_items':len(list(reread.GetTracks())), 'pad_parity':True,
            'remaining':['Independent KiCad DRC and all-net physical connectivity',
                         'Verify original local power copper survives',
                         'USB differential routing and supplier stackups',
                         'Power widths/decoupling/return paths and final fabrication review']}
    (WORK/'import-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['prepare','import'])
    p.add_argument('--session',type=Path)
    a=p.parse_args()
    if a.action=='prepare': prepare()
    else:
        assert a.session and a.session.is_file(), 'Specify the completed .ses output'
        import_session(a.session)
