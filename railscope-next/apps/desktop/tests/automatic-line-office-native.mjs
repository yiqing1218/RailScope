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
const rows=[
 {name:'盐步',auto:true,place:'6113ce04-9a8a-539f-9e01-013b22ec26de',node:'2f3d80bd-23de-5b61-828f-b614229ad9c9',incoming:'148cd266-d224-504f-aeab-797191f07eb0',outgoing:'5aea5386-32d5-5649-8b89-8edf6593a568'},
 {name:'花山',auto:true,place:'da5bc20b-ef03-5753-bea7-e62c53d671b6',node:'43749b47-70e7-5ecb-a1d3-8d298c817a4a',incoming:'19d7b009-4c5a-5f83-a0b7-d3205b3eb127',outgoing:'5ffd54c0-aefa-5761-9b35-8f089b9b10ad'},
 {name:'安亭北',auto:false,place:'be831f72-d8cf-582b-973e-5d3bdd2b3850',node:'2d2b0ada-6ee3-5cd2-90ec-5bfec8f8d928',incoming:'057799d1-2cf3-5676-9a0e-8f58e53bfe83',outgoing:'28451b32-66ad-5821-8c03-d1ad18b003d7'},
 {name:'江榕路',auto:false,place:'94b390fb-756a-52c4-b250-a27570e9f9bd',node:'b3f94e9d-632b-52ce-8194-ba8981569fd5',incoming:'5ebc4f61-5c04-5e14-b06b-9dee1cdb2e8b',outgoing:'4166213f-8e10-58e7-b961-a99312682b9c'}
];
const checks=[];
try{
 for(const r of rows){
  const ownership=await req('owned_endpoints',{place_id:r.place})
  const scoped=await req('transfer_points',{incoming:r.incoming,outgoing:r.outgoing,group:{id:r.place,group:true}});
  const unscoped=await req('transfer_points',{incoming:r.incoming,outgoing:r.outgoing,group:null});
  const found=ownership?.automated?.some(x=>x.id===r.node)??false
  const picked=scoped.options.find(x=>x.id===r.node)
  const global=unscoped.options.find(x=>x.id===r.node)
  checks.push({name:r.name,found,picked:Boolean(picked),groupEvidence:picked?.owner_evidence,globalEvidence:global?.owner_evidence})
  assert.equal(found,r.auto,r.name)
  if(!r.auto)assert.notEqual(picked?.owner_evidence,'auto_nearby_line_office',r.name)
 }
 assert.ok(checks.some(x=>x.groupEvidence==='auto_nearby_line_office'),'current native route lookup consumes a real auto owner')
}finally{if(out)await writeFile(out,JSON.stringify(checks,null,2)+'\n');ws.close()}
