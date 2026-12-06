import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdtempSync, readFileSync, statSync, rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {createIdentity} from '../identity.mjs';

test('fleet initialization creates six distinct protected secrets and refuses overwrite', () => {
  const dir = mkdtempSync(join(tmpdir(),'pager-init-'));
  try {
    const target = join(dir,'private'), script = fileURLToPath(new URL('../init-fleet.mjs',import.meta.url));
    const stdout = execFileSync(process.execPath,[script,target],{encoding:'utf8'});
    const caller = readFileSync(join(target,'caller-token.txt'),'utf8').trim();
    const raw = readFileSync(join(target,'devices.json'),'utf8'), devices = JSON.parse(raw);
    assert.equal(devices.length,5);
    assert.deepEqual(createIdentity(caller,devices).ids,['pager-1','pager-2','pager-3','pager-4','pager-5']);
    assert.equal(new Set([caller,...devices.map(d => d.token)]).size,6);
    for (const secret of [caller,...devices.map(d => d.token)]) {
      assert.match(secret,/^[0-9a-f]{64}$/); assert(!stdout.includes(secret));
    }
    assert.equal(statSync(target).mode & 0o777,0o700);
    for (const name of ['caller-token.txt','devices.json']) assert.equal(statSync(join(target,name)).mode & 0o777,0o600);
    assert.throws(() => execFileSync(process.execPath,[script,target],{stdio:'pipe'}));
    assert.equal(readFileSync(join(target,'devices.json'),'utf8'),raw);
    assert.equal(readFileSync(join(target,'caller-token.txt'),'utf8').trim(),caller);
  } finally {rmSync(dir,{recursive:true,force:true});}
});
