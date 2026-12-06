import {createHash, timingSafeEqual} from 'node:crypto';
import {readFileSync} from 'node:fs';

const digest = value => createHash('sha256').update(value).digest();
const validToken = value => typeof value === 'string' && value.length >= 20 && value.length <= 512 && !/\s/.test(value);
const validId = value => typeof value === 'string' && /^[a-z0-9][a-z0-9-]{0,39}$/.test(value);

export function createIdentity(caller, devices, defaultDeviceId = null) {
  if (!validToken(caller)) throw Error('CALLER_TOKEN must contain 20–512 characters without whitespace');
  if (!Array.isArray(devices) || !devices.length || devices.length > 100) throw Error('Configure 1–100 devices');
  const ids = new Set(), tokens = new Set([caller]);
  const entries = devices.map(entry => {
    if (!entry || !validId(entry.id) || ids.has(entry.id)) throw Error('Device IDs must be unique lowercase slugs of 1–40 characters');
    if (!validToken(entry.token) || tokens.has(entry.token)) throw Error('Every device needs a distinct secret, different from CALLER_TOKEN');
    ids.add(entry.id); tokens.add(entry.token);
    return {id: entry.id, digest: digest('Bearer ' + entry.token)};
  });
  if (defaultDeviceId !== null && !ids.has(defaultDeviceId)) throw Error('Default device is not configured');
  const callerDigest = digest('Bearer ' + caller);
  return {
    ids: Object.freeze([...ids]), defaultDeviceId,
    hasDevice: id => ids.has(id),
    authenticate(authorization, deviceRoute) {
      const supplied = digest(typeof authorization === 'string' ? authorization : '');
      if (!deviceRoute) return timingSafeEqual(supplied, callerDigest) ? {role: 'caller'} : null;
      let id = null;
      for (const entry of entries) if (timingSafeEqual(supplied, entry.digest)) id = entry.id;
      return id === null ? null : {role: 'device', id};
    },
  };
}

export function loadIdentity(env = process.env) {
  if (env.DEVICES_FILE && env.DEVICE_TOKEN) throw Error('Use DEVICES_FILE or legacy DEVICE_TOKEN, not both');
  if (env.DEVICES_FILE) {
    let devices;
    try { devices = JSON.parse(readFileSync(env.DEVICES_FILE, 'utf8')); }
    catch { throw Error('Cannot read DEVICES_FILE as JSON'); }
    return createIdentity(env.CALLER_TOKEN, devices);
  }
  // Explicit upgrade compatibility for the inherited single-pager deployment.
  return createIdentity(env.CALLER_TOKEN, [{id: 'pager-1', token: env.DEVICE_TOKEN}], 'pager-1');
}
