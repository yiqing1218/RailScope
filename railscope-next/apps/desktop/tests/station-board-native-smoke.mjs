// Opt-in native smoke; read-only official timetable and an isolated desktop profile.
import {strict as assert} from 'node:assert'
import {writeFile} from 'node:fs/promises'
const [port,out]=process.argv.slice(2)
assert.match(port,/^\d{4,5}$/)
const base='http://127.0.0.1:'+port
const run='GTFS:20261218:52000G731402', code='G7314'
const wait=async(f,name)=>{
 for(let i=0;i<140;i++){try{const v=await f();if(v)return v}catch{} await new Promise(r=>setTimeout(r,400))}
 throw new Error('Timed out: '+name)
}
const page=await wait(async()=> (await (await fetch(base+'/json/list')).json()).find(
 t=>t.type==='page'&&t.webSocketDebuggerUrl&&t.url.includes('tauri.localhost')),'isolated desktop page')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((ok,bad)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',bad,{once:true})})
const requests=new Map();let serial=0
ws.addEventListener('message',({data})=>{
 const m=JSON.parse(data),req=requests.get(m.id)
 if(req){clearTimeout(req.timer);requests.delete(m.id);m.error?req.reject(m.error):req.resolve(m.result)}
})
const send=(method,params={})=>new Promise((resolve,reject)=>{
 const id=++serial, timer=setTimeout(()=>{requests.delete(id);reject(new Error(method))},20000)
 requests.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}))
})
const ev=async expression=>{
 const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
 if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
 return r.result.value
}
const lookup=(day,id)=>ev('window.__TAURI_INTERNALS__.invoke("station_board_evidence",'+JSON.stringify({day,id})+')')
try{
 await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__?.invoke)'),'native IPC ready')
 const rows=await lookup('2026-12-18',run)
 assert.ok(rows.some(r=>r.station==='AOH'&&r.code===code&&r.departure==='20:34'&&r.gate.includes('20A')&&r.gate.includes('21A')))
 assert.deepEqual(await lookup('2026-12-03',run),[])
 assert.deepEqual(await lookup('2026-12-18','unrelated-run'),[])
 await wait(()=>ev('!!document.querySelector("[aria-label=国铁运营日]")'),'national inspector')
 await ev('(()=>{const s=document.querySelector("[aria-label=国铁运营日]");s.value="2026-12-18";s.dispatchEvent(new Event("change",{bubbles:true}));})()')
 await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"G7314");e.dispatchEvent(new Event("input",{bubbles:true}));})()')
 await wait(()=>ev('(()=>{const x=[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes("G7314"));if(x){x.click();return true}})()'),'G7314 search result')
 await wait(()=>ev('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==="G7314"'),'right-side G7314')
 await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.includes("时刻"))?.click()')
 const ui=await wait(()=>ev('document.querySelector(".station-board-evidence")?.innerText'),'station evidence boxes')
 assert.match(ui,/20A、21A/)
 assert.match(ui,/检票口不是站台/)
 assert.match(ui,/20:34/)
 if(out){
  const pic=await send('Page.captureScreenshot',{format:'png'})
  await writeFile(out,Buffer.from(pic.data,'base64'))
 }
 console.log(JSON.stringify({rows:rows.length,wrongDate:'empty',wrongRun:'empty',ui}))
}finally{ws.close()}
