"""Narrow live regression for the post-acceptance USB argument whitelist."""
import json
import socket
from pathlib import Path
from validate import request, wait, ACTIVE

HERE = Path(__file__).resolve().parent
result = {'passed': False}
tag = None
try:
    state = request('/state')
    assert not state['running'] and not state['starting'], 'Do not interrupt an active user session'
    tag = request('/start', {})['session']
    wait('native worker starts', lambda s: s['running'])
    ack = request('/usb', {'attached': True, 'action': 'stop', 'id': 999})
    assert ack['id'] != 999 and ack['attached'] is True, ack
    state = wait('USB request cannot replace action or ID', lambda s:
                 s['running'] and s['sample']['attached'] and s['sample']['u4a_supply_v'] > 4)
    result = {'passed': True, 'session': tag, 'ack': ack,
              'simulated_s': state['sample']['simulated_s'],
              'scope': 'Live input-whitelist regression only; full message acceptance is validation.json.'}
finally:
    if tag:
        request('/stop', {})
        state = request('/state')
        receipt = json.loads((ACTIVE/'private'/tag/'cleanup.json').read_text())
        with socket.socket() as sock:
            sock.settimeout(2)
            port_closed = sock.connect_ex(('127.0.0.1', 18443)) != 0
        result['cleanup'] = receipt
        result['backend_port_closed'] = port_closed
        result['passed'] = (result['passed'] and not state['running'] and not state['starting']
                            and receipt['inputs_unchanged'] and receipt['normal_stop']
                            and all(p['returncode'] is not None for p in receipt['children']) and port_closed)
    (HERE/'control-validation.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2), flush=True)
    assert result['passed'], result
