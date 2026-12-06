#!/usr/bin/env python3
"""Apply verified schematic values/MPNs to copies of both connected boards."""
import hashlib
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
import pcbnew as pcb

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'component-integration'
BEFORE = ROOT/'verify/runs/2026-12-04-component-integration/before'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    WORK.mkdir(exist_ok=True)
    manifest = json.loads((BEFORE/'manifest.json').read_text())
    netlist = EDA/'display-integrated.net.xml'
    components = {c.get('ref'): c for c in ET.parse(netlist).findall('./components/comp')}
    for vendor in ['jlc', 'pcbway']:
        source = EDA/('Pager-F-complete-'+vendor+'-candidate.kicad_pcb')
        assert sha(source) == manifest['files'][str(source.relative_to(ROOT))]
        target = EDA/('Pager-F-components-'+vendor+'-candidate.kicad_pcb')
        board = pcb.LoadBoard(str(source))
        changes = []
        for fp in board.GetFootprints():
            ref = fp.GetReference()
            if ref not in components:
                assert ref.startswith('H'), ('unexpected non-schematic footprint', ref)
                continue
            c = components[ref]
            ident = fp.GetFPID()
            assert str(ident.GetLibNickname())+':'+str(ident.GetLibItemName()) == c.findtext('footprint'), ref
            value, mpn = c.findtext('value'), c.findtext('./fields/field[@name="MPN"]')
            field = fp.GetFieldByName('MPN')
            assert field and mpn
            if (fp.GetValue(), field.GetText()) != (value, mpn):
                changes.append({'ref': ref, 'old_value': fp.GetValue(), 'value': value,
                                'old_MPN': field.GetText(), 'MPN': mpn})
                fp.SetValue(value)
                field.SetText(mpn)
        pcb.SaveBoard(str(target), board)
        for suffix in ['.kicad_pro', '.kicad_dru']:
            shutil.copy2(source.with_suffix(suffix), target.with_suffix(suffix))
        report = {'status': 'component_fields_updated_independent_check_required',
                  'vendor': vendor, 'release_ready': False, 'changes': sorted(changes, key=lambda x:x['ref']),
                  'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in
                                   [source, netlist, Path(__file__), BEFORE/'manifest.json']},
                  'output_hashes': {str(p.relative_to(ROOT)): sha(p) for p in
                                    [target, target.with_suffix('.kicad_pro'), target.with_suffix('.kicad_dru')]}}
        (WORK/(vendor+'-build.json')).write_text(json.dumps(report, indent=2)+'\n')
        print(vendor, len(changes), 'component fields updated')


if __name__ == '__main__':
    main()
