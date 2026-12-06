import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join,resolve} from 'node:path';
import {randomBytes} from 'node:crypto';

const here=fileURLToPath(new URL('.',import.meta.url));
const root=resolve(here,'../../..'),active=resolve(here,'../actual-board/active-loads');
const origin='http://127.0.0.1:18793';
const pending=new Map();
let processHandle=null,stoppingPromise=null,sequence=0,polling=false,launching=false,generation=0,sending=false;
let state={running:false,starting:false,label:'Stopped',scope:'Functional circuit models; physical hardware is not qualified.'};
let samples=[],serial='',backendEvents=[],page=null,frameMatched=false;

function service(path,body){
  const secrets=JSON.parse(readFileSync(join(active,'private/secrets.json')));
  const data=body===undefined?undefined:JSON.stringify(body);
  return new Promise((resolve,reject)=>{
    const req=https.request({hostname:'127.0.0.1',port:18443,path,method:data?'POST':'GET',
      ca:readFileSync(join(active,'private/ca.pem')),rejectUnauthorized:true,
      headers:{Authorization:'Bearer '+secrets.caller,'Content-Type':'application/json',...(data?{'Content-Length':Buffer.byteLength(data)}:{})}},res=>{
      let value='';res.setEncoding('utf8');res.on('data',s=>value+=s);res.on('error',reject);res.on('end',()=>{
        if(res.statusCode<200||res.statusCode>=300)return reject(Error('Backend '+res.statusCode+': '+value));
        try{resolve(JSON.parse(value));}catch(e){reject(e);}
      });
    });
    req.setTimeout(20000,()=>req.destroy(Error('Backend request timed out')));req.on('error',reject);req.end(data);
  });
}

async function assertBackendPortFree(){
  await new Promise((resolve,reject)=>{
    const probe=net.createServer();probe.once('error',()=>reject(Error('Port 18443 is already in use. Stop the other circuit test first.')));
    probe.listen(18443,'127.0.0.1',()=>probe.close(resolve));
  });
}

function sendControl(action,extra={}){
  const p=processHandle;if(!p||!state.running)return Promise.reject(Error('Start the native simulator first'));
  const id=++sequence;
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{pending.delete(id);reject(Error('Control acknowledgement timed out'));},30000);
    pending.set(id,{resolve,reject,timer});
    p.stdin.write(JSON.stringify({id,action,...extra})+'\n',e=>{if(e){clearTimeout(timer);pending.delete(id);reject(e);}});
  });
}

async function start(){
  if(processHandle||launching||state.starting||stoppingPromise)throw Error('A session is already active');
  launching=true;const ownGeneration=++generation;state={...state,starting:true,label:'Checking local services'};
  try{
  await assertBackendPortFree();
  if(ownGeneration!==generation)throw Error('Start cancelled');
  const tag='interactive-'+new Date().toISOString().replace(/\D/g,'')+'-'+randomBytes(3).toString('hex');
  samples=[];serial='';backendEvents=[];page=null;frameMatched=false;
  state={running:false,starting:true,label:'Starting native firmware and circuit',session:tag,error:null,
    scope:'Actual firmware; virtual WPA2, local verified HTTPS, limited power IC models; U8 is not simulated per bit.'};
  const p=spawn(join(root,'.tools/geometry/bin/python'),['-u',join(here,'worker.py'),tag],
    {cwd:root,detached:true,stdio:['pipe','pipe','pipe'],env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}});
  processHandle=p;
  let stderr='';p.stderr.on('data',b=>{stderr=(stderr+b).slice(-6000);});
  createInterface({input:p.stdout}).on('line',line=>{
    if(processHandle!==p)return;
    let e;try{e=JSON.parse(line);}catch{return;}
    if(e.type==='phase')state={...state,label:e.label,backendReady:!!e.backendReady};
    if(e.type==='ready')state={...state,running:true,starting:false,label:'Booting actual ESP32-S3 firmware',backendReady:true};
    if(e.type==='sample'){
      state={...state,running:true,starting:false,label:'Native firmware + circuit running',sample:e};
      samples.push({t:e.simulated_s,rail:e['+3V3'],lcd:e.LCD_2V8,battery:e.VBAT,vbus:e.VBUS_RAW,
        motor:e.motor_a,usb:e.attached,backlight:e.backlight,u4:e.u4a_supply_v});
      if(samples.length>1200)samples.shift();
      if(page&&e.frame_matches.some(m=>m.pageId===page.id&&m.index===0))frameMatched=true;
    }
    if(e.type==='ack'){
      const ack=pending.get(e.id);if(ack){pending.delete(e.id);clearTimeout(ack.timer);e.error?ack.reject(Error(e.error)):ack.resolve(e);}
    }
    if(e.type==='failure')state={...state,running:false,starting:false,label:'Simulation failed',error:e.error};
    if(e.type==='ending')state={...state,running:false,starting:false,label:e.reason};
    if(e.type==='ended')state={...state,running:false,starting:false,backendReady:false,cleanup:e};
  });
  p.on('error',e=>{state={...state,running:false,starting:false,label:'Start failed',error:e.message};});
  p.on('exit',(code,signal)=>{
    if(processHandle===p){
      if(state.running||state.starting)state={...state,error:stderr||'Worker exited unexpectedly',label:'Simulation failed'};
      state={...state,running:false,starting:false,backendReady:false,workerExit:{code,signal}};
      processHandle=null;
    }
    for(const [id,ack] of pending){clearTimeout(ack.timer);ack.reject(Error('Session ended'));pending.delete(id);}
  });
  return {session:tag};
  }catch(e){if(ownGeneration===generation)state={...state,starting:false,label:'Start failed',error:e.message};throw e;}
  finally{launching=false;}
}

async function stop(){
  if(stoppingPromise)return stoppingPromise;
  generation++;
  const p=processHandle;if(!p){state={...state,running:false,starting:false,label:'Stopped'};return;}
  stoppingPromise=(async()=>{
    state={...state,label:'Stopping session',running:false,starting:false};
    if(p.exitCode===null&&!p.killed)p.stdin.write(JSON.stringify({action:'stop'})+'\n');
    await new Promise(resolve=>{
      if(p.exitCode!==null)return resolve();
      let killTimer;
      const timer=setTimeout(()=>{
        try{process.kill(-p.pid,'SIGTERM');}catch{}
        killTimer=setTimeout(()=>{try{process.kill(-p.pid,'SIGKILL');}catch{}},8000);
      },5000);
      p.once('exit',()=>{clearTimeout(timer);clearTimeout(killTimer);resolve();});
    });
    state={...state,label:state.error?'Stopped after error':'Stopped',running:false,starting:false,backendReady:false};
  })();
  try{await stoppingPromise;}finally{stoppingPromise=null;}
}

async function poll(){
  if(polling||!state.session)return;polling=true;
  const tag=state.session;
  try{
    const folder=join(active,'private',tag),events=join(active,'runs',tag,'backend.jsonl');
    if(existsSync(join(folder,'serial.log')))serial=readFileSync(join(folder,'serial.log'),'utf8').slice(-14000);
    if(existsSync(events)){
      const lines=readFileSync(events,'utf8').split('\n').filter(Boolean);
      const records=[];for(const s of lines){try{records.push(JSON.parse(s));}catch{}}
      backendEvents=records.slice(-40);
      state.apiConfirmed=records.some(e=>e.path.startsWith('/device/')&&e.status===200);
    }
    if(page&&state.running){const latest=await service('/pages/'+encodeURIComponent(page.id));if(tag===state.session)page={...page,...latest};}
  }catch(e){if(state.running)state.backendError=e.message;}finally{polling=false;}
}
setInterval(poll,750).unref();

async function body(req){let s='';for await(const part of req){s+=part;if(Buffer.byteLength(s)>16384)throw Error('Message is too large');}return s?JSON.parse(s):{};}
const server=http.createServer(async(req,res)=>{
  res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'");
  try{
    if(req.headers.host!=='127.0.0.1:18793'){res.writeHead(403);res.end('Invalid host');return;}
    if(req.method==='GET'&&req.url==='/'){res.setHeader('Content-Type','text/html; charset=utf-8');res.end(readFileSync(join(here,'index.html')));return;}
    if(req.method==='GET'&&req.url==='/state'){
      res.setHeader('Content-Type','application/json');res.end(JSON.stringify({...state,samples,logs:serial,backendEvents,page,frameMatched}));return;
    }
    if(req.method==='GET'&&req.url?.startsWith('/frame.png')){
      const path=state.session&&join(active,'private',state.session,'latest.png');
      if(!path||!existsSync(path)){res.writeHead(204);res.end();return;}
      res.setHeader('Content-Type','image/png');res.end(readFileSync(path));return;
    }
    if(req.method!=='POST'||req.headers.origin!==origin||req.headers['x-pager-simulation']!=='1'){
      res.writeHead(403);res.end('Local same-origin controls only');return;
    }
    let result;
    if(req.url==='/start')result=await start();
    else if(req.url==='/stop'){await stop();result={stopped:true};}
    else if(req.url==='/usb'){const value=await body(req);if(typeof value.attached!=='boolean')throw Error('attached must be boolean');result=await sendControl('usb',{attached:value.attached});}
    else if(req.url==='/key'){const value=await body(req);if(!['prev','next','ok','back'].includes(value.key)||typeof(value.hold??false)!=='boolean')throw Error('Invalid key');result=await sendControl('key',{key:value.key,hold:value.hold??false});}
    else if(req.url==='/send-page'){
      if(!state.running||!state.apiConfirmed)throw Error('Wait for the firmware to contact the backend');
      if(sending)throw Error('A page is already being submitted');
      if(page?.status==='pending')throw Error('Answer the current page before sending another');
      const value=await body(req);
      if(typeof value.title!=='string'||typeof value.body!=='string'||!Array.isArray(value.choices)||value.choices.some(x=>typeof x!=='string'))throw Error('Invalid page');
      const ownGeneration=generation;sending=true;
      try{
        const created=await service('/pages',{deviceId:'pager-active',title:value.title,body:value.body,choices:value.choices});
        if(ownGeneration!==generation)throw Error('Session ended during submission');
        page=created;frameMatched=false;result=page;
      }finally{sending=false;}
    }else{res.writeHead(404);res.end();return;}
    res.setHeader('Content-Type','application/json');res.end(JSON.stringify(result));
  }catch(e){res.writeHead(400);res.end(e.message);}
});
server.listen(18793,'127.0.0.1',()=>console.log('Native coupled pager console: '+origin+' (starts on click; 110 simulated seconds / 25 minutes maximum per session)'));
for(const sig of ['SIGINT','SIGTERM'])process.once(sig,async()=>{await stop();server.close(()=>process.exit(0));});
