import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {mkdtempSync, rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createIdentity} from '../identity.mjs';
import {createService} from '../service.mjs';

const identity = createIdentity('test-caller-not-a-real-secret', [{id: 'pager-2', token: 'test-device-two-not-a-real-secret'}]);
const payload = JSON.stringify({title:'Old message', body:'English עברית', choices:['Yes','No']});
function seed(path, version = 0) {
  const db = new DatabaseSync(path);
  db.exec('CREATE TABLE pages(seq INTEGER PRIMARY KEY,id TEXT UNIQUE,idem TEXT UNIQUE,payload TEXT,screens TEXT,answer INTEGER)');
  const insert = db.prepare('INSERT INTO pages(seq,id,idem,payload,screens,answer) VALUES(?,?,?,?,?,?)');
  insert.run(1, 'aaa', 'old-1', payload, '["old-pending"]', null);
  insert.run(2, 'bbb', 'old-2', payload, '["old-answered"]', 1);
  insert.run(3, 'ccc', 'old-3', payload, '["old-pending-2"]', null);
  db.exec(`PRAGMA user_version=${version}`);
  db.close();
}
function inspect(path) {
  const db = new DatabaseSync(path);
  try { return {version: db.prepare('PRAGMA user_version').get().user_version,
    columns: db.prepare('PRAGMA table_info(pages)').all().map(c => c.name),
    rows: db.prepare('SELECT * FROM pages ORDER BY seq').all().map(r => ({...r}))}; }
  finally {db.close();}
}
test('legacy migration requires a recipient and preserves data on refusal', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pager-migration-')), path = join(dir, 'db');
  try {
    seed(path); const before = inspect(path);
    await assert.rejects(createService({dbPath:path, identity}), /LEGACY_DEVICE_ID/);
    assert.deepEqual(inspect(path), before);
    await assert.rejects(createService({dbPath:path, identity, legacyDeviceId:'unknown'}), /LEGACY_DEVICE_ID/);
    assert.deepEqual(inspect(path), before);
  } finally {rmSync(dir, {recursive:true, force:true});}
});
test('migration preserves order, answers and keys; rerenders only pending version-zero cards', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pager-migration-')), path = join(dir, 'db');
  let renders = 0;
  try {
    seed(path);
    const render = async () => {renders++; return ['updated'];};
    let service = await createService({dbPath:path, identity, legacyDeviceId:'pager-2', render}); service.close();
    const after = inspect(path);
    assert.equal(after.version, 2); assert.equal(renders, 2);
    assert.deepEqual(after.rows.map(r => [r.seq,r.id,r.idem,r.device_id,r.answer]),
      [[1,'aaa','old-1','pager-2',null],[2,'bbb','old-2','pager-2',1],[3,'ccc','old-3','pager-2',null]]);
    assert.equal(after.rows[0].screens, '["updated"]');
    assert.equal(after.rows[1].screens, '["old-answered"]');
    service = await createService({dbPath:path, identity, render}); service.close();
    assert.equal(renders, 2); assert.deepEqual(inspect(path), after);
  } finally {rmSync(dir, {recursive:true, force:true});}
});
test('renderer failure rolls back table replacement and allows retry', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pager-migration-')), path = join(dir, 'db');
  try {
    seed(path); const before = inspect(path); let renders = 0;
    await assert.rejects(createService({dbPath:path, identity, legacyDeviceId:'pager-2', render:async () => {
      if (++renders === 2) throw Error('Injected renderer failure'); return ['first'];
    }}), /Injected renderer failure/);
    assert.deepEqual(inspect(path), before);
    const service = await createService({dbPath:path, identity, legacyDeviceId:'pager-2', render:async () => ['ok']});
    service.close(); assert.equal(inspect(path).version, 2);
  } finally {rmSync(dir, {recursive:true, force:true});}
});
test('version-one frames are preserved and future schema versions are refused', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pager-migration-')), path = join(dir, 'db');
  try {
    seed(path, 1);
    const service = await createService({dbPath:path, identity, legacyDeviceId:'pager-2', render:async () => {throw Error('Must not render');}});
    service.close(); assert.equal(inspect(path).rows[0].screens, '["old-pending"]');
    const db = new DatabaseSync(path); db.exec('PRAGMA user_version=3'); db.close();
    const before = inspect(path);
    await assert.rejects(createService({dbPath:path, identity}), /newer/);
    assert.deepEqual(inspect(path), before);
  } finally {rmSync(dir, {recursive:true, force:true});}
});
