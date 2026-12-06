import https from 'node:https';
import {readFileSync,appendFileSync,mkdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {createService} from '../../../../api/service.mjs';
import {createIdentity} from '../../../../api/identity.mjs';
const here=fileURLToPath(new URL('.',import.meta.url)),p=join(here,'private');
const run=process.argv[2];if(!/^[a-z0-9-]+$/.test(run||''))throw Error('run name required');
const out=join(here,'runs',run);mkdirSync(out,{recursive:true});
const s=JSON.parse(readFileSync(join(p,'secrets.json'))),identity=createIdentity(s.caller,s.devices);
const service=await createService({dbPath:join(p,run+'.sqlite'),identity});
const server=https.createServer({cert:readFileSync(join(p,'server.pem')),key:readFileSync(join(p,'server.key')),minVersion:'TLSv1.2'},(req,res)=>{
 const actor=identity.authenticate(req.headers.authorization,req.url.startsWith('/device/'));
 res.on('finish',()=>appendFileSync(join(out,'backend.jsonl'),JSON.stringify({time:Date.now(),method:req.method,path:req.url,status:res.statusCode,actor:actor?.id||actor?.role||'unauthorized'})+'\n'));
 return service.handle(req,res);
});
server.listen(18443,'127.0.0.1',()=>console.log('Isolated production service listening on 127.0.0.1:18443'));
for(const sig of ['SIGINT','SIGTERM'])process.once(sig,()=>server.close(()=>{service.close();process.exit(0);}));
