import {DatabaseSync} from 'node:sqlite';
import {randomUUID} from 'node:crypto';
import {render as renderFrames} from './render.mjs';

const schema = `CREATE TABLE pages(
  seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, device_id TEXT NOT NULL,
  idem TEXT NOT NULL, payload TEXT NOT NULL, screens TEXT NOT NULL, answer INTEGER,
  UNIQUE(device_id, idem)
);
CREATE INDEX pages_pending ON pages(device_id, seq) WHERE answer IS NULL;`;
const validText = (value, max) => typeof value === 'string' && value.trim().length > 0 && value.length <= max;

async function migrate(db, identity, legacyDeviceId, render) {
  const version = Number(db.prepare('PRAGMA user_version').get().user_version);
  if (version > 2) throw Error('Database version is newer than this service');
  const existing = db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='pages'").get();
  if (!existing) {
    db.exec('BEGIN IMMEDIATE');
    try { db.exec(schema + 'PRAGMA user_version=2; COMMIT'); }
    catch (error) { db.exec('ROLLBACK'); throw error; }
    return;
  }
  const columns = db.prepare('PRAGMA table_info(pages)').all();
  if (columns.some(column => column.name === 'device_id')) {
    if (version !== 2) throw Error('Unexpected fleet database version');
    return;
  }
  // Old pages have no recipient. Do not assign them to an arbitrary fleet member.
  const owner = legacyDeviceId || identity.defaultDeviceId;
  const count = Number(db.prepare('SELECT COUNT(*) AS total FROM pages').get().total);
  if (count && !identity.hasDevice(owner)) throw Error('Set LEGACY_DEVICE_ID to the configured recipient of the old queue');
  // Startup is single-writer; keep the conversion and any legacy rerendering atomic.
  db.exec('BEGIN IMMEDIATE');
  try {
    const rows = db.prepare('SELECT * FROM pages ORDER BY seq').all();
    db.exec('ALTER TABLE pages RENAME TO pages_single_queue');
    db.exec(schema);
    const insert = db.prepare('INSERT INTO pages(seq,id,device_id,idem,payload,screens,answer) VALUES(?,?,?,?,?,?,?)');
    for (const row of rows) {
      const screens = version < 1 && row.answer === null
        ? JSON.stringify(await render(JSON.parse(row.payload))) : row.screens;
      insert.run(row.seq, row.id, owner, row.idem, row.payload, screens, row.answer);
    }
    db.exec('DROP TABLE pages_single_queue; PRAGMA user_version=2; COMMIT');
  } catch (error) { db.exec('ROLLBACK'); throw error; }
}

export async function createService({dbPath, identity, legacyDeviceId, render = renderFrames}) {
  const db = new DatabaseSync(dbPath);
  db.exec('PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA busy_timeout=5000;');
  try { await migrate(db, identity, legacyDeviceId, render); }
  catch (error) { db.close(); throw error; }
  let rendering = false;

  async function handle(req, res) {
    const end = (code, data) => {
      res.writeHead(code, {'content-type': 'application/json', 'cache-control': 'no-store',
        ...(code === 503 ? {'retry-after': '1'} : {})});
      res.end(JSON.stringify(data));
    };
    try {
      const path = new URL(req.url, 'http://localhost').pathname;
      const isDevice = path.startsWith('/device/');
      const actor = identity.authenticate(req.headers.authorization, isDevice);
      if (!actor) return end(401, {error: 'Unauthorized'});
      const chunks = [];
      let size = 0;
      for await (const chunk of req) {
        const bytes = Buffer.from(chunk);
        size += bytes.length;
        if (size > 16384) return end(413, {error: 'Too large'});
        chunks.push(bytes);
      }
      let p;
      try { p = size ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {}; }
      catch { return end(400, {error: 'Invalid JSON'}); }

      if (req.method === 'GET' && path === '/devices') return end(200, {devices: identity.ids.map(id => ({id}))});
      if (req.method === 'POST' && path === '/pages') {
        const deviceId = p?.deviceId ?? identity.defaultDeviceId;
        if (!identity.hasDevice(deviceId)) return end(400, {error: 'deviceId must identify a configured pager'});
        if (!p || !validText(p.title,64) || !validText(p.body,1600) || p.body.split('\n').length > 32 ||
            !Array.isArray(p.choices) || p.choices.length < 2 || p.choices.length > 4 ||
            !p.choices.every(choice => validText(choice,80) && !/[\r\n\t]/.test(choice))) {
          return end(400, {error: 'Need title, body and 2–4 choices'});
        }
        const payload = JSON.stringify({title: p.title, body: p.body, choices: p.choices});
        const idem = req.headers['idempotency-key'] ?? randomUUID();
        if (typeof idem !== 'string' || !idem.trim() || idem.length > 160) return end(400, {error: 'Invalid key'});
        const old = db.prepare('SELECT id,payload FROM pages WHERE device_id=? AND idem=?').get(deviceId, idem);
        if (old) return old.payload === payload ? end(200, {id: old.id}) : end(409, {error: 'Key reused'});
        if (rendering) return end(503, {error: 'Renderer busy; retry'});
        rendering = true;
        try {
          const screens = await render(JSON.parse(payload));
          if (!Array.isArray(screens) || screens.length <= p.choices.length || screens.length > 256 ||
              !screens.every(frame => typeof frame === 'string' && Buffer.from(frame, 'base64').length === 9600)) {
            throw Error('Invalid renderer output');
          }
          const id = randomUUID();
          db.prepare('INSERT INTO pages(id,device_id,idem,payload,screens) VALUES(?,?,?,?,?)')
            .run(id, deviceId, idem, payload, JSON.stringify(screens));
          return end(201, {id});
        } finally { rendering = false; }
      }
      if (req.method === 'GET' && path === '/device/next') {
        const row = db.prepare('SELECT id,payload,screens FROM pages WHERE device_id=? AND answer IS NULL ORDER BY seq LIMIT 1').get(actor.id);
        return end(200, row ? {id: row.id, count: JSON.parse(row.screens).length,
          choices: JSON.parse(row.payload).choices.length} : {});
      }
      const match = path.match(/^\/(device\/)?pages\/([a-f0-9-]+)(?:\/(reply|screens\/(\d+)))?$/);
      if (!match) return end(404, {});
      const row = isDevice
        ? db.prepare('SELECT * FROM pages WHERE id=? AND device_id=?').get(match[2], actor.id)
        : db.prepare('SELECT * FROM pages WHERE id=?').get(match[2]);
      if (!row) return end(404, {});
      const item = JSON.parse(row.payload);
      if (isDevice && req.method === 'GET' && match[4] !== undefined) {
        const frame = JSON.parse(row.screens)[Number(match[4])];
        if (!frame) return end(404, {});
        const bytes = Buffer.from(frame, 'base64');
        res.writeHead(200, {'content-type': 'application/octet-stream', 'content-length': bytes.length, 'cache-control': 'no-store'});
        res.end(bytes); return;
      }
      if (isDevice && req.method === 'PUT' && match[3] === 'reply') {
        if (!Number.isInteger(p?.index) || p.index < 0 || p.index >= item.choices.length) return end(400, {error: 'Invalid index'});
        const changed = db.prepare('UPDATE pages SET answer=? WHERE id=? AND device_id=? AND (answer IS NULL OR answer=?)')
          .run(p.index, row.id, actor.id, p.index);
        return changed.changes ? end(200, {saved: true}) : end(409, {error: 'Already answered'});
      }
      if (!isDevice && req.method === 'GET' && !match[3]) return end(200, {
        id: row.id, deviceId: row.device_id, ...item, status: row.answer === null ? 'pending' : 'answered',
        index: row.answer, reply: row.answer === null ? null : item.choices[Number(row.answer)],
      });
      return end(404, {});
    } catch (error) {
      console.error('Pager request failed:', error.code || error.name);
      end(500, {error: 'Service error'});
    }
  }
  return {handle, close: () => db.close()};
}
