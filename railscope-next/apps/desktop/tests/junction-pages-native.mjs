import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tracePageCount} from '../src/junction-trace-window.ts'

const [snapshot,out]=process.argv.slice(2)
assert.ok(snapshot&&out,'usage: node junction-pages-native.mjs SNAPSHOT OUTPUT-DIR')
const base=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9265'
assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
const pause=ms=>new Promise(r=>setTimeout(r,ms))
async function wait(f,msg){
  for(let i=0;i<900;i++){try{const r=await f();if(r)return r}catch{}await pause(350)}
  throw Error('Timed out '+msg)
}
const page=await wait(async()=>(await(await fetch(base+'/json/list')).json()).find(p=>p.type==='page'&&p.webSocketDebuggerUrl&&/tauri\.localhost|127\.0\.0\.1:1420/.test(p.url)),'isolated native WebView')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((ok,bad)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',bad,{once:true})})
let serial=0
const pending=new Map()
ws.addEventListener('message',({data})=>{
  const message=JSON.parse(data),p=pending.get(message.id)
  if(p){pending.delete(message.id);clearTimeout(p.timer);message.error?p.bad(message.error):p.ok(message.result)}
})
const send=(method,params={})=>new Promise((ok,bad)=>{
  const id=++serial;pending.set(id,{ok,bad,timer:setTimeout(()=>{pending.delete(id);bad(Error(method+' timeout'))},100_000)})
  ws.send(JSON.stringify({id,method,params}))
})
const js=async expression=>{
  const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(r.exceptionDetails){const e=r.exceptionDetails.exception;throw Error(e?.value??e?.description??r.exceptionDetails.text)}
  return r.result.value
}
const invoke=(name,args={})=>js('window.__TAURI_INTERNALS__.invoke('+JSON.stringify(name)+','+JSON.stringify(args)+')')
const info=await wait(()=>invoke('list_data_packs'),'native IPC')
assert.equal(info.repair_start_snapshot,snapshot,'refusing to use active profile')
assert.equal(info.active.snapshot,snapshot)
await mkdir(out,{recursive:true})
const cases=[{day:'2026-11-30',run:'GTFS:20261130:1c0000D54603'},{day:'2026-12-03',run:'GTFS:20261203:1c000C102807'}]
const results=[]
const click=async expression=>js(`(()=>{const n=${expression};if(n){n.click();return true}return false})()`)
const search=async value=>js(`(()=>{const n=document.querySelector('[aria-label=搜索全国车次]');if(!n)return false;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(n,${JSON.stringify(value)});n.dispatchEvent(new Event('input',{bubbles:true}));return true})()`)
const selectDay=async value=>js(`(()=>{const n=document.querySelector('[aria-label=国铁运营日]');n.value=${JSON.stringify(value)};n.dispatchEvent(new Event('change',{bubbles:true}));})()`)
const tab=key=>click(`[...document.querySelectorAll('.national-work-tabs button')].find(x=>x.textContent.trim()===${JSON.stringify(key)})`)
const capture=async path=>{
  const r=await send('Page.captureScreenshot',{format:'png'})
  await writeFile(path,Buffer.from(r.data,'base64'))
}
try{
  await wait(()=>js('!!document.querySelector("[aria-label=国铁运营日]")'),'national plan workspace')
  for(const c of cases){
    const data=await invoke('national_repair',{snapshot,request:{action:'shared',...c}})
    assert.ok(data.group)
    const i=data.rows.findIndex(r=>r.internal_points?.some(p=>p.clips?.length>128))
    assert.ok(i>=0,'the original long trace must not be shortened to pass')
    const row=data.rows[i], groups=[
      ...(row.junction?.clips?.length?[row.junction.clips]:[]),
      ...row.internal_points.filter(p=>p.clips?.length).map(p=>p.clips)
    ]
    const k=groups.findIndex(g=>g.length>128)
    const expected=groups[k]
    console.log(JSON.stringify({phase:"open exact run", ...c, code:data.code, row:i+1, group:k, clips:expected.length, first:data.first, last:data.last}))
    await selectDay(c.day)
    await wait(()=>search(data.code),`${data.code} search input`)
    await wait(()=>click(`[...document.querySelectorAll('.national-run-row')].find(x=>x.innerText.includes(${JSON.stringify(data.code)})&&x.innerText.includes(${JSON.stringify(data.first)})&&x.innerText.includes(${JSON.stringify(data.last)}))`),`${data.code} exact route row`)
    await wait(()=>js('document.querySelector(".national-inspector-heading h2")?.textContent.trim().startsWith('+JSON.stringify(data.code)+')'),`${data.code} real run details`)
    console.log(JSON.stringify({phase:"open corridor tab", code:data.code}))
    await tab('通道')
    await wait(()=>js('document.querySelectorAll(".shared-record").length==='+String(data.rows.length+1)),'real main rows')
    await click(`document.querySelectorAll('.shared-record')[${i}].querySelector('.shared-junction-button')`)
    await wait(()=>js('!!document.querySelector(".shared-junction-detail [aria-label=选择接轨轨迹]")'),'verified direction details')
    await js(`(()=>{const n=document.querySelector(".shared-junction-detail [aria-label=选择接轨轨迹]");n.value='${k}';n.dispatchEvent(new Event('change',{bubbles:true}));})()`)
    let seen=[]
    const n=tracePageCount(expected.length)
    for(let j=0;j<n;j++){
      await wait(async()=>{
        const d=await js(`(()=>{const o=document.querySelector('.shared-junction-detail');return {page:o?.querySelector('.shared-junction-pages small')?.innerText??'',
          edges:[...o?.querySelectorAll('ol li')??[]].map(x=>x.innerText.match(/稳定轨段 ([0-9a-f-]+)/)?.[1])}})()`)
        return d.page.includes(`第 ${j+1} / ${n} 页`)&&d.edges[0]===expected[seen.length][0]&&d.edges.length===Math.min(96,expected.length-seen.length)?d:null
      },`${data.code} page ${j+1}`).then(d=>{seen.push(...d.edges)})
      if(j<n-1)await click(`[...document.querySelectorAll('.shared-junction-pages button')].find(b=>b.textContent==='下一页'&&!b.disabled)`)
    }
    assert.deepEqual(seen,expected.map(t=>t[0]),'native UI silently skipped, reordered or duplicated a track')
    console.log(JSON.stringify({phase:"native page coverage passed", code:data.code, clips:seen.length}))
    await capture(join(out,data.code+'-最后一页.png'))
    results.push({...c,code:data.code,row:i+1,pages:n,clips:seen.length})
  }
  await selectDay('2026-12-19')
  if(await click(`[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='查看通道问题')`)){
    await wait(()=>js('document.body.innerText.includes("当日手动覆盖")&&document.body.innerText.includes("当日参考径路")'),'scoped labels for selected daily repair board')
    await capture(join(out,'当日通道面板.png'))
  }else{throw Error('cannot open daily repair board')}
  await writeFile(join(out,'native-pages-receipt.json'),JSON.stringify(results,null,2))
  console.log(JSON.stringify(results))
}finally{ws.close()}
