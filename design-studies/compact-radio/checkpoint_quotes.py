#!/usr/bin/env python3
"""Bind quotation evidence to native design and observed supplier selections."""
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QUOTE = HERE / 'quotes/2026-12-04-direct'
OUT = ROOT / 'verify/runs/2026-12-04-compact-quotes'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text())


def check_ui(observed, parts):
    expected = {','.join(p['designators']): p for p in parts}
    assert len(observed['rows']) == len(expected) == 49
    seen, total = set(), Decimal('0')
    for refs, mpn, code, qty, cost in observed['rows']:
        assert refs in expected and refs not in seen, ('Unexpected/duplicate UI row', refs)
        seen.add(refs)
        p = expected[refs]
        assert (mpn, code) == (p['mpn'], p['quote_jlc_code']), ('UI part mismatch', refs)
        assert qty >= p['quantity_for_five'], ('UI quantity below placement requirement', refs)
        assert Decimal(cost) > 0
        if refs not in observed['unselected_refs']:
            total += Decimal(cost)
    assert observed['unselected_refs'] == ['U4']
    assert total == Decimal('111.6956')
    return total


def main():
    evidence, historical = {}, {}

    def bind(path, expected=None):
        actual = sha(path)
        assert expected is None or actual == expected, ('Changed evidence', str(path))
        evidence[str(path.relative_to(ROOT))] = actual

    # Previous tests are not rerun. Verify their engineering inputs remain the
    # exact checked bytes; four intentionally updated root docs are snapshots.
    prior_path = ROOT / 'verify/runs/2026-12-04-compact-supply/report.json'
    prior = load(prior_path)
    root_docs = {'CODEX-HANDOVER.md', 'README.md', 'SOURCING-STATUS.md', 'ENGINEERING-PLAN.md'}
    for rel, digest in prior['evidence_hashes'].items():
        if rel in root_docs:
            path = QUOTE / 'source-snapshot' / rel
            historical[rel] = str(path.relative_to(ROOT))
        else:
            path = ROOT / rel
        bind(path, digest)
    bind(prior_path)
    package = load(QUOTE / 'package-check.json')
    assert package['status'] == 'compact_quote_package_readback_pass'
    for rel, digest in package['input_hashes'].items():
        bind(ROOT / rel, digest)
    old_package = load(QUOTE / 'source-snapshot/package-check.json')
    for vendor, data in package['reports'].items():
        assert data['files'] == old_package['reports'][vendor]['files'], 'Uploaded bytes rewritten by checker'
        for rel, digest in data['files'].items():
            bind(ROOT / rel, digest)
    for filename in ['package-check.json', 'quote-data.json', 'spreadsheet-check.json', 'assembly-drawing-check.json',
                     'jlc-ui-parts.json', 'vendor-status.json', 'supplier-followup-drafts.txt', 'continuation.txt']:
        bind(QUOTE / filename)
    bind(QUOTE / 'source-snapshot/package-check.json')
    bind(QUOTE / 'source-snapshot/check_quotes.py', old_package['input_hashes']['design-studies/compact-radio/check_quotes.py'])
    data = load(QUOTE / 'quote-data.json')
    ui = load(QUOTE / 'jlc-ui-parts.json')
    subtotal = check_ui(ui, data['parts'])
    faults = []
    for label, col, value in [('wrong module', 1, 'ESP32-S3-MINI-1-N8'), ('wrong JLC code', 2, 'C2064695'), ('quantity short', 3, 4)]:
        wrong = copy.deepcopy(ui)
        row = next(r for r in wrong['rows'] if r[0] == 'U1')
        row[col] = value
        try:
            check_ui(wrong, data['parts'])
        except AssertionError:
            faults.append(label)
        else:
            raise AssertionError('Injected UI fault not detected: ' + label)
    status = load(QUOTE / 'vendor-status.json')
    assert not status['release_ready'] and not status['paid'] and not status['complete_delivered_quotes_received']
    assert Decimal(status['jlcpcb']['selected_parts_USD']) == subtotal
    assert Decimal(status['jlcpcb']['pcb_USD']) + subtotal == Decimal(status['jlcpcb']['pcb_plus_selected_parts_USD'])
    assert Decimal(status['pcbway']['pcb_USD']) + Decimal(status['pcbway']['assembly_service_USD']) == Decimal(status['pcbway']['subtotal_USD'])
    for rel in root_docs:
        bind(ROOT / rel)
    bind(Path(__file__))
    report = {
        'status': 'compact_quote_checkpoint_pass', 'release_ready': False,
        'complete_delivered_quotes_received': False,
        'native_design_changed': False, 'firmware_or_mechanical_outputs_changed': False,
        'scope': 'Local package integrity, preserved prior engineering evidence, and recorded UI catalog/quantity/cost parity. Not supplier stock reservation, factory acceptance, physical validation or a complete quote.',
        'JLC_UI_lines_checked': 49, 'JLC_UI_selected_lines': 48, 'JLC_UI_shortage': ['U4'],
        'JLC_UI_selected_parts_USD': str(subtotal), 'UI_faults_detected': faults,
        'previous_uploads_preserved': package['previous_uploads_preserved'],
        'new_quote_files_preserved': sum(len(v['files']) for v in package['reports'].values()),
        'historical_root_documents': historical,
        'evidence_hashes': evidence,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ['evidence_hashes', 'historical_root_documents']}))
    print('Evidence files:', len(evidence))


if __name__ == '__main__':
    main()
