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


const G1='GTFS:20261203:54000G700194',G3='GTFS:20261203:54000G700378'
const S='GTFS:20261203:52000G731402',U='GTFS:20261218:52000G731402'
const shared=(day,run)=>invoke('national_repair',{snapshot,request:{action:'shared',day,run}})
const lookup=run=>invoke('research_data',{request:{action:'run',id:run}})
const [one,other,problem,unbound]=await Promise.all([shared('2026-12-03',G1),shared('2026-12-03',G3),shared('2026-12-03',S),shared('2026-12-18',U)])
assert.equal(one.group,other.group)
assert.ok(one.group&&one.refs.some(x=>x.run===G3))
assert.deepEqual(one.rows,other.rows)
assert.ok(one.rows.some(x=>x.line_id&&x.track_count>20),'must group a line across multiple track clips')
const d1=await lookup(G1),d3=await lookup(G3)
assert.notEqual(d1.departure,d3.departure)
assert.ok(problem.reference_source.includes('模拟')&&problem.rows.some(x=>x.status==='failed'),'stored conflicts must remain red')
assert.equal(unbound.group,null)
assert.ok(unbound.rows.length>0)
const choose=(selector,value)=>ev('(()=>{const n=document.querySelector('+JSON.stringify(selector)+'); n.value='+JSON.stringify(value)+';n.dispatchEvent(new Event("change",{bubbles:true}));return n.value})()')
async function pick(day,code){
 await choose('[aria-label=国铁运营日]',day)
 await ev('(()=>{const e=document.querySelector("[aria-label=搜索全国车次]");Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(code)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()')
 await wait(()=>ev('(()=>{const b=[...document.querySelectorAll(".national-run-row")].find(x=>x.innerText.includes('+JSON.stringify(code)+'));if(b){b.click();return true}})()'),code+' search result')
 await wait(()=>ev('document.querySelector(".national-inspector-heading h2")?.textContent.trim()==='+JSON.stringify(code)),code+' detail')
 await ev('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent.trim()==="通道").click()')
 await wait(()=>ev('!!document.querySelector("[aria-label=共享走行通道] .shared-record")'),code+' three-column route')
 assert.equal(await ev('!!document.querySelector(".national-inspector-content .local-rows")'),false,'stop-to-stop list must not be the corridor editor')
}
await mkdir(out,{recursive:true})
await pick('2026-12-03','G7001')
const baseCount=await ev('document.querySelectorAll(".shared-record").length')
assert.equal(baseCount,one.rows.length)
assert.equal(await ev('[...document.querySelectorAll(".shared-heading span")].map(x=>x.textContent).join(" / ")'),'起点／换线点 / 接轨线路 / 下个端点')
await capture('G7001-共用通道三列表.png')
await pick('2026-12-03','G7314')
const eligible=problem.rows.findIndex(x=>x.from?.id&&!x.from.clip&&x.line_id&&x.status==='bound')
assert.ok(eligible>=0,'a verified switch point is required to test filtered choices')
const id=problem.rows[eligible].from.id
const expected=await ev('window.__TAURI_INTERNALS__.invoke("corridor_query",'+JSON.stringify({snapshot,request:{action:"lines",node:id,mode:"rail"},job:"r3-lines"})+').then(x=>({value:x}),e=>({error:String(e)}))')
assert.ok(!expected.error, JSON.stringify({id,expected})); const selector='#shared-row-'+eligible+' select[aria-label=接轨线路]'
await ev('document.querySelector('+JSON.stringify(selector)+')?.focus()')
const choices=await wait(()=>ev('[...document.querySelector('+JSON.stringify(selector)+').options].filter(x=>x.value&&!x.disabled).map(x=>x.value).join(",")'),'filtered lines from exact endpoint')
assert.deepEqual(choices.split(',').sort(),expected.value.map(x=>x.id).sort())
assert.ok(await ev('document.querySelectorAll(".shared-record[data-state=failed]").length')>0)
assert.equal(await ev('document.querySelectorAll(".shared-record[data-state=failed] .shared-fault").length'),problem.rows.filter(x=>x.status==='failed').length)
await capture('G7314-方向冲突红行.png')
await pick('2026-12-18','G7314')
assert.equal(await ev('document.querySelector("[aria-label=共享走行通道]")?.innerText.includes("尚未绑定完整通道")'),true)
await writeFile(join(out,'shared-native-acceptance.json'),JSON.stringify({passed:true,shared:one.group,references:one.refs.length,rows:baseCount,
  red:problem.rows.filter(x=>x.status==='failed').length,unboundRows:unbound.rows.length,testedDropDown:eligible>=0},null,2))
ws.close()
