#!/usr/bin/env python3
"""Export two PRELIMINARY quotation datasets from unchanged checked boards.

This does not release CAM or assembly. Supplier rotation/centroid review,
stackup/process acceptance and the open electrical/mechanical work remain.
"""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from sexpr import parse, child, children

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'rev-f/assembly/quotes/2026-12-04-preliminary'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    bompath=ROOT/'rev-f/assembly/bom-draft.json'
    bom=json.loads(bompath.read_text())
    parts=[p for p in bom['parts'] if p['scope']=='pcba']
    byref={r:p for p in parts for r in p['designators']}
    assert len(parts)==49 and len(byref)==105
    assert sum(p['quantity_for_five'] for p in parts)==525
    # These mappings are independent quotation annotations. They do not alter
    # the hash-verified circuit/BOM or represent reserved assembly stock.
    extra={
      'ESP32-S3-MINI-1-N8':('C2913206','SOURCING-STATUS.md, signed-in exact-page observation 2026-12-03'),
      'TPD2E2U06DRLR':('C1972959','SOURCING-STATUS.md, exact TI catalog page'),
      'FH12-50S-0.5SH(55)':('C202116','SOURCING-STATUS.md, exact Hirose catalog page'),
      'TLV75728PDBVR':('C2863639','SOURCING-STATUS.md, exact TI search observation'),
      'SN74LVC244APWR':('C7668','SOURCING-STATUS.md, exact catalog observation'),
      'TPS60230RGTR':('C1848364','SOURCING-STATUS.md, exact catalog observation'),
      'AO3400A':('C20917','https://jlcpcb.com/partdetail/Alpha_OmegaSemicon-AO3400A/C20917'),
      'S2B-PH-SM4-TB(LF)(SN)':('C295747','https://jlcpcb.com/partdetail/Jst-S2B_PH_SM4_TB_LF_SN/C295747'),
      'SM02B-SRSS-TB(LF)(SN)':('C160402','https://jlcpcb.com/partdetail/JST-SM02B_SRSS_TB_LF_SN/C160402; signed-in search 2026-12-04: JST, Extended, 10335 stock, $0.1187 at 1+'),
      'LM4040C25IDBZR':('C44215','https://jlcpcb.com/partdetail/TexasInstruments-LM4040C25IDBZR/C44215; signed-in search 2026-12-04: TI, Extended, 4201 stock, $0.8735 at 1+'),
    }
    for p in parts:
        if p['jlcpcb'].get('part_code'):p['quote_jlc_code']=p['jlcpcb']['part_code']
        elif p['mpn'] in extra:
            p['quote_jlc_code'],p['quote_jlc_mapping_source']=extra[p['mpn']]
        else:p['quote_jlc_code']=''
        assert p['mpn'] and p['manufacturer'] and p['quantity_per_pager']==len(p['designators'])
    commands=[];variants={}
    for vendor in ['jlc','pcbway']:
        board=ROOT/f'rev-f/electronics/Pager-F-components-{vendor}-candidate.kicad_pcb'
        proofpath=ROOT/f'rev-f/electronics/component-integration/{vendor}-check.json'
        proof=json.loads(proofpath.read_text())
        assert proof['DRC_violations']==proof['DRC_unconnected_items']==0
        for name,h in proof.get('input_hashes',{}).items():assert sha(ROOT/name)==h,('stale proof',name)
        for name,h in proof.get('output_hashes',{}).items():assert sha(ROOT/name)==h,('stale proof',name)
        original=sha(board)
        dest=OUT/vendor;cam=dest/'CAM-QUOTE-ONLY';cam.mkdir(parents=True,exist_ok=True)
        def export(label,args):
            command=[sys.executable,'verify/with_tools.py','kicad','pcb','export',*args,str(board)]
            result=subprocess.run(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60)
            (dest/(label+'.log')).write_text(result.stdout)
            commands.append({'vendor':vendor,'command':command,'exit_code':result.returncode})
            assert result.returncode==0,(label,result.stdout[-3000:])
        export('gerbers',['gerbers','--layers','F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts','--subtract-soldermask','--output',str(cam)])
        export('drills',['drill','--excellon-separate-th','--generate-map','--map-format','pdf','--output',str(cam)])
        rawpos=dest/'native-positions.csv'
        export('positions',['pos','--format','csv','--units','mm','--exclude-dnp','--output',str(rawpos)])
        export('assembly',['pdf','--layers','F.Fab,Edge.Cuts','--mode-single','--exclude-value','--sketch-pads-on-fab-layers','--crossout-DNP-footprints-on-fab-layers','--output',str(dest/'NATIVE-ASSEMBLY-QUOTE-ONLY.pdf')])
        assert sha(board)==original,('export mutated native board',vendor)
        native=parse(board.read_text())
        fps={child(f,'property')[2]:f for f in children(native,'footprint')}
        # Locate by property name explicitly, not by its serialization order.
        fps={next(p[2] for p in children(f,'property') if p[1]=='Reference'):f for f in children(native,'footprint')}
        with rawpos.open(newline='') as f:raw=list(csv.DictReader(f))
        found={r['Ref']:r for r in raw}
        assert set(byref)<=set(found),('missing PCBA position',set(byref)-set(found))
        positions=[]
        for ref in sorted(byref):
            row=found[ref];fp=fps[ref];at=child(fp,'at');prop={p[1]:p[2] for p in children(fp,'property')}
            assert child(fp,'layer')[1]=='F.Cu' and row['Side']=='top'
            x,y,rot=float(row['PosX']),float(row['PosY']),float(row['Rot'])
            assert abs(x-float(at[1]))<1e-6 and abs(y+float(at[2]))<1e-6
            expected=float(at[3]) if len(at)>3 else 0
            assert abs((rot-expected+180)%360-180)<1e-6
            assert prop['MPN']==byref[ref]['mpn']
            assert str(fp[1])==byref[ref]['footprint']
            assert prop['Value'] in byref[ref]['values']
            positions.append([ref,x,y,rot,'top'])
        assert len(positions)==105 and 'M1' not in {p[0] for p in positions}
        variants[vendor]={'native_board':str(board.relative_to(ROOT)),'native_board_sha256':original,
            'positions':positions,'positions_checked_against_native':105,
            'axis_convention':'KiCad absolute origin, X right/Y up, millimetres, unmodified native rotations. Portal body-center and pin-1 review remains required.'}
        for suffix in ['.gtl','.g1','.g2','.gbl','.gts','.gbs','.gtp','.gbp','.gto','.gbo','.gm1']:
            assert any(p.suffix==suffix for p in cam.iterdir()),('missing Gerber',vendor,suffix)
        assert len(list(cam.glob('*.drl')))==2
        archive=dest/f'Pager-F-{vendor.upper()}-GERBERS-QUOTE-ONLY.zip'
        # KiCad's generic job stackup is NOT either supplier's candidate
        # construction. Keep the raw export locally, but do not upload that
        # contradictory thickness/copper/finish metadata or drill-map PDFs.
        upload_suffixes={'.gtl','.g1','.g2','.gbl','.gts','.gbs','.gtp','.gbp','.gto','.gbo','.gm1','.drl'}
        with ZipFile(archive,'w',ZIP_DEFLATED) as z:
            for p in sorted(cam.iterdir()):
                if p.suffix in upload_suffixes:z.write(p,p.name)
        with ZipFile(archive) as z:assert len(z.namelist())==13
        variants[vendor]['Gerber_archive']=str(archive.relative_to(ROOT))
        variants[vendor]['Gerber_archive_sha256']=sha(archive)
    data={'status':'preliminary_quote_datasets_exported_not_released','release_ready':False,
          'fabricated_boards':5,'assembled_boards':5,'parts':parts,'variants':variants,
          'unmapped_JLC_MPNs':[p['mpn'] for p in parts if not p['quote_jlc_code']],
          'commands':commands,'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),ROOT/'rev-f/tools/sexpr.py',bompath,ROOT/'SOURCING-STATUS.md']}}
    (OUT/'quote-data.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'status':data['status'],'line_items':49,'placements_per_board':105,
        'unmapped_JLC_MPNs':data['unmapped_JLC_MPNs'],'vendors':list(variants)},indent=2))


if __name__=='__main__':main()
