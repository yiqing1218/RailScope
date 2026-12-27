import {strict as assert} from 'node:assert'
import {readFile,writeFile} from 'node:fs/promises'
const folder=process.env.RS_REUSE_REPORT??'formal-dated-exact-reuse'; const cases=JSON.parse(await readFile(folder+'/native-cases.json','utf8')),port=process.argv[2]??'9269'
const wait=async(f)=>{for(let i=0;i<160;i++){try{const v=await f();if(v)return v}catch{} await new Promise(r=>setTimeout(r,500))}throw Error('native IPC startup timed out')}
const page=await wait(async()=> (await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(t=>t.type==='page'&&t.webSocketDebuggerUrl&&t.url.includes('tauri.localhost')))
const ws=new WebSocket(page.webSocketDebuggerUrl);await new Promise((y,n)=>{ws.onopen=y;ws.onerror=n})
let serial=0;const pend=new Map()
ws.onmessage=e=>{const m=JSON.parse(e.data),f=pend.get(m.id); if(f){clearTimeout(f.t);pend.delete(m.id);f.r(m)}}
async function ev(expression){
 const id=++serial,p=new Promise((r,j)=>{const t=setTimeout(()=>{pend.delete(id);j(Error('native RPC timeout'))},65000);pend.set(id,{r,t})});
 ws.send(JSON.stringify({id,method:'Runtime.evaluate',params:{expression,awaitPromise:true,returnByValue:true}}))
 const z=await p
 if(z.error||z.result.exceptionDetails)throw Error(JSON.stringify(z))
 return z.result.result.value
}
const invoke=request=>ev('window.__TAURI_INTERNALS__.invoke("research_data",'+JSON.stringify({request})+')')
try{
 await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__?.invoke)'));
 const run=async id=>ev('(async()=>{const r=await window.__TAURI_INTERNALS__.invoke("research_data",{request:{action:"run",id:'+JSON.stringify(id)+'}});return [r.id,r.day,r.corridor,r.stops.map(s=>[s.station_id,s.code,s.arrival,s.departure]),r.geometry.coordinates.length]})()');
 const pos=async(id,day,seconds)=>ev('(async()=>{const f=await window.__TAURI_INTERNALS__.invoke("research_data",{request:{action:"frame",day:'+JSON.stringify(day)+',seconds:'+seconds+'}});return f.filter(x=>x.id==='+JSON.stringify(id)+').map(x=>x.point)})()');
 let positives=0,wrong_day_checks=0;
 for(const q of cases){
  console.log("Checking",q.day,q.target); const s=await run(q.source); const t=await run(q.target);
  assert.deepEqual(s.slice(0,3),[q.source,q.source_day,q.corridor]);
  assert.deepEqual(t.slice(0,3),[q.target,q.day,q.corridor]);
  assert.deepEqual(t.slice(3),s.slice(3));
  assert.equal(t[3].length,q.stop_count);
  for(const clock of q.seconds){
    const p0=await pos(q.source,q.source_day,clock); const p1=await pos(q.target,q.day,clock);
    assert.equal(p0.length,1);assert.deepEqual(p1,p0);positives++;
  }
  assert.deepEqual(await pos(q.target,q.source_day,q.seconds[0]),[]);wrong_day_checks++;
 }
 const r={days:new Set(cases.map(c=>c.day)).size,cases:cases.length,positives,wrong_day_checks};await writeFile(folder+'/native-verified.json',JSON.stringify(r));console.log(JSON.stringify(r));
}finally{ws.close()}
