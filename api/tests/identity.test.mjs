import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createIdentity, loadIdentity} from '../identity.mjs';

const caller = 'test-caller-not-a-real-secret';
const devices = Array.from({length: 5}, (_, i) => ({id: `pager-${i+1}`, token: `test-device-${i+1}-not-a-real-secret`}));
test('five credentials select five identities and cannot cross caller/device roles', () => {
  const identity = createIdentity(caller, devices);
  assert.equal(identity.defaultDeviceId, null);
  for (const device of devices) {
    assert.deepEqual(identity.authenticate('Bearer '+device.token, true), {role: 'device', id: device.id});
    assert.equal(identity.authenticate('Bearer '+device.token, false), null);
  }
  assert.deepEqual(identity.authenticate('Bearer '+caller, false), {role: 'caller'});
  for (const wrong of ['Bearer '+caller, '', undefined, ['Bearer '+devices[0].token], 'Bearer wrong']) {
    assert.equal(identity.authenticate(wrong, true), null);
  }
  assert(!JSON.stringify(identity).includes(caller));
  assert(!JSON.stringify(identity).includes(devices[0].token));
});
test('ambiguous credentials and device IDs fail at startup', () => {
  for (const invalid of [[], [devices[0], devices[0]], [{...devices[0], token: caller}],
    [{...devices[0], token: 'short'}], [{...devices[0], token: 'long secret with spaces'}],
    [devices[0], {...devices[1], token: devices[0].token}], [{...devices[0], id: '../pager'}]]) {
    assert.throws(() => createIdentity(caller, invalid));
  }
});
test('fleet file loading and explicit legacy mode', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pager-identity-'));
  try {
    const file = join(dir, 'devices.json');
    writeFileSync(file, JSON.stringify(devices), {mode: 0o600});
    assert.deepEqual(loadIdentity({CALLER_TOKEN: caller, DEVICES_FILE: file}).ids, devices.map(d => d.id));
    assert.equal(loadIdentity({CALLER_TOKEN: caller, DEVICE_TOKEN: devices[0].token}).defaultDeviceId, 'pager-1');
    assert.throws(() => loadIdentity({CALLER_TOKEN: caller, DEVICES_FILE: file, DEVICE_TOKEN: devices[0].token}));
    writeFileSync(file, '{bad-json-with-secret');
    assert.throws(() => loadIdentity({CALLER_TOKEN: caller, DEVICES_FILE: file}), /Cannot read DEVICES_FILE as JSON/);
  } finally {rmSync(dir, {recursive: true, force: true});}
});
