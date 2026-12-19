// Opt-in: start the new desktop binary with an empty test profile, a local-only
// WebView2 diagnostics port, and a visible "修复测试" title. Writes only to that profile.
import { strict as assert } from 'node:assert'
import { mkdir,readFile,writeFile } from 'node:fs/promises'
import { join } from 'node:path'
const [fixture,out]=process.argv.slice(2)
assert.ok(fixture&&out,'usage: node port-editor-native-smoke.mjs fixture.json output-directory')
const {controls,snapshot,day,run,index}=JSON.parse(await readFile(fixture,'utf8'))
const address=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9238'
assert.match(address,/^http:\/\/127\.0\.0\.1:\d+$/)
const sleep=ms=>new Promise(res=>setTimeout(res,ms))
async function wait(f,label){
  for(let i=0;i<135;i++){
    const x=await f().catch(()=>null)
    if(x)return x
    await sleep(400)
  }
  throw new Error('Timed out: '+label)
}
const page=await wait(async()=>{
  const p=await (await fetch(address+'/json/list')).json()
  return p.find(t=>t.type==='page'&&t.webSocketDebuggerUrl&&(t.url.includes('tauri.localhost')||t.url.startsWith('http://127.0.0.1:1420/')))
},'native Tauri WebView')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true})})
const requests=new Map();let serial=0
const send=(method,params={})=>new Promise((resolve,reject)=>{
  const id=++serial
  const timer=setTimeout(()=>{requests.delete(id);reject(new Error(method+' timed out'))},45_000)
  requests.set(id,p=>{
    clearTimeout(timer)
    if(p.error)reject(new Error(p.error.message));else resolve(p.result)
  })
  ws.send(JSON.stringify({method,params,id}))
})
ws.addEventListener('message',({data})=>{
  const msg=JSON.parse(data)
  if(requests.has(msg.id)){requests.get(msg.id)(msg);requests.delete(msg.id)}
})
const ev=async expression=>{
  const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(r.exceptionDetails)throw new Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text)
  return r.result.value
}
const invoke=(cmd,args)=>ev('window.__TAURI_INTERNALS__.invoke('+JSON.stringify(cmd)+','+JSON.stringify(args)+')')
const capture=async(name)=>{
  const pic=await send('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,name),Buffer.from(pic.data,'base64'))
}

const repair=(request)=>invoke('national_repair',{snapshot,request})
const choose=(selector,value)=>ev('(()=>{const n=document.querySelector('+JSON.stringify(selector)+'); n.value='+JSON.stringify(value)+';n.dispatchEvent(new Event("change",{bubbles:true}));return n.value})()')
const dd='2026-12-18'
const codes=[['C101','GTFS:20261218:010000C10100','依兰','佳木斯'],['G1284','GTFS:20261218:12000G12840X','华山北','西安北']]
const waitTrue=(expression,label)=>wait(()=>ev(expression),label)
const click=(selector)=>ev('document.querySelector('+JSON.stringify(selector)+')?.click()')
async function selectRun(code){
 await choose('[aria-label=国铁运营日]',dd)
 await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(code)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()')
 await waitTrue('(()=>{const b=[...document.querySelectorAll(".national-run-row")].find(x=>x.innerText.includes('+JSON.stringify(code)+'));if(b){b.click();return true}})()',code+' search result')
 await waitTrue('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==='+JSON.stringify(code),code+' detail')
 await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.trim()==="通道").click()')
 await waitTrue('!!document.querySelector("[aria-label=共享走行通道] .shared-record")',code+' corridor')
}
assert.ok(await waitTrue('Boolean(window.__TAURI_INTERNALS__)','native IPC'))
await waitTrue('!!document.querySelector("[aria-label=国铁运营日]")','national inspector')
await mkdir(out,{recursive:true})
const exactStart=performance.now()
const names=await repair({action:'ports',query:{operation:'search_places',name:'安亭北'}})
const coldSearchMs=performance.now()-exactStart
const warmStart=performance.now()
const warmed=await repair({action:'ports',query:{operation:'search_places',name:'佳木斯'}})
const nameSearchMs=performance.now()-warmStart
assert.ok(warmed.some(x=>x.name==='佳木斯'&&x.kind==='station'))
assert.ok(names.length<=12&&names.some(x=>x.name==='安亭北'&&x.kind==='station'))
assert.ok(names.some(x=>x.name==='安亭北线路所'&&x.kind==='junction'))
assert.ok(!names.some(x=>x.name.includes('换线点')))
const nodeList=await repair({action:'ports',query:{operation:'place_ports',id:names.find(x=>x.kind==='junction').id,departure:true,line:null}})
assert.ok(nodeList.options.length>0&&nodeList.options.length<=12)
assert.ok(nodeList.options.every(x=>x.nearby)&&nodeList.preferred===null,'nearby branching ports must not be auto-selected')
const rep=[]
for(const [code,id,a,b] of codes){
 const before=await repair({action:'shared',day:dd,run:id})
 const local=await repair({action:'local',query:{day:dd,run:id}})
 assert.equal(before.rows.length,local.rows.length)
 assert.ok(before.rows.every((r,i)=>r.diagnostic_only&&r.local_index===i))
 assert.ok(before.rows.every((r,i)=>!i||before.rows[i-1].to.name===r.from.name),'gap windows must preserve station order')
 const row=before.rows.find(v=>v.from.name===a&&v.to.name===b)
 assert.ok(row?.clock)
 const diagnostic=local.rows[row.local_index]
 assert.ok(diagnostic.from_station||diagnostic.to_station)
 await selectRun(code)
 const btn='[aria-label="修这一段 '+a+'到'+b+'"]'
 await waitTrue('!!document.querySelector('+JSON.stringify(btn)+')','repair button present')
 await click(btn)
 const entry='.local-corridor-embedded [aria-label="编辑第 '+(row.local_index+1)+' 行"]'
 await waitTrue('!!document.querySelector('+JSON.stringify(entry)+')',code+' opens intended row')
 assert.equal(await ev('document.querySelectorAll(".local-corridor-embedded .local-row").length'),1)
 assert.ok(await ev('!!document.querySelector('+JSON.stringify(entry+' .port-corridor')+')'))
 const clock=await ev('document.querySelector("#shared-row-'+row.local_index+' .shared-clock").textContent')
 if(code==='G1284'){
  assert.ok(clock.includes('17:14 → 17:47')&&clock.includes('33 分'))
  const tt=before.rows.find(r=>r.from.name==='绵阳'&&r.to.name==='德阳')
  assert.equal(tt.clock.seconds,1020)
  assert.ok(!tt.candidate_lines.includes('宝成线'),'a time-ineligible conventional route must not be proposed')
  const detail=entry+' .port-corridor'
  await ev('(()=>{const d=document.querySelector('+JSON.stringify(detail)+'); if(!d.open)d.querySelector("summary").click()})()')
  const field=detail+' [aria-label="按名称找车站或线路所"]'
  await ev('(()=>{const e=document.querySelector('+JSON.stringify(field)+');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"安亭北");e.dispatchEvent(new Event("input",{bubbles:true}))})()')
  await ev('[...document.querySelectorAll('+JSON.stringify(detail+' button')+')].find(x=>x.textContent==="查名称")?.click()')
  const placeSelect=detail+' [aria-label="选择车站或线路所"]'
  await waitTrue('document.querySelector('+JSON.stringify(placeSelect)+')?.options.length===3','two named place types in the visible UI')
  assert.deepEqual(await ev('[...document.querySelector('+JSON.stringify(placeSelect)+').options].slice(1).map(x=>x.textContent.trim())'),names.map(x=>x.name+(x.kind==="station"?" · 车站":" · 线路所")))
 }
 await capture(code+'-行内修复.png')
 if(code==='C101'){
  const usable=diagnostic.candidate_options?.filter(c=>!c.rejected&&c.within_time)??[]
  if(usable.length){
   await choose(entry+' [aria-label=选择走行候选]',usable[0].key)
   const save='.local-corridor-embedded button'
   await waitTrue('[...document.querySelectorAll('+JSON.stringify(save)+')].some(x=>x.textContent==="保存修复草稿"&&!x.disabled)','local draft becomes writable')
   await ev('[...document.querySelectorAll('+JSON.stringify(save)+')].find(x=>x.textContent==="保存修复草稿").click()')
   await waitTrue('document.querySelector(".local-corridor-embedded")?.innerText.includes("已保存独立草稿")','local save acknowledgement')
   const after=await repair({action:'local',query:{day:dd,run:id}})
   assert.equal(after.edits.length,1)
   assert.equal(after.edits[0].index,row.local_index)
   assert.equal(after.edits[0].candidate,usable[0].key)
   assert.deepEqual(after.rows.filter(r=>r.index!==row.local_index).map(r=>r.original),local.rows.filter(r=>r.index!==row.local_index).map(r=>r.original))
   assert.equal(after.published,null)
   assert.equal(after.whole_verified,false)
   rep.push({code,window:[a,b],seconds:row.clock.seconds,draftRevision:after.revision})
  }else{
   const localPorts=await ev('!!document.querySelector('+JSON.stringify(entry+' [aria-label="按名称找车站或线路所"]')+')')
   assert.ok(localPorts,'missing choices have an explicit manual endpoint path')
   rep.push({code,window:[a,b],seconds:row.clock.seconds,manualEntry:true})
  }
 }else{rep.push({code,window:[a,b],seconds:row.clock.seconds,timeConflictGuard:true})}
}
await writeFile(join(out,'gap-native-acceptance.json'),JSON.stringify({passed:true,cases:rep,names:names.map(x=>({name:x.name,kind:x.kind})),coldSearchMs,nameSearchMs,ports:nodeList.options.length},null,2))
ws.close()
