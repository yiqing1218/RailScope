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

const station=(id)=>({id,group:true})
const ggq=station('946e5bd7-116b-58a9-8890-ddb6ec71159f')
const xja=station('d3416d25-4d9b-5a3c-a3b8-208c6b1986a2')
const first=()=>queryCell(0,1,'return c.querySelector("input").value')
const terminal=()=>ev('Array.from(document.querySelectorAll("[data-testid=two-column-row]")).at(-1)?.querySelector("input")?.value')
const candidate=()=>queryCell(0,1,'return [...c.querySelectorAll("[data-choice]")].find(n=>n.textContent==="广深线")?.dataset.evidence')
const action="把地图选择用于当前通道"
const getMap='(()=>{const e=document.getElementById("root");const k=Object.keys(e).find(k=>k.startsWith("__reactContainer$"));const root=e[k].stateNode.current;const queue=[root];while(queue.length){const f=queue.pop();const m=f.memoizedProps?.map?.map;if(m?.queryRenderedFeatures&&m?.jumpTo)return m;if(f.child)queue.push(f.child);if(f.sibling)queue.push(f.sibling)}})()'
try {
 await wait(()=>ev('(()=>{if(document.querySelector("[aria-label=国铁运营日]"))return true;const b=document.querySelector("[aria-label=国铁运行]");if(!b||b.disabled)return false;document.querySelector("[aria-label=退出介绍]")?.click();b.click();return false})()'),'open national mode after map initialization')
 const r=await request('anchor_lines',{from:ggq,to:xja,name:'广深'})
 assert.equal(r.options.length,0,'old strict requirement reproduces the missing option')
 for (const day of ['2026-12-18','2026-12-03']) {
  await choose(day,'G6567')
  assert.equal(await first(),'')
  assert.match(await terminal(),/香港西九龙/)
  await queryCell(0,1,'c.querySelector("input").focus()')
  const note = await wait(candidate,'Guangzhou East displays Guangshen without typing')
  assert.match(note,/附近线路|起点可选/)
  await fill(0,1,'广深')
  assert.match(await wait(candidate,'filtered Guangshen'),/待核验/)
  await queryCell(0,1,'[...c.querySelectorAll("[data-choice]")].find(n=>n.textContent==="广深线").click()')
  assert.equal(await first(),'广深线')
  await queryCell(0,0,'c.querySelector("input").focus()')
  await wait(()=>queryCell(0,0,'return [...c.querySelectorAll("[data-choice]")].some(n=>n.dataset.evidence?.includes("站场归属待核验"))'),'real rail ports even without station graph membership')
  await queryCell(0,0,'c.querySelector("input").blur()')
  assert.ok(await ev('[...document.querySelectorAll(".shared-actions button")].find(x=>x.textContent==="校验并预览").disabled'))
  await capture('G6567-'+day)
 }
 await ev('[...document.querySelectorAll(".shared-actions button")].find(x=>x.textContent==="恢复原通道").click()')
 assert.equal(await first(),'')
 await ev('document.querySelector("[data-testid=two-column-row]").click()')
 const spot=[113.34375127393507,23.146984429124732]
 const renderId=3949289968656353
 console.log('G6567 for both dates and draft rail ports verified')
 const hit=await wait(()=>ev('(()=>{const m='+getMap+';if(!m)return;if(Math.abs(m.getCenter().lng-'+spot[0]+')>.002||m.getZoom()<17){m.stop().jumpTo({center:'+JSON.stringify(spot)+',zoom:18.3});return}if(!m.areTilesLoaded())return;const X=m.project('+JSON.stringify(spot)+');const layers=m.getStyle().layers.filter(x=>/^rail-/.test(x.id)&&x.type==="line").map(x=>x.id);for(let dx=-25;dx<=25;dx+=2)for(let dy=-18;dy<=18;dy+=2){const p=new X.constructor(X.x+dx,X.y+dy);const f=m.queryRenderedFeatures([[p.x-2,p.y-2],[p.x+2,p.y+2]],{layers}).find(x=>x.id==='+renderId+');if(f)return {x:p.x,y:p.y,feature:f.id}}})()'),'rendered Guangshen rail geometry')
 await ev('(()=>{const m='+getMap+';const X=m.project('+JSON.stringify(spot)+');const p=new X.constructor('+hit.x+','+hit.y+');m.fire("click",{point:p,lngLat:m.unproject(p),originalEvent:new MouseEvent("click")})})()')

 await wait(()=>ev('[...document.querySelectorAll(".map-corridor-action button")].some(b=>b.textContent==='+JSON.stringify(action)+')'),'explicit map-to-corridor action')
 assert.equal(await first(),'','map click alone must not fill the row')
 await ev('[...document.querySelectorAll(".map-corridor-action button")].find(b=>b.textContent==='+JSON.stringify(action)+').click()')
 await wait(async()=>{
  const picked=await first()
  if(picked==='广深线')return true
  return ev('(()=>{const b=[...document.querySelectorAll("[aria-label=地图线路候选] button")].find(v=>v.textContent==="广深线");if(b){b.click();return true}})()')
 },'map choice fills Guangshen')
 assert.equal(await first(),'广深线')
 assert.match(await terminal(),/香港西九龙/)
 assert.match(await ev('document.querySelector(".national-inspector-heading h2")?.textContent'),/G6567/)
 await capture('G6567-map-linked')
 await ev('[...document.querySelectorAll(".shared-insert-toolbar button")].find(b=>b.textContent==="下方插入").click()')
 await wait(()=>queryCell(1,0,'const input=c.querySelector("input");if(!input)return false;if(document.activeElement!==input)input.focus();return [...c.querySelectorAll("[data-choice]")].some(n=>n.textContent==="广州新塘 · 车站")'),'Guangshen lists Xintang without typing')
 await capture('G6567-next-places')
 await queryCell(1,0,'[...c.querySelectorAll("[data-choice]")].find(n=>n.textContent==="广州新塘 · 车站").click()')
 assert.match(await queryCell(1,0,'return c.querySelector("input").value'),/广州新塘/)
 await queryCell(1,1,'c.querySelector("input").focus()')
 await wait(()=>queryCell(1,1,'return [...c.querySelectorAll("[data-choice]")].some(n=>n.textContent==="广深线")'),'Xintang outgoing line options')
 assert.match(await terminal(),/香港西九龙/)
 console.log(JSON.stringify({oldEmptyReproduced:true,guangzhouEastBothDates:true,startsEvenWhenDifferentTerminus:true,usesExactMapPick:true,explicitFillOnly:true,lineListsNextNamedPlaces:true,pickedPlaceFiltersNextLine:true,doesNotApplyOrWrite:true}))
} finally {ws.close()}
