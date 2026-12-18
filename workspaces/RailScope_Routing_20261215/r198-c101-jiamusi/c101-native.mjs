import {strict as assert} from 'node:assert'
import {readFile,writeFile} from 'node:fs/promises'
const q=JSON.parse(await readFile('isolated-c101/cases.json','utf8')),port=process.argv[2]??'9262'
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
 const r=await invoke({action:'run',id:q.run})
 assert.equal(r.id,q.run);assert.equal(r.day,q.day);assert.equal(r.corridor,q.corridor)
 assert.equal(r.geometry.coordinates.length,5)
 assert.deepEqual(r.identity_events.map(e=>[e.seq,e.kind]),[[3,'direction_change']])
 assert.equal(r.stops.length,6)
 assert.deepEqual(r.stops.map(s=>[s.station_id,s.code,s.arrival,s.departure]),q.stops)
 let n=0
 for(const [seconds,x,y] of q.samples){
  const f=await invoke({action:'frame',day:q.day,seconds})
  const m=f.filter(x=>x.id===q.run);assert.equal(m.length,1)
  assert.ok(Math.hypot(m[0].point[0]-x,m[0].point[1]-y)<1e-8);n++
 }
 for(const day of q.negative){
  const f=await invoke({action:'frame',day,seconds:q.ref_station_clock[0]})
  assert.ok(!f.some(p=>p.id===q.run))
 }
 const formal=process.env.RS_C101_FORMAL==="1"; const report={isolated_only:!formal,run:q.run,points:n,wrong_day:q.negative.length,explicit_reversal:true,dwell_seconds:q.ref_station_clock[1]-q.ref_station_clock[0],route_legs:5,formal_unchanged:!formal}
 await writeFile(formal?'formal-c101/native-verified.json':'isolated-c101/native-verified.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report))
}finally{ws.close()}
