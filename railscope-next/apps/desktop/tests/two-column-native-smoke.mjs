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
 await ev('(()=>{const s=document.querySelector("[aria-label=国铁运营日]");s.value='+JSON.stringify(day)+';s.dispatchEvent(new Event("change",{bubbles:true}));})()')
 await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(code)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()')
 await wait(()=>ev('(()=>{const x=[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes('+JSON.stringify(code)+'));if(x){x.click();return true}})()'),code)
 await wait(()=>ev('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==='+JSON.stringify(code)),'right-side '+code)
 await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.includes("通道"))?.click()')
 return wait(()=>ev('(()=>{const c=document.querySelector(".shared-heading");return c&&[...c.children].map(x=>x.textContent)})()'),'two-column heading')
}
const list=()=>ev('[...document.querySelectorAll("[data-testid=two-column-row]")].map(n=>[n.children.length,n.children[0].textContent.trim(),n.children[1].textContent.trim()])')
const queryCell=(row,col,expr)=>ev('(()=>{const c=document.querySelectorAll("[data-testid=two-column-row]")['+row+'].children['+col+'];'+expr+'})()')
const summary=(row,col)=>queryCell(row,col,'c.querySelector("summary")?.click()')
const fill=(row,col,phrase)=>queryCell(row,col,'const e=c.querySelector("input");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(phrase)+');e.dispatchEvent(new Event("input",{bubbles:true}))')
async function pickLine(row,name){
 await summary(row,1)
 await queryCell(row,1,'[...c.querySelectorAll("button")].find(x=>x.textContent.includes("先选线路"))?.click()')
 await fill(row,1,name)
 await wait(()=>queryCell(row,1,'return [...(c.querySelector("select")?.options??[])].some(x=>x.textContent==='+JSON.stringify(name)+')'),name+' in actual dropdown')
 await queryCell(row,1,'const s=c.querySelector("select");s.value=[...s.options].find(x=>x.textContent==='+JSON.stringify(name)+').value;s.dispatchEvent(new Event("change",{bubbles:true}))')
 await summary(row,1)
}

async function capture(name){
 if(!out)return
 const p=await send('Page.captureScreenshot',{format:'png'})
 await writeFile(out+'-'+name+'.png',Buffer.from(p.data,'base64'))
}
try{
 await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__?.invoke) && !!document.querySelector("[aria-label=国铁运营日]")'),'IPC and national inspector')
 const confirmed=await choose('2026-12-03','G7027')
 assert.deepEqual(confirmed,['端点','线路（驶向下一端点）'])
 const one=await list()
 assert.ok(one.length>=2&&one.every(r=>r[0]===2)&&one.at(-1)[2]==='—')
 assert.ok(one.every(r=>!r[1].startsWith('仙林')),'an ordinary timetable stop must not be injected as an endpoint')
 await capture('G7027')
 const pending=await choose('2026-12-18','C101')
 assert.deepEqual(pending,confirmed)
 const before=await list()
 assert.ok(before.every(r=>r[0]===2))
 assert.match(before[0][1],/哈尔滨/)
 assert.match(before.at(-1)[1],/鹤岗/)
 assert.ok(await ev('!!document.querySelector(".shared-record[data-state=failed]")'))
 await ev('[...document.querySelectorAll(".shared-row-tools button")].find(x=>x.textContent==="下方插入端点").click()')
 const after=await list()
 assert.equal(after.length,before.length+1)
 assert.deepEqual(after[0],before[0])
 assert.deepEqual(after.slice(2),before.slice(1))
 const options=await request('anchor_lines',{from:null,to:null,name:'绥佳'})
 const incoming=options.options.find(x=>x.name==='绥佳线')
 assert.ok(incoming,'operating member tracks must be searchable when aggregate line status is unknown')
 const h=(await request('anchor_lines',{from:null,to:null,name:'哈佳'})).options.find(x=>x.name==='哈佳线')
 assert.ok(h)
 const direct=await request('transfer_points',{incoming:incoming.id,outgoing:h.id,group:null})
 assert.equal(direct.direct_count,0,'current map does not prove a direct junction')
 assert.ok(direct.options.some(x=>x.entry!==x.id && x.connector?.some(e=>e[0]==='25d46bf7-5eaa-5143-b590-df9b98b714c5')),
  'OSM 1082701734 must retain both actual endpoints')
 assert.ok(direct.crossover_count>=5)
 await pickLine(0,'绥佳线')
 await pickLine(1,'哈佳线')
 await summary(1,0)
 await wait(()=>queryCell(1,0,'return [...(c.querySelector("select")?.options??[])].some(x=>x.textContent.includes("91 m"))'),'91m connector in actual dropdown')
 await queryCell(1,0,'const s=c.querySelector("select");s.value=[...s.options].find(x=>x.textContent.includes("91 m")).value;s.dispatchEvent(new Event("change",{bubbles:true}))')
 const chosen=await queryCell(1,0,'return c.querySelector("summary").textContent.trim()')
 assert.match(chosen,/渡线 91 m/)
 assert.deepEqual((await list()).at(-1),before.at(-1),'fixed terminus was not changed')
 await summary(1,0)
 await ev('[...document.querySelectorAll(".shared-actions button")].find(x=>x.textContent==="保存编排草稿").click()')
 await wait(()=>ev('document.querySelector(".shared-route-table [role=status]")?.textContent.includes("草稿已保存")'),'draft persistence confirmation')
 await choose('2026-12-03','G7027')
 await choose('2026-12-18','C101')
 await wait(()=>queryCell(1,0,'return c.querySelector("summary")?.textContent.includes("91 m")'),'dated draft read back')
 await capture('C101')
 console.log(JSON.stringify({confirmed:one.length,c101:before.length,inserted:after.length,direct:direct.direct_count,crossovers:direct.crossover_count}))
}finally{ws.close()}
