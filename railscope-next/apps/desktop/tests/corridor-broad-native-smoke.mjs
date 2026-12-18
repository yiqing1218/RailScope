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
  if(name==='哈佳线'){
    await fill(row,1,'哈')
    await wait(async()=>{const a=await options();return a.filter(x=>!x[1]).length>=2&&a.some(x=>x[0]===name)},'multiple eligible line names')
    await queryCell(row,1,'const e=c.querySelector("input");const x=[...c.querySelectorAll("[data-choice]")].find(x=>x.textContent==='+JSON.stringify(name)+');x.dispatchEvent(new MouseEvent("mousedown",{bubbles:true,cancelable:true}));x.click();e.blur();')
    await fill(row,1,'哈')
    await wait(async()=>{const a=await options();return a.filter(x=>!x[1]).length>=2&&a.some(x=>x[0]===name)},'line candidates before wheel')
    await wheelRoundTrip(row,1)
    await queryCell(row,1,'c.querySelector("input").blur()')
  }else await queryCell(row,1,'[...c.querySelectorAll("[data-choice]")].find(x=>x.textContent==='+JSON.stringify(name)+').click()')
}
async function wheelRoundTrip(row,col){
  const at=await queryCell(row,col,'const s=c.querySelector("input");s.scrollIntoView({block:"nearest"});s.focus({preventScroll:true});const r=s.getBoundingClientRect(),options=[...c.querySelectorAll("[data-choice]:not([data-action])")];return {x:r.left+r.width/2,y:r.top+r.height/2,i:options.findIndex(x=>x.getAttribute("aria-selected")==="true"),options:options.map(x=>x.dataset.choice)}')
  assert.ok(at.i>=0&&at.options.length>=2,"focused combobox has multiple real eligible choices")
  const d=at.i+1<at.options.length?1:-1
  const wheel=deltaY=>send("Input.dispatchMouseEvent",{type:"mouseWheel",x:at.x,y:at.y,deltaX:0,deltaY})
  const chosen=k=>queryCell(row,col,'return c.querySelector("[aria-selected=true]")?.dataset.choice==='+JSON.stringify(k))
  await wheel(100*d)
  await wait(()=>chosen(at.options[at.i+d]),'wheel goes to next eligible choice')
  await wheel(-100*d)
  await wait(()=>chosen(at.options[at.i]),'reverse wheel returns to original eligible choice')
}

async function capture(name){
 if(!out)return
 const p=await send('Page.captureScreenshot',{format:'png'})
 await writeFile(out+'-'+name+'.png',Buffer.from(p.data,'base64'))
}


const currentLine=(i)=>queryCell(i,1,'return c.querySelector("input")?.value')
const selectRow=i=>ev('document.querySelectorAll("[data-testid=two-column-row]")['+i+'].closest(".shared-record").click()')
const activeRow=i=>ev('document.querySelectorAll("[data-testid=two-column-row]")['+i+'].closest(".shared-record").dataset.active==="true"')
const insertAfter=()=>ev('[...document.querySelectorAll(".shared-insert-toolbar button")].find(x=>x.textContent==="下方插入").click()')
const selectedEnd=i=>queryCell(i,0,'return c.querySelector("input")?.value')
const menu=i=>queryCell(i,0,'return [...c.querySelectorAll("[data-choice]")].map(x=>x.textContent)')
async function findEndpoint(i,needle) {
 return wait(()=>queryCell(i,0,'const e=c.querySelector("input");if(document.activeElement!==e)e.focus();return [...c.querySelectorAll("[data-choice]")].some(x=>x.textContent.includes('+JSON.stringify(needle)+'))'),needle)
}
try {
 await wait(()=>ev('(()=>{if(document.querySelector("[aria-label=国铁运营日]"))return true;const b=document.querySelector("[aria-label=国铁运行]");if(!b||b.disabled)return false;document.querySelector("[aria-label=退出介绍]")?.click();b.click();return false})()'),'open national mode')
 await choose('2026-12-03','G7027')
 const original=await list()
 assert.ok(original.length>=2&&original.every(x=>x[0]===2))
 assert.ok(await ev('document.querySelectorAll(".shared-record[data-state=bound] .shared-row-label[data-tone=checked]").length>0'))
 assert.equal(original.at(-1)[2],'—')
 await capture('bound-G7027')
 console.log('G7027 original checked rows verified')
 await choose('2026-12-18','C101')
 const baseRows=await list()
 await pickLine(0,'绥佳线')
 assert.equal(await currentLine(0),'绥佳线')
 await selectRow(0)
 await wait(()=>activeRow(0),'first row selected')
 await insertAfter()
 await wait(async()=> (await list()).length===baseRows.length+1&&await activeRow(1),'row added after first row')
 assert.match(await selectedEnd(1),/^$/)
 await pickLine(1,'哈佳线')
 assert.equal(await currentLine(1),'哈佳线')
 await findEndpoint(1,'91 m')
 assert.ok((await menu(1)).some(s=>s.includes('渡线')))
 await queryCell(1,0,'[...c.querySelectorAll("[data-choice]")].find(x=>x.textContent.includes("91 m")).click()')
 assert.match(await selectedEnd(1),/渡线 91 m/)
 const endState=await list()
 assert.deepEqual(endState.at(-1),baseRows.at(-1))
 await capture('C101-exact-crossover')
 await ev('[...document.querySelectorAll(".shared-actions button")].find(x=>x.textContent==="保存编排草稿").click()')
 await wait(()=>ev('[...document.querySelectorAll(".shared-route-table [role=status]")].some(x=>x.textContent.includes("草稿已保存"))'),'draft saved in isolated profile')
 await choose('2026-12-03','G7027')
 await choose('2026-12-18','C101')
 await wait(async()=> (await selectedEnd(1))?.includes('91 m'),'draft restored in same dated run')
 console.log(JSON.stringify({preservedBoundG7027:true,statement:'绥佳线→实际渡线→哈佳线',exactCrossover:true,terminalUnchanged:true,savedAndRestoredDraft:true}))
}finally{ws.close()}
