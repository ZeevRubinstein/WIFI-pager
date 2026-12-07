"""Independently audit retained Wi-Fi/circuit runs, not just runner assertions."""
from pathlib import Path
import base64
import hashlib
import json
import sqlite3

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = ACTIVE.parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def main():
    checks = []
    reports = {}

    def check(case, name, ok, **details):
        checks.append(dict(case=case, check=name, passed=bool(ok), **details))

    protected = read(ACTIVE/'spi-fifo-review/protected-before.json')
    check('shared', 'Protected boards, firmware and earlier evidence unchanged',
          len(protected) == 508 and all(sha(ROOT/p) == h for p, h in protected.items()))
    check('shared', 'Peripheral adapter unchanged',
          (HERE/'bridge/src/environment.rs').read_bytes() ==
          (ACTIVE/'spi-fifo-review/bridge/src/environment.rs').read_bytes())
    coverage = read(ACTIVE/'passive-coverage.json')['included']

    def node(name):
        return '0' if name == 'GND' else 'n_'+name.replace('+', 'P').replace('-', '_').replace('~', '_').replace('{', '').replace('}', '').replace('(', '_').replace(')', '_')

    for case in ['wrong-psk', 'slot-ten']:
        tag = 'wifi-profiles-'+case
        run = ACTIVE/'runs'/tag
        private = ACTIVE/'private'/tag
        result = read(run/'result.json')
        contract = read(run/'contract.json')
        obs = read(run/'observations.json')
        events = read(run/'events.json')
        rows = [json.loads(x) for x in (run/'trace.jsonl').read_text().splitlines()]
        logs = [json.loads(x) for x in (run/'backend.jsonl').read_text().splitlines()]
        device = [x for x in logs if x['path'].startswith('/device/')]
        check(case, 'Run finished without exception', result['completed'] and not (run/'failure.json').exists())
        check(case, 'All execution inputs still match predeclared hashes',
              all(sha(ROOT/p) == h for p, h in contract['input_hashes'].items()))
        original = (ACTIVE.parent/'build/pager.bin').read_bytes()
        flashed = (private/'pager.bin').read_bytes()
        check(case, 'Only configuration NVS differs from actual firmware flash',
              len(original) == len(flashed) and original[:0x7e0000] == flashed[:0x7e0000]
              and original[0x7f0000:] == flashed[0x7f0000:]
              and flashed[0x7e0000:0x7f0000] == (private/'nvs.bin').read_bytes())
        config = json.loads((private/'config.json').read_text().rstrip('\0'))
        base_config = json.loads((ACTIVE/'private/config.json').read_text().rstrip('\0'))
        profiles = config['networks']
        ap = dict(item.split('=', 1) for item in (private/'ap.txt').read_text().strip().split(','))
        check(case, 'Backend URL, identity and CA are unchanged',
              {k: v for k, v in config.items() if k != 'networks'} ==
              {k: v for k, v in base_config.items() if k != 'networks'})
        target_index = 0 if case == 'wrong-psk' else 9
        check(case, 'Only designated profile names the available AP',
              [i for i, p in enumerate(profiles) if p['ssid'] == ap['ssid']] == [target_index])
        check(case, 'Supplied key is deliberately wrong or exactly matches as declared',
              (profiles[target_index]['password'] != ap['psk']) if case == 'wrong-psk'
              else (profiles[target_index]['password'] == ap['psk']))
        check(case, 'Exactly ten unique profiles supplied through NVS',
              len(profiles) == 10 and len({p['ssid'] for p in profiles}) == 10)
        # RAM is uninitialized before app startup; begin at the worker's Joining state.
        first = next(i for i, o in enumerate(obs) if o['state'] == 2)
        running = obs[first:]
        order, transitions = [], []
        for o in running:
            if not order or o['profile'] != order[-1]:
                order.append(o['profile']); transitions.append(o['t'])
        check(case, 'Running firmware selects only configured profile indices',
              all(0 <= o['profile'] < 10 for o in running))
        dwell = [b-a for a, b in zip(transitions, transitions[1:])]
        check(case, 'Failed profile dwell agrees with 8-second firmware timeout',
              bool(dwell) and all(7.7 <= value <= 8.4 for value in dwell), seconds=dwell)
        deck = [line.split() for line in (run/'actual-power.cir').read_text().splitlines()]
        expected = [[ref, node(p['pins']['1']), node(p['pins']['2']), p['value'].replace('M', 'meg').replace('H', '')] for ref, p in coverage.items()]
        check(case, 'All 77 native power/key passives retain nets and values',
              len(expected) == 77 and all(line in deck for line in expected))
        check(case, 'Both U4 supplies stay on native VBUS',
              all(abs(r['u4a_supply_v']-r['VBUS']) < 1e-6 and abs(r['u4b_supply_v']-r['VBUS']) < 1e-6 for r in rows))
        check(case, 'Battery supplies the entire run without USB charging',
              all(abs(r['VBUS']) < .001 and abs(r['usb_current_a']) < 1e-8 and r['battery_charge_a'] < 0 for r in rows))
        check(case, 'Monitored MCU and LCD supply bounds hold in these limited models',
              all(3 <= r['rail_min_v'] <= r['rail_max_v'] <= 3.6 and
                  2.5 <= r['lcd_min_v'] <= r['lcd_max_v'] <= 3.3 for r in rows))
        check(case, 'Both actual ADC channels continue converting',
              rows[-1]['battery_conversions'] > 100 and rows[-1]['vbus_conversions'] > 100)
        check(case, 'One initial MCU boot banner',
              (run/'serial.log').read_text().count('ESP-ROM:esp32s3-') == 1)
        if case == 'wrong-psk':
            check(case, 'Wrong key reaches handshake but never Ready or key-installed',
                  any(o['wpa'] == 'AwaitingMessage4' for o in running) and
                  all(o['state'] != 4 and o['wpa'] != 'Installed' for o in running))
            check(case, 'No device API request after wrong-password attempt', not device)
            check(case, 'Rejected first profile advances to second', order == [0, 1], order=order)
        else:
            check(case, 'Ten profiles visited in saved order', order == list(range(10)), order=order)
            ready = [o for o in running if o['state'] == 4]
            check(case, 'Ready observed only on tenth profile with installed handshake',
                  bool(ready) and all(o['profile'] == 9 and o['wpa'] == 'Installed' for o in ready))
            check(case, 'Device API responses authenticate and succeed', bool(device) and
                  all(x['status'] == 200 and x['actor'] == 'pager-active' for x in device))
            with sqlite3.connect(f'file:{ACTIVE/"private"/(tag+".sqlite")}?mode=ro', uri=True) as db:
                pages = db.execute('SELECT id,screens,answer,payload FROM pages').fetchall()
            check(case, 'Exactly one page and persisted Received reply', len(pages) == 1 and
                  pages[0][2] == 0 and json.loads(pages[0][3])['choices'][0] == 'Received')
            check(case, 'Exactly one actual device PUT stores reply',
                  sum(x['method'] == 'PUT' for x in device) == 1)
            for index in [0, 1]:
                bits = base64.b64decode(json.loads(pages[0][1])[index])
                count = 320*(240 if index == 0 else 209)
                expected_pixels = b''.join(b'\0\0' if bits[i//8] & (128 >> (i % 8)) else b'\xff\xff' for i in range(count))
                check(case, 'Actual SPI frame matches backend stored bitmap',
                      (run/f'frame-{index}.rgb565').read_bytes()[:count*2] == expected_pixels,
                      frame=index, pixels=count)
            latency = next(e['t'] for e in events if e['kind'] == 'frame-matched' and e['index'] == 0)-next(e['t'] for e in events if e['kind'] == 'page-created')
            check(case, 'Complete message arrives within five simulated seconds once connected', 0 < latency <= 5, seconds=latency)
        reports[case] = dict(simulated_s=result['simulated_s'], wall_s=result['wall_s'],
                             profile_order=order, profile_dwell_s=dwell)
    report = dict(status='LIMITED_PROFILE_INTEGRATION_PASS' if all(c['passed'] for c in checks) else 'FAILED',
                  runs=reports, passed=sum(c['passed'] for c in checks), total=len(checks), checks=checks,
                  limitations=['Virtual AP models MAC crypto offload; no over-air CCMP or full AP security validation.',
                               'Actual circuit nets retain limited U3/U8/U10 and other IC models.',
                               'No real RF, battery endurance, physical latency, restart or disconnect-recovery proof.'])
    (HERE/'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'checks'}, indent=2))
    for check_result in checks:
        if not check_result['passed']: print('FAIL', check_result)
    assert all(c['passed'] for c in checks)


if __name__ == '__main__':
    main()
