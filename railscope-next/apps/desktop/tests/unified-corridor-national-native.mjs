import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFile,writeFile,appendFile,mkdir} from 'node:fs/promises'
import {join} from 'node:path'

const [manifestFile,out]=process.argv.slice(2)
assert.ok(manifestFile&&out,'usage: node unified-corridor-national-native.mjs manifest.jsonl OUT')
const snapshot='china-osm-202609-v3'
const address=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9368'
assert.match(address,/^http:\/\/127\.0\.0\.1:\d+$/)
const manifest=await readFile(manifestFile,'utf8')
const population=manifest.trim().split('\n').map(JSON.parse)
assert.equal(population.length,12804)
const rank=(p)=>createHash('sha256').update('unified-corridor-80-40-v1|'+p.pattern).digest('hex')
const draw=[...population.filter(p=>p.formal).sort((a,b)=>rank(a).localeCompare(rank(b))).slice(0,80),
  ...population.filter(p=>!p.formal).sort((a,b)=>rank(a).localeCompare(rank(b))).slice(0,40)]
await mkdir(out,{recursive:true})
await writeFile(join(out,'sample-manifest.json'),JSON.stringify(draw,null,2))
const receipt=join(out,'native-cases.jsonl')
const completed=(await readFile(receipt,'utf8').catch(()=>'' )).trim().split('\n').filter(Boolean).map(JSON.parse)
assert.ok(completed.every((r,i)=>r.pattern===draw[i]?.pattern),'sample changed')
const pause=ms=>new Promise(r=>setTimeout(r,ms))
async function wait(fn,label,attempts=125){
  let previous
  for(let i=0;i<attempts;i++){
    try{const result=await fn();if(result)return result}catch(error){previous=error.message}
    await pause(240)
  }
  throw Error(label+(previous?' / '+previous:''))
}
const page=await wait(async()=>(await (await fetch(address+'/json/list')).json()).find(p=>p.type==='page'&&p.url.includes('tauri.localhost')&&p.webSocketDebuggerUrl),'native WebView')
const socket=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject})
let serial=0
const pending=new Map()
socket.onmessage=e=>{const v=JSON.parse(e.data),p=pending.get(v.id);if(p){clearTimeout(p.timer);pending.delete(v.id);v.error?p.reject(Error(v.error.message)):p.resolve(v.result)}}
function call(method,params={}){
  return new Promise((resolve,reject)=>{
    const id=++serial,timer=setTimeout(()=>{pending.delete(id);reject(Error(method+' timeout'))},90_000)
    pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}))
  })
}
async function js(expression){
  const v=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true})
  if(v.exceptionDetails)throw Error(v.exceptionDetails.exception?.description??v.exceptionDetails.text)
  return v.result.value
}
const ipc=(name,args)=>js(`window.__TAURI_INTERNALS__.invoke(${JSON.stringify(name)},${JSON.stringify(args)})`)
const readRun=id=>ipc('research_data',{request:{action:'run',id}})
const pack=await wait(()=>ipc('list_data_packs',{}),'desktop IPC')
assert.equal(pack.repair_start_snapshot,snapshot,'isolated profile required')
assert.equal(pack.active.snapshot,snapshot)
await wait(()=>js('!!document.querySelector("[aria-label=国铁运营日]")'),'national schedule')
const click=selector=>js(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});if(!e)return false;e.click();return true})()`)
const button=text=>js(`(()=>{const e=[...document.querySelectorAll('.shared-route-table button')].find(e=>e.textContent.trim()===${JSON.stringify(text)});if(!e||e.disabled)return false;e.click();return true})()`)
const values=()=>js(`[...document.querySelectorAll('[data-testid=two-column-row]')].map(r=>[...r.children].map(c=>c.querySelector('input')?.value??c.textContent.trim()))`)
const enter=(selector,value)=>js(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});e.focus();Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));return true})()`)
const tab=text=>js(`[...document.querySelectorAll('.national-work-tabs button')].find(e=>e.textContent.includes(${JSON.stringify(text)}))?.click()`)
const shot=async(name)=>{const p=await call('Page.captureScreenshot',{format:'png'});await writeFile(join(out,name+'.png'),Buffer.from(p.data,'base64'))}

async function audit(item,i){
  const phases={}
  const before=await readRun(item.run)
  const shared=await ipc('national_repair',{snapshot,request:{action:'shared',day:item.day,run:item.run}})
  assert.equal(Boolean(shared.group),item.formal)
  await js(`(()=>{const e=document.querySelector('[aria-label=国铁运营日]');e.value=${JSON.stringify(item.day)};e.dispatchEvent(new Event('change',{bubbles:true}))})()`)
  await enter('[aria-label=搜索全国车次]',item.code)
  await wait(()=>js(`(()=>{const list=[...document.querySelectorAll('.national-run-row')].filter(e=>e.querySelector('strong')?.textContent===${JSON.stringify(before.display_code??before.code)}&&e.textContent.includes(${JSON.stringify(before.origin+' → '+before.destination)}));if(list.length!==1)return false;list[0].click();return true})()`),'exact dated vehicle selection')
  await wait(()=>js(`document.querySelector('.national-inspector-heading h2')?.innerText===${JSON.stringify(before.display_code??before.code)}`),'vehicle detail')
  await tab('通道')
  const baseline=await wait(async()=>{const v=await values();return v.length>=2&&v[0][0]===shared.first&&v.at(-1)[0]===shared.last&&v},'editable corridor main rows')
  assert.ok(baseline.every(r=>r.length===2))
  assert.equal(baseline.at(-1)[1],'')
  phases.main=true
  if(i<2||['G1016','C6124','C101','D2292','G1329','C903'].includes(item.code))await shot(`${item.code}-${i+1}-main`)
  await click('.shared-record .shared-junction-button')
  await wait(()=>js('!!document.querySelector("[aria-label=接轨详情]")'),'junction detail opened')
  phases.details=true
  if(i<2)await shot(`${item.code}-${i+1}-junction`)
  await click('.shared-record .shared-junction-button')
  await click('.shared-record')
  assert.ok(await js('!!document.querySelector(".shared-record[data-active=true]")'))
  phases.map_selection=Boolean(await js('document.querySelector("canvas.maplibregl-canvas")'))
  assert.ok(await button('下方插入一行'))
  await wait(async()=>{const v=await values();return v.length===baseline.length+1},'insert row')
  const after=await values()
  assert.deepEqual(after.slice(2),baseline.slice(1),'insertion changed later rows')
  phases.insert=true
  const station=before.stops[1]?.name
  if(station){
    const sel='.shared-record[data-active=true] [aria-label=选择端点]'
    await enter(sel,station)
    await pause(1200)
    const options=await js(`[...document.querySelectorAll('.shared-record[data-active=true] [role=option]')].map(e=>e.textContent)`)
    phases.endpoint_options=options.length
    if(options.length){
      await js(`document.querySelector('.shared-record[data-active=true] [role=option]')?.click()`)
      await pause(350)
      const line='.shared-record[data-active=true] [aria-label=选择驶向下一端点的线路]'
      await js(`document.querySelector(${JSON.stringify(line)})?.focus()`)
      await pause(1400)
      const choices=await js(`[...document.querySelectorAll('.shared-record[data-active=true] [role=option]:not([data-action])')].map(e=>e.dataset.choice)`)
      phases.line_options=choices.length
      if(choices.length){
        const at=await js(`(()=>{const e=document.querySelector(${JSON.stringify(line)});e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`)
        await call('Input.dispatchMouseEvent',{type:'mouseWheel',x:at.x,y:at.y,deltaX:0,deltaY:110})
        await wait(()=>js('!!document.querySelector(".shared-record[data-active=true] [role=option][aria-selected=true]")'),'wheel selected a real option')
        phases.wheel=true
      }
    }
  }
  await js('document.activeElement?.blur()')
  assert.ok(await button('保存编排草稿'))
  await wait(()=>js('document.querySelector(".shared-route-table [role=status]")?.textContent.includes("草稿已保存")||document.querySelector(".shared-route-table")?.innerText.includes("编排草稿已保存")'),'draft saved')
  phases.save=true
  await tab('时刻');await tab('通道')
  await wait(async()=>{const v=await values();return v.length===baseline.length+1},'draft reopened')
  phases.reopen=true
  assert.ok(await button('恢复原通道'))
  await wait(async()=>JSON.stringify(await values())===JSON.stringify(baseline),'undo restored rows')
  assert.ok(await button('保存编排草稿'))
  await wait(()=>js('document.querySelector(".shared-route-table")?.innerText.includes("编排草稿已保存")'),'restored draft persisted')
  phases.undo=true
  const afterRun=await readRun(item.run)
  assert.deepEqual(afterRun,before,'draft changed dated run or replay data')
  phases.formal_unchanged=true
  return phases
}
try{
  for(const [i,item] of draw.entries()){
    if(i<completed.length)continue
    const started=Date.now()
    let result
    try{
      const phases=await audit(item,i)
      result={pattern:item.pattern,day:item.day,run:item.run,code:item.code,formal:item.formal,
        pass:Boolean(phases.endpoint_options&&phases.line_options&&phases.wheel&&phases.map_selection),phases}
    }
    catch(e){result={pattern:item.pattern,day:item.day,run:item.run,code:item.code,formal:item.formal,pass:false,error:e.message};await shot(`${item.code}-${i+1}-failure`).catch(()=>{})}
    result.ms=Date.now()-started
    await appendFile(receipt,JSON.stringify(result)+'\n');console.log(JSON.stringify(result))
  }
}finally{socket.close()}
