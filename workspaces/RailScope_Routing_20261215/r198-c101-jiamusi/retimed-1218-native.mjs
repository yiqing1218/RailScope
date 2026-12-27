import {strict as assert} from 'node:assert'
import {readFile,writeFile} from 'node:fs/promises'
const cases=JSON.parse(await readFile('formal-dated-1218-retimed/native-cases.json','utf8')),port=process.argv[2]??'9270'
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
 let verified_frames=0,wrong_day_checks=0;
 for(const q of cases){
  console.log('Checking',q.run);
  const t=await invoke({action:'run',id:q.run});
  assert.equal(t.day,q.day);assert.equal(t.corridor,q.corridor);
  assert.deepEqual(t.stops.map(s=>[s.station_id,s.code,s.arrival,s.departure]),q.stops);
  assert.equal(t.geometry.coordinates.length,q.stops.length-1);
  for(const [sec,xy] of q.samples){
   const p=(await invoke({action:'frame',day:q.day,seconds:sec})).filter(x=>x.id===q.run);
   assert.equal(p.length,1);
   assert.ok(Math.hypot(p[0].point[0]-xy[0],p[0].point[1]-xy[1])<1e-8);
   verified_frames++;
   assert.ok(!(await invoke({action:'frame',day:'2026-12-19',seconds:sec})).some(x=>x.id===q.run));
   wrong_day_checks++;
  }
 }
 const report={cases:cases.length,verified_frames,wrong_day_checks};
 await writeFile('formal-dated-1218-retimed/native-verified.json',JSON.stringify(report));console.log(JSON.stringify(report));
}finally{ws.close()}
