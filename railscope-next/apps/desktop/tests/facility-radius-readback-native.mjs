import {strict as assert} from 'node:assert';
import {writeFile} from 'node:fs/promises';
const [port,out]=process.argv.slice(2)
let ws;
for(let n=0;n<100&&!ws;n++){
 try{
  const list=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()
  const app=list.find(x=>x.type==='page'&&/tauri\.localhost|127\.0\.0\.1:1420/.test(x.url)); if(app)ws=new WebSocket(app.webSocketDebuggerUrl)
 }catch{}
 if(!ws)await new Promise(r=>setTimeout(r,400))
}
assert.ok(ws,'desktop native page')
await new Promise((ok,fail)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',fail,{once:true})})
let id=0;
async function evalInApp(expression){
 const serial=++id;
 return new Promise((ok,fail)=>{
  const timer=setTimeout(()=>fail(Error('desktop evaluation timeout')),30000)
  const receive=({data})=>{const r=JSON.parse(data);if(r.id!==serial)return;clearTimeout(timer);ws.removeEventListener('message',receive);
    if(r.error||r.result.exceptionDetails)fail(Error(JSON.stringify(r.error||r.result.exceptionDetails)));else ok(r.result.result.value)}
  ws.addEventListener('message',receive);
  ws.send(JSON.stringify({id:serial,method:'Runtime.evaluate',params:{expression,returnByValue:true,awaitPromise:true}}))
 })
}
let ready=false;
for(let n=0;n<100&&!ready;n++){
 try{ready=await evalInApp('typeof window.__TAURI_INTERNALS__?.invoke==="function" && document.readyState==="complete"')}catch{}
 if(!ready)await new Promise(r=>setTimeout(r,300));
}
assert.ok(ready,'native page initialization');
async function req(operation,args){
 return evalInApp('window.__TAURI_INTERNALS__.invoke("national_repair",'+JSON.stringify({
    snapshot:'china-osm-202609-v3',request:{action:'ports',query:{operation,...args}}
 })+')')
}

const cases=[
 ['G1057','2026-12-03','GTFS:20261203:47000G105703'],
 ['G5451','2026-12-01','GTFS:20261201:4p000G545100'],
 ['G1249','2026-12-01','GTFS:20261201:24000G124903'],
 ['C1002','2026-12-03','GTFS:20261203:1c000C10020D'],
 ['G5604','2026-12-03','GTFS:20261203:6x000G56040A']
];
const sample={};
const portIdentity=v=>v?{id:v.id,place_id:v.place_id,track:v.track,forward:v.forward,fraction:v.fraction,clip:v.clip}:null;
const names=r=>[r.from,r.to].filter(Boolean).map(p=>({id:p.id,name:p.name,name_basis:p.name_basis,facility_label_evidence:p.facility_label_evidence,candidates:p.facility_radius_candidates}));
try{
 for(const [code,day,run] of cases){
  const x=await evalInApp('window.__TAURI_INTERNALS__.invoke("national_repair",'+JSON.stringify({snapshot:'china-osm-202609-v3',request:{action:'shared',day,run}})+')');
  assert.ok(x.rows?.length||x.projection?.length,code);
  const rows=x.group?x.rows:x.projection;
  sample[code]={tracks:{group:x.group,corridor:x.corridor,rows:rows.map(r=>({status:r.status,line_id:r.line_id,clips:r.clips,trace:r.trace,from:portIdentity(r.from),to:portIdentity(r.to)}))},names:rows.flatMap(names)};
 }
 const oldPath=process.argv[4];
 if(oldPath){
  const {readFile}=await import('node:fs/promises'), old=JSON.parse(await readFile(oldPath,'utf8'));
  for(const [code,result] of Object.entries(sample)){
   assert.deepEqual(result.tracks,old[code].tracks,code+' stable endpoints and geometry');
   for(const [i,p] of old[code].names.entries())if(p.name)assert.equal(result.names[i]?.name,p.name,code+' protected name');
  }
  const named=Object.entries(sample).flatMap(([code,row])=>row.names.filter(n=>n.facility_label_evidence).map(n=>({code,...n})));
  console.log(JSON.stringify(named,null,2));
  for (const name of ['南夏宋线路所','大王庄线路所','小北山线路所']) assert.ok(named.some(n=>n.name===name),name);
  assert.ok(!named.some(n=>n.name==='铁路设施'),'generic map label must not become a route name');
 }
}finally{if(out)await writeFile(out,JSON.stringify(sample,null,2)+'\n');ws.close()}
