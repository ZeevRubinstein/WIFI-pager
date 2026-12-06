#!/usr/bin/env python3
"""Continuous USB ground coverage after the wide feed's two new via clearances."""
import hashlib,json
from pathlib import Path
from shapely.geometry import LineString
from shapely.ops import unary_union
from plan_usb import polygons
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];WORK=HERE/'supply'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    records=[];files=[Path(__file__),HERE/'plan_usb.py',HERE/'route.py']
    for vendor in ['jlc','pcbway']:
        proof=WORK/vendor/'direct-check.json';check=json.loads(proof.read_text())
        assert check['DRC_violations']==check['open_connections']==0
        for rel,h in check['input_hashes'].items():assert sha(ROOT/rel)==h,('Stale direct board proof',rel)
        gp=HERE/'routing'/('Pager-Compact-direct-'+vendor+'-geometry.json');g=json.loads(gp.read_text())
        assert sha(ROOT/g['source'])==g['source_sha256'];files += [proof,gp,ROOT/g['source']]
        plane=polygons(g['ground_reference']);tracks=[t for t in g['traces'] if t['net'].startswith('USB_D')]
        assert tracks and all(t['layer']==0 for t in tracks)
        copper=unary_union([LineString([t['start'],t['end']]).buffer(t['width']/2,quad_segs=32) for t in tracks])
        missing=copper.difference(plane).area;assert missing<1e-7,(vendor,'Missing USB reference',missing)
        track=tracks[len(tracks)//2];mid=LineString([track['start'],track['end']]).interpolate(.5,normalized=True)
        detected=copper.difference(plane.difference(mid.buffer(.2,quad_segs=32))).area
        assert detected>.01,'Injected reference void was missed'
        records.append({'vendor':vendor,'USB_copper_projection_mm2':copper.area,'unreferenced_projection_mm2':missing,
                        'injected_ground_void_detected_mm2':detected})
    prior=HERE/'routing/geometry-audit.json';d=json.loads(prior.read_text());files.append(prior)
    # Component/outline parity is established by the direct and width proofs.
    # The historical mechanical audit still applies to the unchanged parts.
    for rel,h in d['input_hashes'].items():assert sha(ROOT/rel)==h,('Stale placement/enclosure evidence',rel)
    report={'status':'wide_feed_continuous_USB_reference_pass','release_ready':False,'USB_reference':records,
            'injected_ground_voids_detected':len(records),'moved_resistor_enclosure_checks_retained':len(d['moved_resistor_checks']),
            'scope':'Continuous 2D coverage of USB trace copper including rounded end caps; no electromagnetic, physical-fit, thermal or manufacturing qualification.',
            'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in files}}
    (WORK/'geometry-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report['USB_reference'],indent=2))
if __name__=='__main__':main()
