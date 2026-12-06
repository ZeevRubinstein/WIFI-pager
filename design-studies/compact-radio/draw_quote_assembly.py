#!/usr/bin/env python3
"""Readable assembly overview from native PCB geometry, with coordinate index.

Only documentation is generated. Native footprints, pads and placement stay intact.
"""
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / 'quotes/2026-12-04-direct'
sys.path.insert(0, str(ROOT / 'rev-f/tools'))
from sexpr import parse, child, children


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def properties(fp): return {p[1]: p[2] for p in children(fp, 'property')}


def local_transform(fp, point):
    at = child(fp, 'at')
    a = math.radians(float(at[3]) if len(at) > 3 else 0.)
    x, y = map(float, point)
    return [float(at[1]) + x * math.cos(a) + y * math.sin(a),
            float(at[2]) - x * math.sin(a) + y * math.cos(a)]


def main():
    data = json.loads((OUT / 'quote-data.json').read_text())
    result = {'status': 'assembly_drawings_created', 'release_ready': False, 'vendors': {}, 'input_hashes': {str(Path(__file__).relative_to(ROOT)): sha(Path(__file__)), str((OUT / 'quote-data.json').relative_to(ROOT)): sha(OUT / 'quote-data.json')}}
    for vendor, info in data['variants'].items():
        boardpath = ROOT / info['native_board']
        assert sha(boardpath) == info['native_board_sha256']
        native = parse(boardpath.read_text())
        fps = {properties(f)['Reference']: f for f in children(native, 'footprint')}
        geometrypath = HERE / f'routing/Pager-Compact-direct-{vendor}-geometry.json'
        geometry = json.loads(geometrypath.read_text())
        assert geometry['source_sha256'] == sha(boardpath)
        result['input_hashes'][str(geometrypath.relative_to(ROOT))] = sha(geometrypath)
        # Independently confirm the F.Fab local-to-global transform against all
        # native pad centers before using it to draw component body outlines.
        actual = Counter((p['label'], *[round(v, 5) for v in p['xy']]) for p in geometry['pads'])
        transformed = Counter((ref + '.' + str(p[1]), *[round(v, 5) for v in local_transform(fp, child(p, 'at')[1:3])]) for ref, fp in fps.items() for p in children(fp, 'pad'))
        assert transformed == actual
        dest = OUT / vendor / f'Pager-Compact-{vendor.upper()}-ASSEMBLY-QUOTE-ONLY.pdf'
        c = canvas.Canvas(str(dest), pagesize=landscape(A4))
        width, height = landscape(A4)
        c.setTitle(f'Compact Wi-Fi pager - {vendor.upper()} - quotation only')
        c.setAuthor('Wi-Fi Pager project')
        c.setFont('Helvetica-Bold', 16)
        c.drawString(28, height - 30, f'Compact Wi-Fi pager | {vendor.upper()} assembly overview')
        c.setFont('Helvetica', 9)
        c.drawString(28, height - 47, 'TOP VIEW  /  66.5 x 52.0 mm PCB  /  105 factory placements  /  QUOTATION ONLY - NOT RELEASED')
        scale, origin = 8.15, [37, 65]

        def pt(xy): return [origin[0] + (xy[0] - 2) * scale, origin[1] + (54 - xy[1]) * scale]

        def path(points, fill=0, close=True):
            if not points: return
            line = c.beginPath()
            line.moveTo(*pt(points[0]))
            for p in points[1:]: line.lineTo(*pt(p))
            if close: line.close()
            c.drawPath(line, stroke=1, fill=fill)

        c.setStrokeColorRGB(.12, .19, .24)
        c.setLineWidth(.9)
        for g in children(native, 'gr_line'):
            if child(g, 'layer')[1] == 'Edge.Cuts':
                c.line(*pt(list(map(float, child(g, 'start')[1:3]))), *pt(list(map(float, child(g, 'end')[1:3]))))
        c.setLineWidth(.4)
        c.setStrokeColorRGB(.46, .53, .57)
        for ref, fp in fps.items():
            for g in fp:
                if not isinstance(g, list) or not child(g, 'layer') or child(g, 'layer')[1] != 'F.Fab': continue
                def world(name): return local_transform(fp, child(g, name)[1:3])
                if g[0] == 'fp_line': c.line(*pt(world('start')), *pt(world('end')))
                elif g[0] == 'fp_rect':
                    x1, y1 = map(float, child(g, 'start')[1:3]); x2, y2 = map(float, child(g, 'end')[1:3])
                    path([local_transform(fp, p) for p in [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]])
                elif g[0] == 'fp_circle':
                    center, end = world('center'), world('end')
                    c.circle(*pt(center), math.dist(center, end) * scale, fill=0, stroke=1)
                elif g[0] == 'fp_poly': path([local_transform(fp, p[1:3]) for p in children(child(g, 'pts'), 'xy')])
                else: assert g[0] in ['fp_text', 'property'], g[0]
        # Use native effective pad polygons (not approximated package rectangles).
        pad_ids = {p['id'] for p in geometry['pads']}
        c.setStrokeColorRGB(.59, .65, .68)
        c.setFillColorRGB(.91, .94, .95)
        for item in geometry['obstacles']:
            if item['id'] in pad_ids and item['layer'] == 0 and 'polys' in item and item['clearance'] == .2:
                for poly in item['polys']: path(poly['shell'], fill=1)
        # Small red dots identify actual pad "1", not inferred body orientation.
        c.setFillColorRGB(.75, .15, .12)
        c.setStrokeColorRGB(.75, .15, .12)
        for p in geometry['pads']:
            if p['label'].endswith('.1') and not p['label'].startswith('TP'):
                c.circle(*pt(p['xy']), .12 * scale, stroke=0, fill=1)
        labels = []
        for ref, fp in sorted(fps.items()):
            x, y = pt(list(map(float, child(fp, 'at')[1:3])))
            text = ref + (' DNP' if ref == 'M1' else '')
            fontsize = 6.8
            w = stringWidth(text, 'Helvetica-Bold', fontsize) + 3
            h = 9
            # Move only text within a bounded nearby area if another label overlaps.
            candidates = [(0, 0)] + [(dx, dy) for dy in [10, -10, 20, -20] for dx in [0, 10, -10, 20, -20]]
            placed = None
            for dx, dy in candidates:
                box = [x + dx - w / 2, y + dy - h / 2, x + dx + w / 2, y + dy + h / 2]
                if all(box[2] <= b[0] - 1 or box[0] >= b[2] + 1 or box[3] <= b[1] - 1 or box[1] >= b[3] + 1 for b in labels):
                    placed = (box, dx, dy); break
            assert placed is not None, ('no label position', ref)
            box, dx, dy = placed
            labels.append(box)
            if dx or dy:
                c.setStrokeColorRGB(.2, .3, .4); c.setLineWidth(.4)
                c.line(x, y, x + dx, y + dy)
            c.setFillColorRGB(1, 1, 1)
            c.rect(box[0], box[1], w, h, stroke=0, fill=1)
            c.setFillColorRGB(*((.68, .28, .04) if ref == 'M1' else (.08, .17, .24)))
            c.setFont('Helvetica-Bold', fontsize)
            c.drawCentredString(x + dx, y + dy - 2.3, text)
        c.setFillColorRGB(.08, .17, .24)
        notes = ['Native geometry; enlarged for review.', 'Red dot: actual numbered pad 1.', 'All supplied placements are TOP side.', '', 'Excluded from PCBA:', 'M1 motor: fit to enclosure; no reflow.', 'TP1-TP6: copper test pads.', 'H1-H3: mounting holes.', '', 'Review factory pin-1 conventions,', 'centroids, polarity and rotations.', 'Use CPL and exact BOM together.', '', 'U1: WROOM-1U-N8, external antenna.', 'U10: TPS22950YBHR, not C variant.', 'LCD and battery fit after PCBA.', '', 'Native X right / Y up in CPL.', 'The PCB uses y down in this view.', 'PCB coordinate origin: (0, 0).']
        c.setFont('Helvetica', 9)
        for i, text in enumerate(notes): c.drawString(605, 489 - i * 14, text)
        c.setFont('Helvetica', 8)
        c.drawString(28, 38, f"Native PCB SHA-256: {info['native_board_sha256']}")
        c.drawString(28, 25, 'Engineering quotation drawing. Electrical, mechanical, RF, thermal and physical acceptance remain open.')
        c.showPage()
        c.setFont('Helvetica-Bold', 16)
        c.drawString(28, height - 30, f'{vendor.upper()} | Native placement index')
        c.setFont('Helvetica', 9)
        c.drawString(28, height - 47, '105 TOP-side placements. Millimetres. Absolute X right / Y up. Rotation is native KiCad; factory review required.')
        for i, row in enumerate(info['positions']):
            group, offset = divmod(i, 35)
            x, y = 28 + group * 269, height - 88 - offset * 13
            if offset == 0:
                c.setFont('Helvetica-Bold', 9)
                for dx, txt in [(0, 'Ref'), (55, 'X (mm)'), (115, 'Y (mm)'), (180, 'Rotation')]: c.drawString(x + dx, y + 17, txt)
            c.setFont('Helvetica', 8.5)
            c.drawString(x, y, row[0])
            c.drawRightString(x + 93, y, f'{row[1]:.4f}')
            c.drawRightString(x + 153, y, f'{row[2]:.4f}')
            c.drawRightString(x + 225, y, f'{row[3]:.1f}')
        c.setFont('Helvetica', 8)
        c.drawString(28, 25, 'Quotation only - not released for manufacture. Full-precision values are in the matching CPL CSV.')
        c.save()
        reader = PdfReader(dest)
        assert len(reader.pages) == 2
        extracted = reader.pages[0].extract_text().splitlines()
        assert set(fps) <= {line.strip().replace(' DNP', '') for line in extracted}
        result['vendors'][vendor] = {'output': str(dest.relative_to(ROOT)), 'sha256': sha(dest), 'pages': 2, 'labels': len(labels), 'native_pad_transforms_checked': sum(actual.values()), 'index_placements': len(info['positions'])}
    (OUT / 'assembly-drawing-check.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result['vendors']))


if __name__ == '__main__': main()
