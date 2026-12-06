import http from 'node:http';
import https from 'node:https';
import {readFileSync} from 'node:fs';
import {loadIdentity} from './identity.mjs';
import {createService} from './service.mjs';

const bind = process.env.BIND || '127.0.0.1';
const cert = process.env.TLS_CERT, key = process.env.TLS_KEY;
if (Boolean(cert) !== Boolean(key)) throw Error('Set both TLS_CERT and TLS_KEY');
if (!cert && !['localhost', '127.0.0.1', '::1'].includes(bind)) throw Error('Public or LAN binding requires TLS_CERT and TLS_KEY');
const identity = loadIdentity();
const service = await createService({dbPath: process.env.DB || 'pager.sqlite', identity, legacyDeviceId: process.env.LEGACY_DEVICE_ID});
const server = cert && key
  ? https.createServer({cert: readFileSync(cert), key: readFileSync(key), minVersion: 'TLSv1.2'}, service.handle)
  : http.createServer(service.handle);
server.requestTimeout = 15000;
server.listen(Number(process.env.PORT || 8787), bind, () => {
  console.log(JSON.stringify({event: 'listening', address: server.address()}));
});

for (const signal of ['SIGTERM', 'SIGINT']) process.once(signal, () => {
  server.close(() => {service.close(); process.exit(0);});
});
