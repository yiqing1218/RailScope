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
const repair=(action,q)=>invoke('national_repair',{snapshot,request:{action,query:q}})
const core=await wait(()=>ev('Boolean(window.__TAURI_INTERNALS__)'),'native IPC')
assert.ok(core)
await wait(()=>ev('!!document.querySelector("[aria-label=国铁运营日]")'),'national train inspector')
const packInfo=await invoke('list_data_packs',{})
assert.equal(packInfo.repair_start_snapshot,snapshot,'must be launched in dedicated repair-test mode')
assert.equal(packInfo.active.snapshot,snapshot)
const base=await repair('local',{day,run})
assert.equal(base.reference??null,null)
assert.equal(base.revision,0,'refusing to modify any prior-work profile')
const original=await invoke('research_data',{request:{action:'run',id:run}})
assert.equal(original.code,'G7314')
const patch={index,from:'',to:'',line:'',tracks:[],controls,map_scope:base.graph_scope}
const seed=await repair('local',{day,run,edits:[patch],expected:base.revision,expected_replay:base.replay_revision,save:true,
  source:'集成测试：隔离草稿，仅供核实北咽喉方向；没有运营批准或应用。'})
assert.equal(seed.revision,1)
assert.equal(seed.ready,false)
const choose=(selector,value)=>ev('(()=>{const n=document.querySelector('+JSON.stringify(selector)+'); n.value='+JSON.stringify(value)+
  ';n.dispatchEvent(new Event("change",{bubbles:true}));return n.value})()')
assert.equal(await choose('[aria-label=国铁运营日]',day),day)
await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"G7314");e.dispatchEvent(new Event("input",{bubbles:true}));})()')
await wait(()=>ev('(()=>{const b=[...document.querySelectorAll(".national-run-row")].find(x=>x.innerText.includes("G7314"));if(b){b.click();return true}})()'),'G7314 search result')
await wait(()=>ev('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==="G7314"'),'G7314 detail')
await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.trim()==="通道").click()')
assert.deepEqual(await ev('[...document.querySelectorAll(".national-work-tabs button")].map(b=>b.textContent.trim())'),['时刻表','运行图','通道'])
await wait(()=>ev('!!document.querySelector("[aria-label=统一通道工作区] .local-rows")'),'single route editor')
await ev('window.__rsRouteEditor=document.querySelector(".local-rows");document.querySelector(".national-repair-entry").click()')
await wait(()=>ev('!!document.querySelector("[aria-label=统一通道工作区] .repair-workbench")'),'issues are visible inside editor')
assert.equal(await ev('window.__rsRouteEditor===document.querySelector(".local-rows")'),true,'issue navigation must not replace active route draft')
await ev('[...document.querySelectorAll("[aria-label=统一通道工作区] button")].find(x=>x.textContent.trim()==="收起共用问题").click()')
const row='#local-row-'+index
await wait(()=>ev('!!document.querySelector('+JSON.stringify(row+' .local-row')+')'),'local corridor row')
await ev('document.querySelector('+JSON.stringify(row+' .local-row')+').click()')
const panel=row+' .port-corridor'
await wait(()=>ev('!!document.querySelector('+JSON.stringify(panel)+')'),'native port editor')
await ev('document.querySelector('+JSON.stringify(panel)+').open=true')
await mkdir(out,{recursive:true})
await capture('G7314-有向端口编排.png')
await ev('([...document.querySelector('+JSON.stringify(panel)+').querySelectorAll("button")].find(x=>x.textContent.includes("查找并预览"))).click()')
const result=await wait(()=>ev('document.querySelector('+JSON.stringify(panel+' .local-validation')+')?.innerText'),'direction diagnostic')
assert.match(result,/方向标签限制/)
const redText=await ev('[...document.querySelector('+JSON.stringify(panel)+').querySelectorAll(".port-conflict")].map(p=>p.innerText).join(" ")')
assert.match(redText,/1160950973/)
assert.match(redText,/406263721/)
assert.equal([...redText.matchAll(/1160950973/g)].length,1,'split edges from one OSM way should share a red row')
assert.equal(await ev('document.querySelector('+JSON.stringify(panel)+').querySelectorAll("button[aria-pressed]").length'),0)
await ev('document.querySelector('+JSON.stringify(panel+' .local-validation')+').scrollIntoView({block:"center"})')
await sleep(650)
await capture('G7314-虹桥北咽喉方向冲突.png')
const reread=await repair('local',{day,run})
assert.equal(reread.revision,1)
assert.deepEqual(reread.edits[0].controls,seed.edits[0].controls)
assert.equal(reread.ready,false)
assert.equal((await invoke('research_data',{request:{action:'run',id:run}})).corridor,original.corridor)
await writeFile(join(out,'native-acceptance.json'),JSON.stringify({passed:true,unchanged:original.corridor??null,scope:base.graph_scope,
  redText,result,period:day,draft_revision:reread.revision},null,2))
ws.close()
console.log('Native G7314 diagnostic, map-linked render and D: sandbox draft readback passed.')
