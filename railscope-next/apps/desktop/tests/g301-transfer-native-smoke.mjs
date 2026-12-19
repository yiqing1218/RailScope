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
const list=()=>ev('[...document.querySelectorAll("[data-testid=two-column-row]")].map(n=>[n.children.length,...[...n.children].map(c=>c.querySelector("input")?.value||c.querySelector("input")?.placeholder||c.textContent.trim())])')
const queryCell=(row,col,expr)=>ev('(()=>{const c=document.querySelectorAll("[data-testid=two-column-row]")['+row+'].children['+col+'];'+expr+'})()')
const fill=(row,col,phrase)=>queryCell(row,col,'const e=c.querySelector("input");e.focus();Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(phrase)+');e.dispatchEvent(new Event("input",{bubbles:true}))')
async function pickLine(row,name){
  await fill(row,1,name)
  const options=()=>queryCell(row,1,'return [...c.querySelectorAll("[data-choice]")].map(o=>[o.textContent,o.dataset.action??null])')
  const found=await wait(async()=>{const a=await options();return a.some(x=>x[0]===name||x[1])&&a},name+' or deliberate line-first search')
  if(!found.some(x=>x[0]===name)){
    await queryCell(row,1,'c.querySelector("[data-action=true]").click()')
    await wait(async()=> (await options()).some(x=>x[0]===name),name+' exact candidate')
  }
  await queryCell(row,1,'[...c.querySelectorAll("[data-choice]")].find(n=>n.textContent==='+JSON.stringify(name)+').click()')
}
async function options(row,col){
 return queryCell(row,col,'return [...c.querySelectorAll("[data-choice]")].map(x=>({name:x.textContent,evidence:x.dataset.evidence}))')
}
const focus=(row,col)=>queryCell(row,col,'c.querySelector("input").focus()')
const blur=(row,col)=>queryCell(row,col,'c.querySelector("input").blur()')
const pick=(row,col,name)=>queryCell(row,col,'[...c.querySelectorAll("[data-choice]")].find(x=>x.textContent.startsWith('+JSON.stringify(name)+')).click()')
async function insertBelow(row){
 await queryCell(row,0,'c.closest("[role=group]").click()')
 await ev('[...document.querySelectorAll(".shared-insert-toolbar button")].find(b=>b.textContent==="下方插入").click()')
 await wait(()=>ev('document.activeElement?.classList.contains("shared-record")'),'row focus animation complete')
}
const place=async(name)=> (await request('search_places',{name})).find(x=>x.name===name)
const line=async(name)=> (await request('anchor_lines',{from:null,to:null,name})).options.find(x=>x.name===name)
try {
 await wait(()=>ev('(()=>{if(document.querySelector("[aria-label=国铁运营日]"))return true;const b=document.querySelector("[aria-label=国铁运行]");if(!b||b.disabled)return false;document.querySelector("[aria-label=退出介绍]")?.click();b.click();return false})()'),'open national mode')
 await choose('2026-12-18','G301')
 const terminal=(await list()).at(-1)[1]
 assert.match(terminal,/广州南/)
 await pickLine(0,'北京联络线')
 await blur(0,1)
 await insertBelow(0)
 await pickLine(1,'北京直通线')
 await blur(1,1)
 await focus(1,0)
 const via=await wait(async()=> (await options(1,0)).find(x=>x.name.startsWith('经 京沪线')),'intermediate Jinghu option')
 assert.match(via.evidence,/实体道岔/)
 assert.match(via.evidence,/实际线路分界/)
 await pick(1,0,via.name)
 let rows=await list()
 assert.equal(rows[0][2],'北京联络线')
 assert.equal(rows[1][2],'京沪线')
 assert.equal(rows[2][2],'北京直通线')
 assert.equal(rows.at(-1)[1],terminal)
 assert.equal(await ev('document.querySelectorAll(".shared-row-label[title^=\\"osm:node:\\"]").length>=2'),true)
 if(process.env.RS_SMOKE_BRANCHES==='yes'){
  await queryCell(1,0,'c.closest("[role=group]").click()')
  const clickAction=name=>ev('[...document.querySelectorAll(".shared-insert-toolbar button")].find(x=>x.textContent==='+JSON.stringify(name)+').click()')
  const status=()=>ev('document.querySelector("[aria-label=选中行分叉候选]")?.textContent')
  await clickAction('两端查分叉')
  await wait(async()=>{const s=await status();return s&&/两端点 · [1-9]/.test(s)&&s},'directed route between explicit ports')
  assert.match(await status(),/京沪线/)
  await clickAction('端点找线路')
  await wait(async()=>{const s=await status();return s&&/端点到选定线路 · [1-9]/.test(s)&&s},'directed route from endpoint to line')
  assert.match(await status(),/只核实有向实体拓扑/)
 }
 // Insert the station under the Beijing Straight Through line, then set its
 // outgoing line by opening the unfiltered picklist; do not type a line name.
 await insertBelow(2)
 await fill(3,0,'北京西')
 await wait(async()=> (await options(3,0)).some(x=>x.name.startsWith('北京西 · 车站')),'Beijing West stop option')
 await pick(3,0,'北京西 · 车站')
 await blur(3,0)
 await focus(3,1)
 const west=await wait(async()=>{const a=await options(3,1);return ['西长线','京广高速京西联络线','北京直通线','京雄城际线'].every(n=>a.some(x=>x.name===n))&&a},'unfiltered four station lines')
 for(const n of ['京广高速京西联络线','北京直通线','京雄城际线'])assert.match(west.find(x=>x.name===n).evidence,/原始里程标记/)
 assert.equal(await ev('document.querySelectorAll(".shared-row-label[title^=\\\"osm:node:\\\"]").length===2'),true)
 assert.equal(await ev('[...document.querySelectorAll(".shared-row-label")].some(x=>x.textContent.includes("line_member"))'),false)
 const p=await send('Page.captureScreenshot',{format:'png'})
 if(out)await writeFile(out+'-g301-catalog.png',Buffer.from(p.data,'base64'))
 await blur(3,1)
 // Named signal/junction uses the same native station-group line catalogue,
 // but remains a distinct ID from the passenger station.
 const junction=await place('安亭北线路所'), station=await place('安亭北')
 assert.ok(junction&&station)
 assert.notEqual(junction.id,station.id)
 const junctionLines=await request('draft_line_choices',{from:{id:junction.id,group:true},to:null,name:null,line_id:null,edge_id:null})
 assert.ok(junctionLines.options.some(x=>x.name.includes('沪宁')))
 console.log(JSON.stringify({via,west,junctionLines:junctionLines.options,originalTerminusPreserved:true,noDbWrites:true}))
} finally {ws.close()}
