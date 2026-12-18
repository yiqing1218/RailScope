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
try{
 await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__?.invoke) && !!document.querySelector("[aria-label=国铁运营日]")'),'IPC and national inspector')
 const confirmed=await choose('2026-12-03','G7027')
 assert.deepEqual(confirmed,['端点','线路（驶向下一端点）'])
 const one=await list()
 assert.ok(one.length>=2&&one.every(r=>r[0]===2)&&one.at(-1)[2]==='—')
 assert.ok(await ev('document.querySelectorAll(".shared-record[data-state=bound] .shared-row-label[data-tone=checked]").length>0'))
 assert.ok(one.every(r=>!r[1].startsWith('仙林')),'an ordinary timetable stop must not be injected as an endpoint')
 await capture('G7027')
 const pending=await choose('2026-12-18','C101')
 assert.deepEqual(pending,confirmed)
 const before=await list()
 assert.ok(before.every(r=>r[0]===2))
 assert.match(before[0][1],/哈尔滨/)
 assert.match(before.at(-1)[1],/鹤岗/)
 assert.ok(await ev('!!document.querySelector(".shared-record[data-state=failed]")'))
 const tools='.shared-insert-toolbar'
 const buttons=()=>ev('Array.from(document.querySelectorAll(".shared-insert-toolbar button")).map(x=>[x.textContent,x.disabled])')
 const select=i=>ev('document.querySelectorAll("[data-testid=two-column-row]")['+i+'].click()')
 const press=name=>ev('[...document.querySelectorAll(".shared-insert-toolbar button")].find(x=>x.textContent==='+JSON.stringify(name)+').click()')
 const state=async name=>(await buttons()).find(x=>x[0]===name)?.[1]
 assert.equal(await ev('document.querySelectorAll(".shared-insert-toolbar").length'),1)
 assert.equal(await state('上方插入'),true)
 assert.equal(await state('下方插入'),true)
 assert.equal(await ev('[...document.querySelectorAll(".shared-record button")].some(x=>/插入/.test(x.textContent))'),false)
 await select(0)
 assert.equal(await state('上方插入'),true)
 assert.equal(await state('下方插入'),false)
 await press('下方插入')
 assert.equal((await list()).length,before.length+1)
 assert.equal(await ev('document.querySelector("[data-active=true] .shared-grid")?.children[0].querySelector("input")?.placeholder'),'输入站名、线路所名或下拉')
 await press('移除插入行')
 assert.deepEqual(await list(),before)
 await select(before.length-1)
 assert.equal(await state('下方插入'),true)
 assert.equal(await state('上方插入'),false)
 await press('上方插入')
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
 // Also prove the isolated *continuous* positive route on real mapped nodes,
 // rather than relying on the dropdown result alone. This is not C101's assigned route.
 const real=direct.options.find(x=>x.connector?.some(e=>e[0]==='25d46bf7-5eaa-5143-b590-df9b98b714c5'))
 const start='cd074e00-a46b-5219-a973-b2b6efbf4459',end='cd8a2e8c-f3be-570e-b8f9-5c60033cb5b4'
 const steps=[{entry:start,exit:start,line:incoming.id,connector:[]},
  {entry:real.entry,exit:real.id,line:h.id,connector:real.connector},
  {entry:end,exit:end,line:null,connector:[]}]
 const connected=await request('compose_channel',{name:'隔离验收 佳木斯渡线',steps})
 assert.deepEqual(connected.corridor.edge_refs.map(x=>[x.edge_id,x.forward]),[
  ['e18d5a3b-063f-508b-a47a-8302ef0c90bd',true],
  ['25d46bf7-5eaa-5143-b590-df9b98b714c5',true],
  ['19c76130-f3e6-5ec5-bffe-706c62243d0c',true]])
 const reversed=steps.map((x,i)=>i!==1?x:{...x,connector:x.connector.map(([edge,forward])=>[edge,!forward])})
 const rejected=await ev('window.__TAURI_INTERNALS__.invoke("national_repair",'+JSON.stringify({
  snapshot:'china-osm-202609-v3',request:{action:'ports',query:{operation:'compose_channel',name:'隔离反例 反向渡线',steps:reversed}}
 })+').then(()=>({ok:true}),e=>({ok:false,message:String(e)}))')
 assert.equal(rejected.ok,false)
 assert.match(rejected.message,/渡线/)
 const endpointFirst=await request('anchor_lines',{from:{id:start,group:false},to:{id:real.entry,group:false},name:''})
 assert.ok(endpointFirst.options.some(x=>x.id===incoming.id))
 assert.ok(!endpointFirst.options.some(x=>x.id===h.id))

 await pickLine(0,'绥佳线')
 await pickLine(1,'哈佳线')
 await queryCell(1,0,'c.querySelector("input").focus()')
 await wait(()=>queryCell(1,0,'return [...c.querySelectorAll("[data-choice]")].some(x=>x.textContent.includes("91 m"))'),'91m connector in actual dropdown')
 assert.equal(await queryCell(1,0,'return c.querySelectorAll("input[role=combobox]").length'),1)
 assert.equal(await queryCell(1,0,'return c.querySelectorAll("select").length'),0)
 await queryCell(1,0,'const o=[...c.querySelectorAll("[data-choice]")].find(x=>x.textContent.includes("91 m"));o.click();c.querySelector("input").blur();c.querySelector("input").focus()')
 await wait(()=>queryCell(1,0,'return c.querySelector("[aria-selected=true]")?.textContent.includes("91 m")'),'91m selected in new dropdown')
 assert.match(await queryCell(1,0,'return c.querySelector("input").value'),/渡线 91 m/)
 await wheelRoundTrip(1,0)
 await queryCell(1,0,'c.querySelector("input").blur()')
 assert.deepEqual((await list()).at(-1),before.at(-1),'fixed terminus was not changed')
 await ev('[...document.querySelectorAll(".shared-actions button")].find(x=>x.textContent==="保存编排草稿").click()')
 await wait(()=>ev('[...document.querySelectorAll(".shared-route-table [role=status]")].some(x=>x.textContent.includes("草稿已保存"))'),'draft persistence confirmation')
 await choose('2026-12-03','G7027')
 await choose('2026-12-18','C101')
 await wait(()=>queryCell(1,0,'return c.querySelector("input")?.value.includes("91 m")'),'dated draft read back')
 await capture('C101')
 console.log(JSON.stringify({confirmed:one.length,c101:before.length,inserted:after.length,direct:direct.direct_count,crossovers:direct.crossover_count,insertToolbar:true,localCrossoverVerified:true,wheelLineAndPort:true,verifiedRowsPrefilled:true,singleTextBox:true}))
}finally{ws.close()}
