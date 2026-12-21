// Opt-in test of the actual desktop control. No saved drafts or data mutations.
import {strict as assert} from 'node:assert'
import {writeFile} from 'node:fs/promises'
const [port,out]=process.argv.slice(2)
assert.match(port,/^\d{4,5}$/)
const base='http://127.0.0.1:'+port
const wait=async(f,name)=>{
 for(let i=0;i<180;i++){try{const v=await f();if(v)return v}catch{} await new Promise(r=>setTimeout(r,500))}
 throw new Error('Timed out: '+name)
}
const page=await wait(async()=> (await (await fetch(base+'/json/list')).json()).find(
 t=>t.type==='page'&&t.webSocketDebuggerUrl&&/tauri\.localhost|127\.0\.0\.1:1420/.test(t.url)),'desktop page')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((ok,bad)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',bad,{once:true})})
const requests=new Map();let serial=0
ws.addEventListener('message',({data})=>{
 const m=JSON.parse(data),req=requests.get(m.id)
 if(req){clearTimeout(req.timer);requests.delete(m.id);m.error?req.reject(m.error):req.resolve(m.result)}
})
const send=(method,params={})=>new Promise((resolve,reject)=>{
 const id=++serial, timer=setTimeout(()=>{requests.delete(id);reject(new Error(method))},40000)
 requests.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}))
})
const ev=async expression=>{
 const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
 if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
 return r.result.value
}
const request=(operation,args)=>ev('window.__TAURI_INTERNALS__.invoke("national_repair",'+JSON.stringify({
 snapshot:'china-osm-202609-v3',request:{action:'ports',query:{operation,...args}}
})+')')
async function choose(day,code){
 await wait(()=>ev('Array.from(document.querySelector("[aria-label=国铁运营日]")?.options??[]).some(o=>o.value==='+JSON.stringify(day)+')'),day+' exists')
 await ev('(()=>{const s=document.querySelector("[aria-label=国铁运营日]");s.value='+JSON.stringify(day)+';s.dispatchEvent(new Event("change",{bubbles:true}));})()')
 await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(code)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()')
 await wait(()=>ev('(()=>{const x=[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes('+JSON.stringify(code)+'));if(x){x.click();return true}})()'),code)
 await wait(()=>ev('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==='+JSON.stringify(code)),'right-side '+code)
 await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.includes("通道"))?.click()')
 return wait(()=>ev('(()=>{const c=document.querySelector(".shared-heading");return c&&[...c.children].map(x=>x.textContent)})()'),'two-column heading')
}

const log=[];
async function selectedChecks(code,day){
  await choose(day,code)
  const rows=await ev('Array.from(document.querySelectorAll("[data-testid=two-column-row]")).length')
  for(const i of [...new Set([0,Math.max(0,Math.floor((rows-1)/2)),Math.max(0,rows-2)])]){
    await ev('document.querySelectorAll("[data-testid=two-column-row]")['+i+'].closest(".shared-record").click()')
    await ev('[...document.querySelectorAll(".shared-insert-actions button")].find(x=>x.textContent==="核验选中行").click()')
    const messages=await wait(()=>ev('document.querySelector("[aria-label=选中行核验结果]")?.innerText'),'selected row '+code+':'+i)
    log.push({code,day,row:i+1,messages})
  }
}
try{
  await selectedChecks('G5604','2026-12-03');
  await selectedChecks('C1002','2026-12-03');
  assert.ok(log.filter(x=>x.code==='G5604').some(x=>x.messages.includes('30 段有向轨道通过')),JSON.stringify(log))
  assert.ok(log.filter(x=>x.code==='C1002').some(x=>x.messages.includes('465 段有向轨道通过')),JSON.stringify(log))
  assert.ok(log.filter(x=>x.code!=='V214').every(x=>x.messages.includes('有向轨道通过')),JSON.stringify(log))
}finally{await writeFile(out,JSON.stringify(log,null,2)+'\n');ws.close()}
