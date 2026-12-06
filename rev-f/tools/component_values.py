"""Read exact resistor selections and their documented engineering envelopes."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SELECTIONS = ROOT/'rev-f/assembly/passive-selections.json'


def number(value):
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([Mkmunp]?)(?:H)?', value)
    assert match, ('unrecognized component value', value)
    return float(match[1])*{'':1,'M':1e6,'k':1e3,'m':1e-3,'u':1e-6,'n':1e-9,'p':1e-12}[match[2]]


def resistor_bounds(root):
    selected = {ref: part for part in json.loads(SELECTIONS.read_text())['parts']
                for ref in part['designators'] if ref.startswith('R')}
    bounds = {}
    for component in root.findall('./components/comp'):
        ref = component.get('ref')
        if not ref.startswith('R'):
            continue
        part = selected[ref]
        assert component.findtext('value') == part['value'], ('selected resistor value mismatch', ref)
        assert component.findtext('footprint') == part['footprint'], ('selected resistor package mismatch', ref)
        assert component.findtext('./fields/field[@name="MPN"]') == part['mpn'], ('selected resistor MPN mismatch', ref)
        nominal = number(part['value'])
        tolerance = part['engineering_tolerance_fraction']
        assert 0 < tolerance < .1, ('invalid analysis envelope', ref)
        bounds[ref] = {'nominal': nominal, 'low': nominal*(1-tolerance),
                       'high': nominal*(1+tolerance), 'tolerance': tolerance}
    return bounds
