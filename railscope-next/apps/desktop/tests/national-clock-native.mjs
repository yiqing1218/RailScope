import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
const [out]=process.argv.slice(2)
const proofHash=process.env.RS_CLOCK_PE_SHA??null
const base=process.env.RS_CLOCK_CDP??'http://127.0.0.1:9372'
const wait=t=>new Promise(r=>setTimeout(r,t))
async function poll(run,label,tries=100){
 for(let i=0;i<tries;i++){try{const result=await run();if(result)return result}catch{} await wait(250)}
 throw new Error('Timed out: '+label)
}
const tab=await poll(async()=> (await(await fetch(base+'/json/list')).json()).find(w=>w.type==='page'&&w.url.includes('tauri.localhost')),'desktop')
const ws=new WebSocket(tab.webSocketDebuggerUrl)
await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject})
let sequence=0
const pending=new Map()
ws.onmessage=ev=>{const response=JSON.parse(ev.data);const p=pending.get(response.id);if(p){pending.delete(response.id);clearTimeout(p.timer);p.resolve(response)}}
async function command(method,params){
 const id=++sequence
 const response=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>{pending.delete(id);reject(new Error(method+' timed out'))},45000)
  pending.set(id,{resolve,timer});ws.send(JSON.stringify({id,method,params}))
 })
 if(response.error||response.result.exceptionDetails)throw new Error(JSON.stringify(response.error??response.result.exceptionDetails))
 return response.result
}
const ui=async code=>(await command('Runtime.evaluate',{expression:'(async()=>{'+code+'})()',awaitPromise:true,returnByValue:true})).result.value
const field=(label,value)=>ui(`const e=document.querySelector(${JSON.stringify('[aria-label="'+label+'"]')});
 if(!e)return false;
 const setter=Object.getOwnPropertyDescriptor(e instanceof HTMLSelectElement?HTMLSelectElement.prototype:HTMLInputElement.prototype,'value').set;
 setter.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event(e instanceof HTMLSelectElement?'change':'input',{bubbles:true}));return true;`)
const click=(selector)=>ui(`const e=document.querySelector(${JSON.stringify(selector)});if(!e)return false;e.click();return true;`)
const button=(label,scope='body')=>ui(`const e=[...document.querySelectorAll(${JSON.stringify(scope+' button')})].find(b=>b.textContent.trim()===${JSON.stringify(label)});if(!e)return false;e.click();return true;`)
const read=()=>ui(`return {mode:document.querySelector('.clock-mode')?.dataset.mode??null,time:document.querySelector('.clock-readout')?.textContent??null,
 timestamp:Number(document.querySelector('.clock-readout')?.dataset.instant),date:document.querySelector('[aria-label="观察日期"]')?.value,
 real:document.querySelector('.clock-real')?.textContent,rate:document.querySelector('[aria-label="全国仿真倍率"]')?.value,
 stats:[...document.querySelectorAll('.clock-stat-grid strong')].map(x=>x.textContent),coverageLabel:document.querySelector('.clock-national-summary .clock-coverage-rate:last-of-type strong')?.textContent,viewport:document.querySelector('[aria-label="列车显示"] small:last-child')?.textContent,
 rows:[...document.querySelectorAll('.national-run-row')].map(x=>({id:x.dataset.runInstance,text:x.textContent})),
 right:document.querySelector('.national-inspector-heading small')?.textContent,alert:document.querySelector('.national-schedule [role=alert]')?.textContent}`)
const invoke=request=>ui(`try{return {value:await window.__TAURI_INTERNALS__.invoke('research_data',{request:${JSON.stringify(request)}})}}catch(error){return {error:String(error)}}`)
try{
 if(out)await mkdir(out,{recursive:true})
 await poll(()=>ui('return !!document.querySelector(".clock-mode")'),'国铁运行 tab already open',480)
 const initial=await read()
 assert.equal(initial.mode,'live');assert.equal(initial.rate,'1')
 assert.ok(Math.abs(initial.timestamp-Math.floor(Date.now()/1000))<=3,'live clock not anchored to system UTC')
 if(out){
  await poll(async()=>{const v=await read();return v.stats.every(x=>x!=='—')},'populated live statistics',240)
  await command('Emulation.setDeviceMetricsOverride',{width:1600,height:1220,deviceScaleFactor:1,mobile:false})
  await wait(1400)
  const screen=await command('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,'national-clock-live.png'),Buffer.from(screen.data,'base64'))
 }
 await click('[aria-label="暂停全国计划"]')
 const paused=await read()
 await wait(1400)
 const still=await read()
 assert.equal(paused.timestamp,still.timestamp);assert.notEqual(paused.real,still.real)
 await field('全国仿真倍率','10')
 assert.equal((await read()).mode,'paused')
 await click('[aria-label="播放全国计划"]');await wait(1100)
 const replay=await read()
 assert.equal(replay.mode,'replay');assert.ok(replay.timestamp-paused.timestamp>=8)
 await field('全国仿真倍率','1')
 assert.equal((await read()).mode,'replay')
 await click('[aria-label="暂停全国计划"]')
 const freeze=await read()
 await field('时间轴范围','72')
 assert.equal((await read()).timestamp,freeze.timestamp)
 await field('观察日期','2026-12-19');await field('跳转时刻','23:55:00')
 await poll(async()=>{const r=await read();return r.date==='2026-12-19'&&r.time==='23:55:00'},'explicit calendar/date inputs')
 await button('+15 分','.national-schedule')
 const midnight=await read()
 assert.equal(midnight.date,'2026-12-20');assert.equal(midnight.time,'00:10:00');assert.equal(midnight.mode,'paused')
 await field('跳转时刻','10:00:00')
 await button('全部车次','.national-schedule');await field('搜索全国车次','Z328')
 const dayList=await poll(async()=>{const r=await read();return r.rows.some(x=>x.id?.includes('20261220'))?r:null},'civil-day Z328 results')
 assert.ok(dayList.rows.every(x=>x.text.includes('2026-12-20 始发')))
 await ui(`const b=document.querySelector('.train-tabs button:last-child');b.click();return true`)
 const running=await poll(async()=>{const r=await read();return r.rows.filter(x=>x.text.includes('Z328')).length>=3&&r.rows.some(x=>x.text.includes('2026-12-18 始发'))?r:null},'overlapping Z328 exact identities')
 const runs=running.rows.filter(x=>x.text.includes('Z328'))
 assert.equal(new Set(runs.map(x=>x.id)).size,runs.length)
 for(const date of ['2026-12-18','2026-12-19','2026-12-20'])assert.ok(runs.some(x=>x.text.includes(date+' 始发')))
 const [endPrevious,startCurrent]=await Promise.all([
   invoke({action:'national_frame',day:'2026-12-19',seconds:86399}),
   invoke({action:'national_frame',day:'2026-12-20',seconds:0})])
 assert.ok(!endPrevious.error&&!startCurrent.error)
 const carries=endPrevious.value.markers.filter(x=>x.label.includes('Z328')&&startCurrent.value.markers.some(y=>x.id===y.id))
 assert.ok(carries.length>=2,'midnight recreated or removed overlapping earlier departures')
 const backendFrame=await invoke({action:'national_frame',day:'2026-12-20',seconds:36000})
 assert.ok(!backendFrame.error,backendFrame.error)
 const mapIds=backendFrame.value.markers.filter(x=>x.label.includes('Z328')).map(x=>x.id)
 assert.ok(mapIds.length>=3)
 const expectedStats=['active','located'].map(x=>backendFrame.value.stats[x].toLocaleString('zh-CN'))
 const expectedCoverage=(100*backendFrame.value.stats.reference_today/backendFrame.value.stats.planned_today).toFixed(1)+'%'
 assert.deepEqual(running.stats,expectedStats)
 assert.equal(running.coverageLabel,expectedCoverage)
 const summaryText=await ui('return document.querySelector(".clock-national-summary").textContent')
 for(const label of ['当日始发计划','当日参考径路','位置无法确定','无参考径路','当日完整贯通'])assert.ok(!summaryText.includes(label))
 await click('[aria-label="列车显示"] input[type=checkbox]')
 const disabled=await poll(async()=>{const r=await read();return r.viewport?.includes('显示 0 列')?r:null},'render-only toggle')
 assert.deepEqual(disabled.stats,expectedStats)
 assert.equal(disabled.coverageLabel,expectedCoverage)
 await click('[aria-label="列车显示"] input[type=checkbox]')
 let didFollow=false
 for(const item of [runs.find(x=>x.text.includes('2026-12-18 始发')),runs.find(x=>x.text.includes('2026-12-19 始发'))]){
  await click('[data-run-instance="'+item.id+'"]')
  await poll(async()=>{const r=await read();return r.right?.includes(item.text.match(/2026-12-\d\d/)[0]+' 始发')},'selected instance identity')
  if(!didFollow){
   assert.ok(await button('跟随列车','.train-position'))
   await poll(()=>ui('return document.querySelector(".train-position button[aria-pressed=true]")?.textContent.includes("退出跟随")'),'follow chosen origin')
   didFollow=true
  }else await poll(()=>ui('return !document.querySelector(".train-position button[aria-pressed=true]")'),'new instance does not inherit previous following target')
 }
 assert.equal((await read()).date,'2026-12-20')
 if(out){
  const screen=await command('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,'national-running-overlap.png'),Buffer.from(screen.data,'base64'))
 }
 assert.ok(await button('用首末站查区间运行图','.national-inspector'),'open cross-day station diagram')
 const section=await poll(()=>ui(`const nodes=[...document.querySelectorAll('.section-chart-trace title')];
  const rows=nodes.filter(x=>x.textContent.includes('Z328')).map(x=>x.textContent);
  return rows.length>=3&&document.querySelector('.section-clock-line')?rows:null;`),'section chart uses the same observed time and overlapping origin days',200)
 for(const date of ['2026-12-18','2026-12-19','2026-12-20'])assert.ok(section.some(row=>row.includes(date+' 始发')))
 if(out){
  const screen=await command('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,'national-section-cross-day.png'),Buffer.from(screen.data,'base64'))
 }
 // Return a deliberately late old frame from the real backend on the same UI.
 await ui(`const bridge=window.__TAURI_INTERNALS__, original=bridge.invoke;
 window.__rsClockOriginal=original;
 bridge.invoke=async (cmd,args,...rest)=>{
  if(cmd==='research_data'&&args?.request?.action==='national_frame'&&args.request.day==='2026-12-18'){
    const result=await original.call(bridge,cmd,args,...rest);
    await new Promise(resolve=>setTimeout(resolve,1600)); return result;
  }
  return original.call(bridge,cmd,args,...rest)
 }; return true;`)
 await field('观察日期','2026-12-18');await wait(350)
 await field('观察日期','2026-12-20')
 await poll(()=>ui('return document.querySelector("[aria-label=全国运行概况] small")?.textContent.startsWith("截至 12-20")'),'fresh frame after rapid date change')
 await wait(1800)
 assert.ok(await ui('return document.querySelector("[aria-label=全国运行概况] small")?.textContent.startsWith("截至 12-20")'))
 await ui('window.__TAURI_INTERNALS__.invoke=window.__rsClockOriginal;delete window.__rsClockOriginal;return true')
 await button('回到北京时间','.national-schedule')
 const back=await read()
 assert.equal(back.mode,'live');assert.equal(back.rate,'1');assert.ok(Math.abs(back.timestamp-Math.floor(Date.now()/1000))<=3)
 await click('[aria-label="暂停全国计划"]')
 const closedAt=await read()
 assert.ok(await click('[aria-label="退出国铁运行"]'))
 await poll(()=>ui('return !document.querySelector(".clock-mode")'),'clock sidebar closed')
 assert.ok(await click('button[aria-label="国铁运行"]'),'reopen national mode')
 const reopened=await poll(async()=>{const r=await read();return r.mode?r:null},'clock sidebar reopened')
 assert.equal(reopened.mode,'paused');assert.equal(reopened.timestamp,closedAt.timestamp)
 const summary={proofHash,initial,paused,still,replay,midnight,runs,mapIds,expectedStats,expectedCoverage,section,carriedMidnightIds:carries.map(x=>x.id),back,reopened}
 if(out)await writeFile(join(out,'national-clock-native.json'),JSON.stringify(summary,null,2))
 console.log(JSON.stringify({crossDayIds:runs.map(x=>x.id),selectedMapIds:mapIds,stats:expectedStats,coverage:expectedCoverage,clock:'passed'}))
}finally{ws.close()}
