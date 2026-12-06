"""Isolate exact TABLE interpolation, preserving the native-bank failures.

This tests a simulator translation hypothesis, not hardware acceptance. No
rounding, added parasitics, modified load, startup assist or tolerance sweep.
Manufacturer model text and generated derivatives stay local and ignored.
"""
from pathlib import Path
import hashlib
import json
import re
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = HERE.parents[4]
OUT = HERE / 'rail-bank/table-exact'
sys.path.insert(0, str(ACTIVE))
sys.path.insert(0, str(ACTIVE.parent))
from table_port import port_tables, statements
from circuit import Spice


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def number(value):
    match = re.fullmatch(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf]?)', value.lower())
    assert match, value
    return float(match[1]) * {'': 1, 't': 1e12, 'g': 1e9, 'meg': 1e6,
                             'k': 1e3, 'm': 1e-3, 'u': 1e-6,
                             'n': 1e-9, 'p': 1e-12, 'f': 1e-15}[match[2]]


def main():
    assert not OUT.exists(), 'Retain any prior preparation; do not overwrite it'
    OUT.mkdir()
    original = ACTIVE / 'models/TPS63000_TRANS.lib'
    raw = original.read_bytes()
    translated, tables = port_tables(raw, smoothing=0)
    assert len(tables) == 7
    assert translated.count('PARAMS: PARAMS:') == 5
    translated = translated.replace('PARAMS: PARAMS:', 'PARAMS:')
    model = OUT / 'TPS63000-exact-tables.lib'
    model.write_text(translated)

    # Check the exact generated TABLE equations independently with numpy.interp.
    # Both signs of each output, knot neighborhoods, interior points and clamps
    # are exercised. No native rounded TABLE result is used as the oracle.
    library = []
    deck = ['Exact U3 TABLE translation DC semantics',
            f'.include "{OUT / "table-semantics.lib"}"']
    for i, table in enumerate(tables):
        points = ' '.join(f'({x},{y})' for x, y in table['pairs'])
        source = f'{table["name"][0]}table out 0 TABLE {{V(control)}} ({points})\n'
        port, found = port_tables(source.encode(), smoothing=0)
        assert len(found) == 1
        library += [f'.subckt table{i} control out', port, '.ends']
        deck += [f'Vin{i} in{i} 0 0', f'Xt{i} in{i} out{i} table{i}', f'R{i} out{i} 0 1']
    # ps mode translates included libraries, as in the real model run; it does
    # not translate inline PSpice IF functions in an otherwise native deck.
    (OUT / 'table-semantics.lib').write_text('\n'.join(library) + '\n')
    deck += ['.save all', '.end']
    (OUT / 'table-semantics.cir').write_text('\n'.join(deck) + '\n')
    spice = Spice()
    spice.load('\n'.join(deck))
    checks = []
    for i, table in enumerate(tables):
        xy = np.array([[number(x), number(y)] for x, y in table['pairs']])
        xs, ys = xy.T
        assert np.all(np.diff(xs) > 0)
        probes = list(xs) + [xs[0] - (xs[1] - xs[0]), xs[-1] + (xs[-1] - xs[-2])]
        for a, b in zip(xs, xs[1:]):
            probes += list(np.linspace(a, b, 13)[1:-1])
            probes += [a + (b-a)*1e-8, b - (b-a)*1e-8]
        tolerance = max(1e-13, np.max(np.abs(ys))*1e-9)
        for x in probes:
            spice.cmd(f'alter Vin{i} = {x:.17g}')
            spice.cmd('op')
            measured = spice.voltage(f'out{i}') * (-1 if table['name'].startswith('G') else 1)
            expected = float(np.interp(x, xs, ys))
            checks.append({'table': table['name'], 'input': float(x), 'expected': expected,
                           'measured': measured, 'tolerance': float(tolerance),
                           'passed': bool(abs(measured-expected) <= tolerance)})
            spice.cmd('destroy all')
    semantics = {'scope': 'DC TABLE interpolation only, not dynamic whole-IC equivalence',
                 'tables': len(tables), 'checks': checks,
                 'passed': all(x['passed'] for x in checks), 'model_sha256': sha(model),
                 'translator_sha256': sha(ACTIVE / 'table_port.py')}
    (OUT / 'table-semantics.json').write_text(json.dumps(semantics, indent=2) + '\n')
    (OUT / 'table-semantics.log').write_text('\n'.join(spice.lines))
    assert semantics['passed'], 'Do not run a dynamically unqualified translation'

    parent = HERE / 'rail-bank'
    contract = json.loads((parent / 'contract.json').read_text())
    contract.update(model='Exact clamped linear TABLE interpolation; five duplicate PARAMS tokens removed; no other equations changed',
                    model_sha256=sha(model), model_filename=model.name,
                    original_model_sha256=sha(original),
                    hypothesis='Does eliminating ngspice implicit TABLE rounding resolve the native-bank failures?',
                    semantic_qualification_sha256=sha(OUT / 'table-semantics.json'),
                    parent_contract_sha256=sha(parent / 'contract.json'))
    contract['limits_of_inference'].append('Static TABLE checks do not prove original PSpice dynamic behavior or numerical convergence.')
    for case in contract['cases']:
        old = (parent / (case['name'] + '.cir')).read_text()
        new = old.replace(str(parent / 'TPS63000-syntax-only.lib'), str(model))
        assert new != old and new.replace(str(model), str(parent / 'TPS63000-syntax-only.lib')) == old
        (OUT / (case['name'] + '.cir')).write_text(new)
    (OUT / 'contract.json').write_text(json.dumps(contract, indent=2) + '\n')
    runner = (HERE / 'run_case.py').read_text().replace('str(HERE.parents[1])', 'str(HERE.parents[3])')
    runner = runner.replace("'TPS63000-syntax-only.lib'", repr(model.name))
    (OUT / 'run_case.py').write_text(runner)
    (OUT / 'run_all.py').write_bytes((HERE / 'run_all.py').read_bytes())
    paths = [original, model, Path(__file__), ACTIVE/'table_port.py', OUT/'contract.json',
             OUT/'table-semantics.json', OUT/'run_case.py', OUT/'run_all.py']
    paths += [OUT/(x['name']+'.cir') for x in contract['cases']]
    (OUT/'input-preflight.json').write_text(json.dumps({
        'scope': 'Exact TABLE port preflight; parent deck unchanged except include path',
        'input_hashes': {str(p.relative_to(ROOT)): sha(p) for p in paths}}, indent=2)+'\n')
    print(json.dumps({'tables': len(tables), 'static_checks': len(checks),
                      'all_passed': semantics['passed'], 'dynamic_cases_prepared': len(contract['cases'])}))


if __name__ == '__main__':
    main()
