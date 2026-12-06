// Real HTTP/process/SQLite/CoreText integration for five independent pagers.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtempSync, writeFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';
import {setTimeout as sleep} from 'node:timers/promises';

const dir = mkdtempSync(join(tmpdir(), 'pager-fleet-'));
const caller = 'test-caller-not-a-real-credential';
const devices = Array.from({length:5}, (_, i) => ({id:`pager-${i+1}`, token:`test-device-${i+1}-not-a-real-credential`}));
const file = join(dir, 'devices.json');
const payload = {title:'Message', body:'Allow access? האם לאפשר גישה?', choices:['Allow / אפשר','Deny / דחה']};
let processHandle, base;
function saveDevices(list) {writeFileSync(file, JSON.stringify(list), {mode:0o600});}
async function boot() {
  processHandle = spawn(process.execPath, ['api/server.ts'], {env:{...process.env,
    PORT:'0', BIND:'127.0.0.1', DB:join(dir,'pages.db'), CALLER_TOKEN:caller, DEVICES_FILE:file,
    DEVICE_TOKEN:'', TLS_CERT:'', TLS_KEY:'', LEGACY_DEVICE_ID:''}, stdio:['ignore','pipe','pipe']});
  let stdout = '', stderr = '';
  processHandle.stderr.on('data', chunk => {stderr += chunk;});
  await new Promise((resolve,reject) => {
    const timer = setTimeout(() => reject(Error('Service startup timeout: '+stderr)), 10000);
    const fail = code => {clearTimeout(timer); reject(Error('Service exited '+code+': '+stderr));};
    processHandle.once('exit', fail);
    processHandle.stdout.on('data', chunk => {
      stdout += chunk;
      for (const line of stdout.split('\n')) {
        try {
          const event = JSON.parse(line);
          if (event.event === 'listening') {
            base = `http://127.0.0.1:${event.address.port}`;
            clearTimeout(timer); processHandle.off('exit', fail); resolve();
          }
        } catch {}
      }
    });
  });
}
async function stop(signal = 'SIGTERM') {
  if (!processHandle || processHandle.exitCode !== null || processHandle.signalCode !== null) return;
  const finished = once(processHandle, 'exit'); processHandle.kill(signal); await finished;
}
async function request(path, {method='GET', token=caller, body, key, raw} = {}) {
  return fetch(base+path, {method, signal:AbortSignal.timeout(5000),
    headers:{Authorization:'Bearer '+token, 'Content-Type':'application/json', ...(key ? {'Idempotency-Key':key} : {})},
    body:raw ?? (body === undefined ? undefined : JSON.stringify(body))});
}
async function create(deviceId, key, changes = {}) {
  for (let attempt=0; attempt<50; attempt++) {
    const response = await request('/pages', {method:'POST', body:{...payload, deviceId, ...changes}, key});
    if (response.status !== 503) return {code:response.status, ...await response.json()};
    assert.equal(response.headers.get('retry-after'), '1');
    await response.arrayBuffer(); await sleep(25);
  }
  throw Error('Renderer did not become available');
}
async function next(device) {return (await request('/device/next', {token:device.token})).json();}
const replyPath = id => `/device/pages/${id}/reply`;
const framePath = id => `/device/pages/${id}/screens/0`;

try {
  saveDevices(devices); await boot();
  assert.deepEqual(await (await request('/devices')).json(), {devices:devices.map(d => ({id:d.id}))});
  assert.equal((await request('/devices', {token:devices[0].token})).status, 401);
  assert.equal((await request('/device/next')).status, 401);
  assert.equal((await request('/pages', {method:'POST', body:payload})).status, 400);
  assert.equal((await create('unknown', 'unknown')).code, 400);
  assert.equal((await request('/pages', {method:'POST', raw:'{', token:caller})).status, 400);
  assert.equal((await request('/pages', {method:'POST', raw:'x'.repeat(16385)})).status, 413);

  // Identical idempotency keys can be used independently for different recipients.
  const first = await Promise.all(devices.map(d => create(d.id, 'first')));
  assert(first.every(r => r.code === 201)); assert.equal(new Set(first.map(r => r.id)).size, 5);
  const second = await Promise.all(devices.map(d => create(d.id, 'second', {title:'Second message'})));
  assert(second.every(r => r.code === 201));
  for (let i=0; i<5; i++) {
    assert.deepEqual(await next(devices[i]), {id:first[i].id, count:3, choices:2});
    assert.deepEqual(await create(devices[i].id, 'first'), {code:200, id:first[i].id});
    assert.equal((await create(devices[i].id, 'first', {title:'Changed'})).code, 409);
    const frame = await request(framePath(first[i].id), {token:devices[i].token});
    assert.equal(frame.status, 200); assert.equal(frame.headers.get('content-length'), '9600');
    const bytes = Buffer.from(await frame.arrayBuffer()); assert.equal(bytes.length,9600);
    assert(bytes.some(b => b !== 0) && bytes.some(b => b !== 255));
    assert.equal((await request(`/pages/${first[i].id}`, {token:devices[i].token})).status,401);
    for (let j=0; j<5; j++) if (i !== j) {
      assert.equal((await request(framePath(first[i].id), {token:devices[j].token})).status,404);
      assert.equal((await request(replyPath(first[i].id), {method:'PUT', token:devices[j].token, body:{index:0}})).status,404);
    }
  }
  console.log('PASS: five real HTTP clients, distinct FIFO queues, mixed Hebrew/English raster delivery, all 20 cross-device read/reply pairs refused');

  // Simultaneous conflicting decisions can never overwrite the first accepted decision.
  const conflicting = await Promise.all([0,1].map(index => request(replyPath(first[0].id),
    {method:'PUT', token:devices[0].token, body:{index}})));
  assert.deepEqual(conflicting.map(r => r.status).sort(), [200,409]);
  const winner = (await (await request(`/pages/${first[0].id}`)).json()).index;
  assert.equal((await request(replyPath(first[0].id), {method:'PUT', token:devices[0].token, body:{index:winner}})).status,200);
  for (let i=1; i<5; i++) {
    assert.equal((await request(replyPath(first[i].id), {method:'PUT', token:devices[i].token, body:{index:i%2}})).status,200);
  }
  await stop('SIGKILL'); await boot();
  for (let i=0; i<5; i++) {
    const answered = await (await request(`/pages/${first[i].id}`)).json();
    assert.equal(answered.deviceId,devices[i].id); assert.equal(answered.status,'answered');
    assert.equal(answered.index,i ? i%2 : winner); assert.equal(answered.body,payload.body);
    assert.equal((await next(devices[i])).id,second[i].id);
    assert.equal((await request(replyPath(first[i].id), {method:'PUT', token:devices[i].token, body:{index:answered.index}})).status,200);
  }
  const duplicate = await Promise.all([create(devices[0].id, 'concurrent'), create(devices[0].id, 'concurrent')]);
  assert.deepEqual(duplicate.map(r => r.code).sort(), [200,201]); assert.equal(duplicate[0].id,duplicate[1].id);
  console.log('PASS: concurrent creation/replies, idempotency, conflict rejection, persisted answers and pending queues after abrupt process termination');

  const rotated = {...devices[0],token:'test-rotated-device-one-not-a-real-secret'};
  await stop(); saveDevices([rotated, ...devices.slice(1,4)]); await boot();
  assert.equal((await request('/device/next', {token:devices[0].token})).status,401);
  assert.equal((await request('/device/next', {token:devices[4].token})).status,401);
  assert.equal((await next(rotated)).id,second[0].id);
  assert.equal((await create(devices[4].id,'revoked')).code,400);
  assert.equal((await (await request(`/pages/${first[4].id}`)).json()).deviceId,'pager-5');
  console.log('PASS: token rotation and device revocation after restart preserve stored inbox ownership');
} finally {await stop(); rmSync(dir, {recursive:true, force:true});}
