#!/usr/bin/env python3
"""Build compact routing candidates without changing the placement or Rev F.

Uses native KiCad geometry; every generated candidate requires native DRC.
"""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
import pcbnew as pcb
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];EDA=HERE/'electronics';WORK=HERE/'routing'
sys.path.insert(0,str(ROOT/'rev-f/tools'))
from check_routes import pad_snapshot,uid
from check_route_candidate import connectivity
from outline import outline
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def xy(p):return [pcb.ToMM(p.x),pcb.ToMM(p.y)]
def v(p):return pcb.VECTOR2I(*(pcb.FromMM(float(x)) for x in p))
def pads(board,label):
    ref,pin=label.split('.')
    return sorted([p for f in board.GetFootprints() if f.GetReference()==ref for p in f.Pads() if p.GetNumber()==pin],key=lambda p:p.GetSize().x*p.GetSize().y,reverse=True)
def save(board,source,target):
    pcb.ZONE_FILLER(board).Fill(board.Zones());pcb.SaveBoard(str(target),board)
    for suffix in ['.kicad_pro','.kicad_dru']:
        shutil.copyfile(source.with_suffix(suffix),target.with_suffix(suffix))
def add_track(board,net,start,end,width,layer=pcb.F_Cu):
    if math.dist(start,end)<1e-6:return
    t=pcb.PCB_TRACK(board);t.SetStart(v(start));t.SetEnd(v(end));t.SetWidth(pcb.FromMM(width));t.SetLayer(layer)
    t.SetNet(board.FindNet(net));t.SetLocked(True);board.Add(t)
def local():
    WORK.mkdir(exist_ok=True)
    source=EDA/'Pager-Compact-placement.kicad_pcb';target=EDA/'Pager-Compact-local.kicad_pcb'
    evidence=WORK/'local-build.json'
    if target.exists():assert sha(target)==json.loads(evidence.read_text())['output_sha256'],'External edits'
    board=pcb.LoadBoard(str(source));assert not list(board.GetTracks())
    old=pcb.LoadBoard(str(ROOT/'rev-f/electronics/Pager-F-placement.kicad_pcb'))
    plan=json.loads((WORK/'local-routes.json').read_text())
    delta=[b-a for a,b in zip(xy(pads(old,'U3.4')[0].GetPosition()),xy(pads(board,'U3.4')[0].GetPosition()))]
    labels={q for r in plan['routes'] for q in r['path'] if isinstance(q,str)}
    for label in labels:
        a=pads(old,label)[0];b=pads(board,label)[0]
        assert a.GetNetname()==b.GetNetname()
        assert math.dist([x+d for x,d in zip(xy(a.GetPosition()),delta)],xy(b.GetPosition()))<1e-6,('Cluster changed',label)
    for r in plan['routes']:
        pts=[]
        for p in r['path']:
            if isinstance(p,str):
                pad=pads(board,p)[0];assert pad.GetNetname()==r['net'];pts.append(xy(pad.GetPosition()))
            else:pts.append(p)
        for a,b in zip(pts,pts[1:]):add_track(board,r['net'],a,b,r['width'])
    for item in plan['vias']:
        via=pcb.PCB_VIA(board);via.SetPosition(v(item['xy']))
        via.SetWidth(pcb.FromMM(.6));via.SetDrill(pcb.FromMM(.3));via.SetViaType(pcb.VIATYPE_THROUGH)
        via.SetLayerPair(pcb.F_Cu,pcb.B_Cu);via.SetNet(board.FindNet(item['net']));via.SetLocked(True);board.Add(via)
    zone=pcb.ZONE(board);zone.SetLayer(pcb.In1_Cu);zone.SetNet(board.FindNet('GND'))
    zone.SetLocalClearance(pcb.FromMM(.3));zone.SetMinThickness(pcb.FromMM(.2));zone.SetPadConnection(pcb.ZONE_CONNECTION_FULL)
    poly=zone.Outline();poly.NewOutline()
    for p in outline():poly.Append(*v(p))
    board.Add(zone)
    for drawing in board.GetDrawings():
        if isinstance(drawing,pcb.PCB_TEXT):drawing.SetText('COMPACT ROUTING CANDIDATE / DO NOT FABRICATE')
    assert pad_snapshot(board)==pad_snapshot(pcb.LoadBoard(str(source)))
    save(board,source,target)
    inputs=[source,source.with_suffix('.kicad_pro'),source.with_suffix('.kicad_dru'),Path(__file__),HERE/'outline.py',HERE/'mechanical-inputs.json',WORK/'local-routes.json']
    result={'status':'local_regulator_candidate_saved_native_checks_pending','release_ready':False,'source':str(source.relative_to(ROOT)),
            'translation_mm':delta,'translated_pad_datums_checked':len(labels),'track_items':len(list(board.GetTracks())),
            'output_sha256':sha(target),'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    write(evidence,result);print(json.dumps(result,indent=2))
def export_geometry(name):
    boardpath=EDA/(name+'.kicad_pcb');board=pcb.LoadBoard(str(boardpath))
    def polys(shape):
        def ring(line):return [xy(line.CPoint(i)) for i in range(line.PointCount())]
        return [{'shell':ring(shape.Outline(i)),'holes':[ring(shape.Hole(i,j)) for j in range(shape.HoleCount(i))]} for i in range(shape.OutlineCount())]
    result={'source':str(boardpath.relative_to(ROOT)),'source_sha256':sha(boardpath),'obstacles':[],'pads':[],'keepouts':[],'traces':[]}
    shape=pcb.SHAPE_POLY_SET();assert board.GetBoardPolygonOutlines(shape);result['outline']=polys(shape)
    layers=[pcb.F_Cu,pcb.In2_Cu,pcb.B_Cu]
    for fp in board.GetFootprints():
        for p in fp.Pads():
            result['pads'].append({'label':fp.GetReference()+'.'+p.GetNumber(),'xy':xy(p.GetPosition()),'net':p.GetNetname(),'id':uid(p),'size':xy(p.GetSize())})
            for layer in layers:
                if p.IsOnLayer(layer):result['obstacles'].append({'id':uid(p),'net':p.GetNetname(),'layer':layer,'polys':polys(p.GetEffectivePolygon(layer,pcb.ERROR_OUTSIDE)),'clearance':.2})
            if p.GetDrillSize().x:
                holes=pcb.SHAPE_POLY_SET();p.TransformHoleToPolygon(holes,0,pcb.FromMM(.001),pcb.ERROR_OUTSIDE)
                for layer in layers:result['obstacles'].append({'id':uid(p),'net':p.GetNetname(),'layer':layer,'polys':polys(holes),'clearance':.3})
    for t in board.GetTracks():
        if t.Type()==pcb.PCB_TRACE_T:
            row={'id':uid(t),'net':t.GetNetname(),'layer':t.GetLayer(),'start':xy(t.GetStart()),'end':xy(t.GetEnd()),'width':pcb.ToMM(t.GetWidth()),'clearance':.2}
            result['obstacles'].append(row);result['traces'].append(row)
        else:
            assert t.Type()==pcb.PCB_VIA_T
            for layer in layers:
                result['obstacles'].append({'id':uid(t),'net':t.GetNetname(),'layer':layer,'center':xy(t.GetPosition()),'radius':pcb.ToMM(t.GetWidth(layer))/2,'clearance':.2})
                result['obstacles'].append({'id':uid(t),'net':t.GetNetname(),'layer':layer,'center':xy(t.GetPosition()),'radius':pcb.ToMM(t.GetDrillValue())/2,'clearance':.3})
    for z in board.Zones():
        if z.GetIsRuleArea():result['keepouts'].append({'layers':list(z.GetLayerSet().Seq()),'polys':polys(z.Outline())})
        elif z.GetLayer()==pcb.In1_Cu:result['ground_reference']=polys(z.GetFilledPolysList(pcb.In1_Cu))
    write(WORK/(name+'-geometry.json'),result)
    print(json.dumps({'geometry':name,'pads':len(result['pads']),'traces':len(result['traces'])}))
def usb_seed():
    source=EDA/'Pager-Compact-local.kicad_pcb'
    assert not json.loads((WORK/'local-drc.json').read_text())['violations']
    purposes={'ESD D+ escape','ESD D- escape','reversed connector D-','connector D-','connector D+ join','connector D+ to ESD'}
    for vendor in ['jlc','pcbway']:
        board=pcb.LoadBoard(str(source));fps={f.GetReference():f for f in board.GetFootprints()}
        fps['R10'].SetPosition(v([4,22]));fps['R11'].SetPosition(v([4,25.5]));fps['R11'].SetOrientationDegrees(270)
        plan=json.loads((ROOT/'rev-f/electronics/routing-work/usb'/(vendor+'-plan.json')).read_text())
        selected=[r for r in plan['traces'] if r['purpose'] in purposes];assert len(selected)==6
        for r in selected:
            pts=[[54-y,x-14] for x,y in r['points']]
            for a,b in zip(pts,pts[1:]):add_track(board,r['net'],a,b,r['width_mm'])
        target=EDA/('Pager-Compact-usb-seed-'+vendor+'.kicad_pcb');save(board,source,target)
        write(WORK/(vendor+'-seed.json'),{'status':'USB_connector_and_ESD_seed_native_checks_pending','release_ready':False,
              'component_changes':{'R10':[4,22,90],'R11':[4,25.5,270]},'output_sha256':sha(target),
              'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,Path(__file__),ROOT/'rev-f/electronics/routing-work/usb'/(vendor+'-plan.json')]}})
        print(json.dumps({'vendor':vendor,'board':target.name,'track_items':len(list(board.GetTracks()))}))
def usb_build():
    for vendor in ['jlc','pcbway']:
        source=EDA/('Pager-Compact-usb-seed-'+vendor+'.kicad_pcb');target=EDA/('Pager-Compact-usb-'+vendor+'.kicad_pcb')
        planpath=WORK/(vendor+'-usb-plan.json');plan=json.loads(planpath.read_text())
        for p,h in plan['input_hashes'].items():assert sha(ROOT/p)==h,('Stale plan',p)
        board=pcb.LoadBoard(str(source));before=pad_snapshot(board)
        for r in plan['traces']:
            for a,b in zip(r['points'],r['points'][1:]):add_track(board,r['net'],a,b,r['width_mm'])
        layers=pcb.LSET()
        for layer in [pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu]:layers.AddLayer(layer)
        for i,points in enumerate(plan['via_keepout_outlines']):
            zone=pcb.ZONE(board);zone.SetIsRuleArea(True);zone.SetLayerSet(layers);zone.SetZoneName('USB reference corridor '+str(i+1))
            zone.SetDoNotAllowVias(True);zone.SetDoNotAllowTracks(False);zone.SetDoNotAllowPads(False)
            zone.SetDoNotAllowFootprints(False);zone.SetDoNotAllowCopperPour(False)
            poly=zone.Outline();poly.NewOutline()
            for p in points:poly.Append(*v(p))
            board.Add(zone)
        assert pad_snapshot(board)==before;save(board,source,target)
        write(WORK/(vendor+'-usb-build.json'),{'status':'USB_candidate_native_checks_pending','release_ready':False,
              'output_sha256':sha(target),'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,Path(__file__),planpath]}})
        print(json.dumps({'vendor':vendor,'track_items':len(list(board.GetTracks()))}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['local','geometry','usb-seed','usb-build']);parser.add_argument('--name',default='Pager-Compact-local');args=parser.parse_args()
    if args.action=='local':local()
    elif args.action=='usb-seed':usb_seed()
    elif args.action=='usb-build':usb_build()
    else:export_geometry(args.name)
