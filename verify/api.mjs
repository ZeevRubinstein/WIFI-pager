import {spawn} from 'node:child_process';
import {setTimeout as sleep} from 'node:timers/promises';
import {mkdtemp,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const base='http://127.0.0.1:18787',tmp=await mkdtemp(join(tmpdir(),'pager-test-'));
const caller='test-caller-only-00000000',device='test-device-only-00000000';
const env={...process.env,DB:join(tmp,'db'),PORT:'18787',CALLER_TOKEN:caller,DEVICE_TOKEN:device};
let proc;
async function boot(){proc=spawn(process.execPath,['api/server.ts'],{env,stdio:'inherit'});for(let i=0;i<50;i++){try{if((await fetch(base)).status===401)return}catch{}await sleep(100)}throw Error('Could not start test service')}
async function stop(){if(proc.exitCode!==null)return;await new Promise(r=>{proc.once('exit',r);proc.kill()})}
const req=(path,method='GET',token=caller,payload,key)=>fetch(base+path,{method,headers:{Authorization:'Bearer '+token,...(key?{'Idempotency-Key':key}:{})},body:payload&&JSON.stringify(payload)});
try{
 await boot();
 const p={title:'Agent X',body:'Agent X needs access to the data grid.\nהאם לאפשר גישה ל־Data Grid?',choices:['Enable access','Prevent access']};
 const created=await req('/pages','POST',caller,p,'req1');assert.equal(created.status,201);const {id}=await created.json();
 assert.equal((await (await req('/pages','POST',caller,p,'req1')).json()).id,id);
 assert.equal((await req('/pages','POST',caller,{...p,title:'Other'},'req1')).status,409);
 assert.equal((await req('/pages/'+id,'GET',device)).status,401);
 await stop();await boot();
 const next=await(await req('/device/next','GET',device)).json();assert.equal(next.id,id);assert.equal(next.count,3);
 const buf=Buffer.from(await(await req('/device/pages/'+id+'/screens/0','GET',device)).arrayBuffer());assert.equal(buf.length,9600);assert(buf.some(v=>v!==0));await writeFile(join(tmp,'screen.pbm'),Buffer.concat([Buffer.from('P4\n320 240\n'),buf]));
 for(const choice of [1,1,0])assert.equal((await req('/device/pages/'+id+'/reply','PUT',device,{index:choice})).status,choice===1?200:409);
 const answered=await(await req('/pages/'+id)).json();assert.equal(answered.reply,'Prevent access');assert.equal(answered.body,p.body);
 assert.deepEqual(await(await req('/device/next','GET',device)).json(),{});
 console.log('PASS: UTF-8, actual raster, tokens, durable pending queue, duplicate create/reply, conflicting reply, final caller result');
}finally{if(proc)await stop();await rm(tmp,{recursive:true,force:true})}
