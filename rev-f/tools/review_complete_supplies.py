#!/usr/bin/env python3
"""Carry supply-width and selected-path review onto the USB-first complete layout."""
import hashlib
import json
from pathlib import Path
import pcbnew as pcb
from check_power_routes import width_inventory, path_metrics

ROOT = Path(__file__).resolve().parents[2]
EDA = ROOT/'rev-f/electronics'
WORK = EDA/'routing-work/usb/full/complete'


def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    for vendor in ['jlc', 'pcbway']:
        source = EDA/('Pager-F-complete-'+vendor+'-candidate.kicad_pcb')
        proof_path = WORK/(vendor+'-check.json'); proof = json.loads(proof_path.read_text())
        assert proof['status'] == 'full_native_connectivity_and_DRC_pass_review_pending'
        for category in ['input_hashes', 'output_hashes']:
            for f, h in proof[category].items(): assert digest(ROOT/f) == h, ('Stale complete board', f)
        board = pcb.LoadBoard(str(source)); widths, flagged = width_inventory(board); paths = path_metrics(board)
        for section in flagged:
            section['selected_paths'] = [p['from']+' -> '+p['to'] for p in paths if section['uuid'] in p['trace_uuids']]
        report = {'status': 'supply_review_required_after_USB_first_reroute', 'release_ready': False,
            'vendor': vendor, 'widths': widths, 'selected_paths': paths, 'flagged_segments': flagged,
            'scope': 'Widths and whole-item connected path metrics only; no current, drop, thermal or physical acceptance',
            'review_trigger': 'Individual selected supply/load segment narrower than 0.30 mm and longer than 2 mm; not a current rating',
            'prior_widening_applies': False,
            'next': 'Qualify exact capacitor/resistor packages, then widen/shorten the resulting main supply paths and calculate load/drop margins before CAM release',
            'input_hashes': {str(p.relative_to(ROOT)): digest(p) for p in [source, proof_path, Path(__file__), ROOT/'rev-f/tools/check_power_routes.py']}}
        (WORK/(vendor+'-supply-review.json')).write_text(json.dumps(report, indent=2)+'\n')
        print(vendor, 'flagged long narrow supply/load segments:', len(flagged))


if __name__ == '__main__': main()
