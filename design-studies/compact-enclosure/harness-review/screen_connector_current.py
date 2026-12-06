"""Read existing circuit evidence; do not run or alter firmware/PCB/simulator.

The sensitivity calculation is a power balance, not a silicon or pack model.
It cannot establish a connector rating pass, battery cutoff or hardware fault.
"""
from pathlib import Path
import hashlib
import json
import math
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ACTIVE = ROOT / 'simulation/coupled-evaluation/actual-board/active-loads'
inputs = {}


def read(path):
    data = path.read_bytes()
    inputs[str(path.relative_to(ROOT))] = hashlib.sha256(data).hexdigest()
    return data.decode()


manifest = json.loads((ACTIVE / 'evidence-manifest.json').read_text())
read(ACTIVE / 'evidence-manifest.json')
recorded = []
for tag in ['cycles-5000us-50us-trap', 'battery-only-5000us-50us-trap',
            'cycles-2500us-25us-trap']:
    path = ACTIVE / 'runs' / tag / 'trace.jsonl'
    rows = [json.loads(s) for s in read(path).splitlines()]
    recorded.append(dict(run=tag, samples=len(rows),
                         discharge_sample_max_a=-min(r['battery_charge_a'] for r in rows),
                         charge_sample_max_a=max(0, max(r['battery_charge_a'] for r in rows))))
stress = []
for tag in ['active-stress-50us-trap', 'active-stress-25us-trap']:
    data = json.loads(read(ACTIVE / 'qualification' / (tag + '.json')))
    if not data['completed']:
        raise RuntimeError('Incomplete source stress run: ' + tag)
    stress.append(dict(run=tag, sampled_phases=len(data['rows']),
                       discharge_sample_max_a=-min(r['battery_charge_a'] for r in data['rows'])))

for name, digest in list(inputs.items()):
    if name.endswith('evidence-manifest.json'):
        continue
    if manifest.get(name) != digest:
        raise RuntimeError('Existing simulation evidence changed: ' + name)

net = ET.fromstring(read(ROOT / 'design-studies/compact-radio/electronics/integrated.net.xml'))
parts = {n.get('ref'): n for n in net.findall('./components/comp')}
if parts['R20'].findtext('value') != '3.65k' or parts['U2'].findtext('value') != 'BQ24074RGTR':
    raise RuntimeError('Charger assumptions no longer match the actual export')

expected = {'jlc': 'c940b2de37539f62fca2e282671130d3b91a122d86dfdffde184d4df2e8f8379',
            'pcbway': '7f19119323972dc0605799c7471bb73d8ad1c8a7b278b348393ac2a13b7b190d'}
for vendor, digest in expected.items():
    path = ROOT / f'design-studies/compact-radio/electronics/Pager-Compact-direct-{vendor}.kicad_pcb'
    read(path)
    if inputs[str(path.relative_to(ROOT))] != digest:
        raise RuntimeError('Quoted PCB bytes changed: ' + vendor)

for rel in ['references/shortlist/BQ24074.pdf',
            'simulation/coupled-evaluation/actual-board/active-loads/models/active.lib',
            'simulation/coupled-evaluation/actual-board/active-loads/stress_active.py',
            'simulation/coupled-evaluation/actual-board/active-loads/model-status.json',
            'firmware/src/power_monitor.cpp', 'firmware/src/main.cpp']:
    p = ROOT / rel
    inputs[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
for name in ['JST-KR-20261206.pdf', 'JST-SR-SZ-20261206.pdf']:
    p = HERE / 'sources' / name
    inputs[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()

# TI SLUS810N p13: K_ISET = 797/890/975 Aohm. R20=3.65k actual.
# 1% here is initial resistor tolerance only, not a full lifetime allowance.
charge = dict(nominal_a=890/3650, min_initial_a=797/(3650*1.01),
              max_initial_a=975/(3650*.99), resistor_ohm=3650,
              resistor_initial_tolerance=.01,
              scope='Specified fast-charge factor and initial R tolerance; no full lifetime/thermal/inrush bound')

# Same simultaneous load assumptions as stress_active.py, explicitly not
# measured maxima. Feed LDO logic/buffer loads from 3V3; motor Rmin=28ohm.
load_a = .355 + .100 + .003 + .05943*1.5 + .001 + 3.3/28
power_w = 3.3*load_a
rows = []
for ocv in [3.0, 3.2, 3.4, 4.2]:
    for efficiency in [.8, .85, .9]:
        series_r = .25+.05  # Assumed battery resistance + functional U2 path.
        input_w = power_w/efficiency
        disc = ocv**2-4*series_r*input_w
        current = (ocv-math.sqrt(disc))/(2*series_r) if disc >= 0 else None
        rows.append(dict(cell_ocv_v=ocv, efficiency=efficiency,
                         assumed_series_r_ohm=series_r, battery_a=current,
                         above_candidate_1a=current is None or current > 1))

result = dict(status='NOT QUALIFIED: 1A battery connector candidate requires further evidence',
              recorded_firmware_scenarios=recorded, recorded_stress_phases=stress,
              charge_setting=charge,
              sensitivity=dict(rail_v=3.3, load_a=load_a, power_w=power_w, rows=rows,
                               equation='I*(Vcell-I*Rseries)=P3V3/efficiency',
                               scope='Hypothetical battery/efficiency sensitivity, not new circuit simulation or a guaranteed hardware maximum'),
              j2_bias=dict(typical_a=75e-6, datasheet_max_a=78e-6,
                           scope='U2 TS bias only; excludes U4 input leakage, contamination and fault conditions'),
              limitations=['Traces sample current at coupling points; they do not bound every transient or inrush.',
                           'Existing regulator model assumes 90% efficiency; actual low-cell behavior and losses remain unqualified.',
                           'Battery protection/cutoff and usable low-cell boundary remain unselected.',
                           'Production ADC task measures voltage; no battery load-shedding guarantee is established.',
                           'Connector/wire temperature rise, termination, polarity, tolerance and mechanical clearance remain unqualified.'],
              source_sha256=inputs)
(HERE / 'connector-current-screen.json').write_text(json.dumps(result, indent=2)+'\n')
out = ['Connector candidate current screen - 6 December 2026', '', result['status'], '',
       'No PCB, firmware, circuit model or prior simulation result changed.',
       'This re-reads preserved actual-firmware traces, then adds a separate analytical sensitivity.', '',
       'RECORDED RESULTS (MODELED, SAMPLED; NOT HARDWARE MAXIMA)']
out += [f"{r['run']}: discharge {r['discharge_sample_max_a']*1000:.2f} mA; charge {r['charge_sample_max_a']*1000:.2f} mA; {r['samples']} samples."
        for r in recorded]
out += [f"{r['run']}: largest saved phase discharge {r['discharge_sample_max_a']*1000:.2f} mA."
        for r in stress]
out += ['', f"Actual R20=3.65kohm: nominal fast charge {charge['nominal_a']*1000:.2f} mA; factor plus initial 1% resistor range {charge['min_initial_a']*1000:.2f}..{charge['max_initial_a']*1000:.2f} mA.",
        'Source: TI SLUS810N page 13, visually inspected. Not a full aging or transient current bound.', '',
        'LOW-CELL SENSITIVITY (NOT A NEW CIRCUIT SIMULATION)',
        f'Assumed simultaneous 3V3 demand {load_a*1000:.2f} mA / {power_w:.4f} W.',
        'Includes 355mA TX, 100mA LCD logic, 3mA buffer, 59.43mA LEDs at 1.5 input ratio plus 1mA, stalled 28ohm motor.',
        'Cell/path series resistance is assumed 0.30ohm. Connector/cable losses and other quiescent loads are omitted.',
        'These are scenarios, not manufacturer-guaranteed load/efficiency/pack limits.']
out += [f"Cell {r['cell_ocv_v']:.1f}V, efficiency {r['efficiency']*100:.0f}%: {r['battery_a']*1000:.2f} mA{' > candidate 1A rating' if r['above_candidate_1a'] else ''}."
        for r in rows]
out += ['', 'DECISION: do not approve the 1A KR candidate from the earlier 657mA trace peak alone.',
        'The 3.0V/80% scenario exceeds 1A. This does not prove an actual overload; it exposes an unqualified operating corner.',
        'The SR temperature-sensor candidate carries U2 TS bias of nominal 75uA (78uA datasheet maximum), plus unqualified leakage/fault contributions.', '',
        'REMAINING LIMITATIONS']+result['limitations']
(HERE / 'connector-current-screen.txt').write_text('\n'.join(out)+'\n')
print(json.dumps(dict(recorded_peak_a=max(r['discharge_sample_max_a'] for r in recorded),
                      stress_sample_peak_a=max(r['discharge_sample_max_a'] for r in stress),
                      charge=charge, sensitivity_above_1a=[r for r in rows if r['above_candidate_1a']],
                      source_hashes=len(inputs)), indent=2))
