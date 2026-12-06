// Run from the WIFI-pager directory with Node 24 and OpenSSL.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import https from 'node:https';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { setTimeout as delay } from 'node:timers/promises';

const dir = mkdtempSync(join(tmpdir(), 'pager-https-'));
const cert = join(dir,'cert.pem'), key = join(dir,'key.pem'), dbPath = join(dir,'pages.db');
const port = 18788, device = 'device-token-for-local-test';
let server;
try {
  const config = join(dir,'openssl.cnf');
  writeFileSync(config, '[req]\ndistinguished_name=dn\nx509_extensions=cert\nprompt=no\n[dn]\nCN=localhost\n[cert]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n');
  execFileSync('openssl', ['req','-x509','-newkey','rsa:2048','-nodes','-days','1','-config',config,'-keyout',key,'-out',cert],{stdio:'ignore'});
  const db = new DatabaseSync(dbPath);
  db.exec('CREATE TABLE pages(seq INTEGER PRIMARY KEY,id TEXT UNIQUE,idem TEXT UNIQUE,payload TEXT,screens TEXT,answer INTEGER)');
  const id = 'abc123';
  db.prepare('INSERT INTO pages(id,idem,payload,screens) VALUES(?,?,?,?)').run(id,'old-key',JSON.stringify({title:'Agent X', body:'בדיקה', choices:['Allow','Deny']}),'[]');
  db.close();
  server = spawn(process.execPath,['api/server.ts'],{env:{...process.env,PORT:String(port),BIND:'127.0.0.1',DB:dbPath,TLS_CERT:cert,TLS_KEY:key,DEVICE_TOKEN:device,CALLER_TOKEN:'caller-token-for-local-test'},stdio:'inherit'});
  const ca = readFileSync(cert);
  function get(path, trust) {
    return new Promise((resolve,reject)=>{
      const req = https.get({hostname:'127.0.0.1',port,path,ca:trust,headers:{Authorization:'Bearer '+device},agent:false},res=>{
        const chunks=[];res.on('data',chunk=>chunks.push(chunk));res.on('end',()=>resolve({code:res.statusCode,data:Buffer.concat(chunks)}));
      });
      req.on('error',reject);
    });
  }
  let result;
  for(let i=0;i<50;i++){
    try { result=await get('/device/next',ca);break; }
    catch (error) { if(error.code!=='ECONNREFUSED'||server.exitCode!==null) throw error; await delay(100); }
  }
  assert.equal(result?.code,200);
  assert.deepEqual(JSON.parse(result.data),{id,count:3,choices:2});
  const option=await get('/device/pages/'+id+'/screens/1',ca);
  assert.equal(option.code,200); assert.equal(option.data.length,9600);
  await assert.rejects(()=>get('/device/next',undefined),error=>['DEPTH_ZERO_SELF_SIGNED_CERT','SELF_SIGNED_CERT_IN_CHAIN'].includes(error.code));
  console.log('PASS: TLS CA validation, untrusted certificate rejection, pending legacy card migration, Unicode choice delivery');
} finally {
  if(server && server.exitCode===null){const finished=once(server,'exit');server.kill();await finished;}
  rmSync(dir,{recursive:true,force:true});
}
