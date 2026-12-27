import {strict as assert} from 'node:assert'
import {readFile,writeFile} from 'node:fs/promises'
const cases=JSON.parse(await readFile('turnback-fixture/cases.json','utf8')),port=process.argv[2]??'9267'
const wait=async(f)=>{for(let i=0;i<160;i++){try{const v=await f();if(v)return v}catch{} await new Promise(r=>setTimeout(r,500))}throw Error('native IPC startup timed out')}
const page=await wait(async()=> (await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(t=>t.type==='page'&&t.webSocketDebuggerUrl&&t.url.includes('tauri.localhost')))
const ws=new WebSocket(page.webSocketDebuggerUrl);await new Promise((y,n)=>{ws.onopen=y;ws.onerror=n})
let serial=0;const pend=new Map()
ws.onmessage=e=>{const m=JSON.parse(e.data),f=pend.get(m.id); if(f){clearTimeout(f.t);pend.delete(m.id);f.r(m)}}
async function ev(expression){
 const id=++serial,p=new Promise((r,j)=>{const t=setTimeout(()=>{pend.delete(id);j(Error('native RPC timeout'))},12000);pend.set(id,{r,t})});
 ws.send(JSON.stringify({id,method:'Runtime.evaluate',params:{expression,awaitPromise:true,returnByValue:true}}))
 const z=await p
 if(z.error||z.result.exceptionDetails)throw Error(JSON.stringify(z))
 return z.result.result.value
}
const invoke=request=>ev('window.__TAURI_INTERNALS__.invoke("research_data",'+JSON.stringify({request})+')')
try{
 await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__?.invoke)'))
 let points=0,wrong_day=0;const results=[];
 for(const q of cases){
  const r=await invoke({action:'run',id:q.run});
  assert.equal(r.id,q.run);assert.equal(r.day,q.day);assert.equal(r.corridor,q.corridor);
  assert.equal(r.geometry.coordinates.length,2);
  assert.deepEqual(r.identity_events.map(e=>[e.seq,e.kind]),[[1,'direction_change']]);
  assert.deepEqual(r.stops.map(s=>[s.station_id,s.code,s.arrival,s.departure]),q.stops);
  for(const [seconds,x,y] of q.samples){
   const f=await invoke({action:'frame',day:q.day,seconds});
   const m=f.filter(x=>x.id===q.run);assert.equal(m.length,1);
   assert.ok(Math.hypot(m[0].point[0]-x,m[0].point[1]-y)<1e-8);points++;
  }
  assert.ok(!(await invoke({action:'frame',day:q.negative,seconds:q.stops[1][2]})).some(p=>p.id===q.run));
  wrong_day++; results.push({run:q.run,day:q.day,points:q.samples.length});
 }
 const formal=process.env.RS_TURNBACK_FORMAL==="1"; const report={isolated_only:!formal,points,wrong_day,results};assert.equal(points,96);assert.equal(wrong_day,6);
 await writeFile(formal?'formal-turnback-six/native-verified.json':'turnback-fixture/native-verified.json',JSON.stringify(report));console.log(JSON.stringify(report));
}finally{ws.close()}
