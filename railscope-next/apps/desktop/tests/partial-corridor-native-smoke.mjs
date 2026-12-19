import assert from 'node:assert/strict'
import {writeFile} from 'node:fs/promises'
// Start an isolated launcher/WebView with RAILSCOPE_REPAIR_START_SNAPSHOT,
// RAILSCOPE_NEXT_RESEARCH and RAILSCOPE_NEXT_PARTIAL before running.
const [snapshot,day,run,output]=process.argv.slice(2)
assert.ok(output,'usage: node partial-corridor-native-smoke.mjs SNAPSHOT DAY RUN-ID output.json')
const base=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9257'
assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
const pause=ms=>new Promise(r=>setTimeout(r,ms))
async function wait(f,msg){
  for(let i=0;i<900;i++){try{const value=await f();if(value)return value}catch{}await pause(400)}
  throw Error('Timed out '+msg)
}
const page=await wait(async()=>(await(await fetch(base+'/json/list')).json()).find(p=>
  p.type==='page'&&p.webSocketDebuggerUrl&&/tauri\.localhost|127\.0\.0\.1:1420/.test(p.url)),'native WebView')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((ok,bad)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',bad,{once:true})})
let serial=0
const pending=new Map()
ws.addEventListener('message',({data})=>{
  const r=JSON.parse(data);const p=pending.get(r.id)
  if(p){pending.delete(r.id);clearTimeout(p.timer);r.error?p.bad(r.error):p.ok(r.result)}
})
const msg=(method,params={})=>new Promise((ok,bad)=>{
  const id=++serial
  pending.set(id,{ok,bad,timer:setTimeout(()=>{pending.delete(id);bad(Error(method+' timeout'))},90_000)})
  ws.send(JSON.stringify({id,method,params}))
})
const js=async expression=>{
  const result=await msg('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description??result.exceptionDetails.text)
  return result.result.value
}
const invoke=(name,args={})=>js('window.__TAURI_INTERNALS__.invoke('+JSON.stringify(name)+','+JSON.stringify(args)+')')
const info=await wait(()=>invoke('list_data_packs'),'Tauri IPC')
assert.equal(info.repair_start_snapshot,snapshot,'refusing to inspect the active non-test GUI')
assert.equal(info.active.snapshot,snapshot)
const data=await invoke('national_repair',{snapshot,request:{action:'shared',day,run}})
assert.equal(data.group,null,'unbound train is still unbound')
assert.ok(data.projection?.some(r=>r.trace?.length&&r.line_id),'real directed rows were not populated')
if(process.env.RS_REQUIRE_GAP!=='0')assert.ok(data.projection.some(r=>r.status==='failed'),'expected a test run with at least one remaining gap')
if(process.env.RS_REQUIRE_BRACKET==='1'){
  const rows=data.projection;
  assert.ok(rows.some((r,i)=>r.status==='failed'&&rows.slice(0,i).some(s=>s.line_id&&s.trace?.length)
      &&rows.slice(i+1).some(s=>s.line_id&&s.trace?.length)),'real gap has independently populated rows on both sides')
}
if(process.env.RS_REQUIRE_COMPLETE_DRAFT==='1'){
  assert.ok(!data.projection.some(r=>r.status==='failed'),'all independently confirmed draft intervals must display')
  const covered=new Set(data.projection.filter(r=>r.trace?.length).flatMap(r=>r.diagnostics?.map(q=>q.index)??[]))
  assert.equal(covered.size,12,'G1329 projected all 12 source interval slots')
}
if(process.env.RS_REQUIRE_JUNCTION_LABELS==='1'){
  const ends=data.projection.flatMap(row=>[row.from,row.to]).filter(Boolean)
  assert.ok(ends.every(e=>e.name&&!e.name.includes('未命名接轨点')),'no generic unlabeled controls')
  assert.ok(ends.some(e=>['audited_signed_pair','audited_context'].includes(e.name_basis)),'exact signed source is read')
  assert.ok(data.projection.some(r=>r.internal_points?.length),'continuous same-line points retained as details')
  for(const e of ends.filter(e=>e.name_basis==='route_context'||e.name_basis==='audited_context')){
    assert.ok(!e.junction_evidence,'contextual position is not a station ownership claim')
  }
}
const code=data.code
await wait(()=>js('!!document.querySelector("[aria-label=国铁运营日]")'),'national inspector')
await js(`(()=>{const n=document.querySelector('[aria-label=国铁运营日]');n.value=${JSON.stringify(day)};n.dispatchEvent(new Event('change',{bubbles:true}));})()`)
await js(`(()=>{const n=document.querySelector('[aria-label=搜索全国车次]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(n,${JSON.stringify(code)});n.dispatchEvent(new Event('input',{bubbles:true}));})()`)
await wait(()=>js(`(()=>{const n=[...document.querySelectorAll('.national-run-row')].find(x=>x.innerText.includes(${JSON.stringify(code)}));if(n){n.click();return true}})()`),'matching train')
await wait(()=>js('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==='+JSON.stringify(code)),'train detail')
await js('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.trim()==="通道").click()')
await wait(()=>js('document.querySelectorAll(".shared-record").length==='+String(data.projection.length+1)),'ordered partial route rows')
const readUi=()=>js(`[...document.querySelectorAll('.shared-record')].map(r=>({status:r.dataset.state,
  endpoints:[...r.querySelectorAll('input')].map(n=>({value:n.value,placeholder:n.placeholder,disabled:n.disabled,readOnly:n.readOnly})),
  text:r.innerText}))`)
const ui=await readUi()
if(process.env.RS_REQUIRE_GAP!=='0')assert.ok(ui.some(r=>r.status==='failed'))
assert.ok(ui.some(r=>r.status==='bound'))
assert.ok(ui.slice(1,-1).every(r=>r.endpoints.every(n=>!n.disabled&&!n.readOnly)),'all interior endpoint/line controls stay editable')
assert.ok(ui.slice(0,-1).every(r=>r.endpoints.some(n=>!n.disabled&&!n.readOnly)),'first-line option stays editable')
for(const [i,row] of data.projection.entries()){
  if(row.status!=='failed'&&row.trace?.length&&!row.line_id){
    assert.equal(ui[i].endpoints.at(-1)?.placeholder,row.short_connector?'短联络段 · 线名待核':'已算通道 · 线名待核','drawn geometry cannot resemble an empty defect row')
  }
}
const initialScreenshot=await msg("Page.captureScreenshot",{format:"png"});
await writeFile(output.replace(/\.json$/,".png"),Buffer.from(initialScreenshot.data,"base64"));
if(process.env.RS_REQUIRE_JUNCTION_LABELS==='1'){
  const byPass=data.projection.findIndex(r=>r.internal_points?.length)
  const failed=data.projection.findIndex(r=>r.status==='failed')
  const change=data.projection.findIndex(r=>r.junction?.status==='verified')
  for(const position of new Set([byPass,change,failed].filter(i=>i>=0))){
    await js(`document.querySelectorAll(".shared-record")[${position}].querySelector(".shared-junction-button").click()`)
    await wait(()=>js('!!document.querySelector(".shared-junction-detail")'),'open junction details')
    assert.equal(await js('document.querySelectorAll(".shared-junction-detail").length'),1)
    if(position===byPass||position===change){
      await wait(()=>js('!!document.querySelector(".shared-junction-detail ol li")'),'load directed OSM way+node clips')
    }else{
      assert.ok(await js('!!document.querySelector(".shared-junction-detail .shared-fault")'))
    }
  }
  const pic=await msg("Page.captureScreenshot",{format:"png"})
  await writeFile(output.replace(/\.json$/,"-junction-detail.png"),Buffer.from(pic.data,"base64"))
}
const rowControls=ui.map((r,i)=>({i,status:r.status,edit:r.endpoints.some(n=>!n.disabled&&!n.readOnly)}))
const optionalIndices=[rowControls.find(r=>r.status==='bound')?.i,rowControls.find(r=>r.status==='failed')?.i,ui.length-2]
for(const i of new Set(optionalIndices.filter(Number.isInteger))){
  assert.ok(Number.isInteger(i))
  const selector=`[...document.querySelectorAll(".shared-record")[${i}].querySelectorAll("input")].find(x=>!x.readOnly&&!x.disabled)`
  await js(`(()=>{const n=${selector};if(!n)return false;n.focus();n.click();return true})()`)
  await wait(()=>js(`(${selector})?.getAttribute('aria-expanded')==='true'`),'row '+i+' opens an operable picker')
  await js(`(${selector})?.blur()`)
}
const editIndex=optionalIndices[0]
await js(`document.querySelectorAll(".shared-record")[${editIndex}].click()`)
await js(`[...document.querySelectorAll(".shared-insert-actions button")].find(b=>b.textContent==='下方插入').click()`)
await wait(()=>js('document.querySelectorAll(".shared-record").length==='+String(ui.length+1)),'local insertion without touching other data')
await js(`[...document.querySelectorAll(".shared-actions button")].find(b=>b.textContent==='保存编排草稿').click()`)
await wait(()=>js('document.querySelector(".shared-route-table").innerText.includes("编排草稿已保存")'),'saved draft')
await js(`[...document.querySelectorAll(".national-work-tabs button")].find(b=>b.textContent.trim()!=='通道').click()`)
await js(`[...document.querySelectorAll(".national-work-tabs button")].find(b=>b.textContent.trim()==='通道').click()`)
await wait(()=>js('document.querySelector(".shared-route-table")?.innerText.includes("已载入本运营日的编排草稿")'),'reopened draft on the same run and date')
assert.equal((await readUi()).length,ui.length+1)
const bound=await invoke('national_repair',{snapshot,request:{action:'shared',day:'2026-12-03',run:'GTFS:20261203:54000G700194'}})
assert.ok(bound.group&&bound.rows.some(r=>r.status==='bound')&&!bound.projection,'bound corridor still uses official geometry')
await writeFile(output,JSON.stringify({day,run,rows:data.projection,ui},null,2))
const screenshot=await msg("Page.captureScreenshot",{format:"png"}); await writeFile(output.replace(/\.json$/,"-draft-roundtrip.png"),Buffer.from(screenshot.data,"base64")); ws.close()
