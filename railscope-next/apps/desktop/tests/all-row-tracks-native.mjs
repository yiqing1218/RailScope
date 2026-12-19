
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
const [out]=process.argv.slice(2)
const snapshot='china-osm-202609-v3'
const base=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9348'
async function poll(f) {
 for(let i=0;i<400;i++){try{const v=await f();if(v)return v}catch{} await new Promise(r=>setTimeout(r,350))}
 throw new Error('dedicated native host did not respond')
}
const tab=await poll(async()=> (await(await fetch(base+'/json/list')).json()).find(w=>w.type==='page'&&w.url.includes('tauri.localhost')))
const w=new WebSocket(tab.webSocketDebuggerUrl)
await new Promise((resolve,reject)=>{w.onopen=resolve;w.onerror=reject})
const pending=new Map();let sequence=0
w.onmessage=e=>{const q=JSON.parse(e.data);const p=pending.get(q.id);if(p){pending.delete(q.id);clearTimeout(p.timer);p.resolve(q)}}
async function call(code,method="Runtime.evaluate",override=null){
 const id=++sequence
 const res=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>{pending.delete(id);reject(new Error('read-only IPC timed out'))},35000)
  pending.set(id,{resolve,timer})
  w.send(JSON.stringify({id,method,params:override??{expression:code,awaitPromise:true,returnByValue:true}}))
 })
 if(res.error||res.result.exceptionDetails)throw Error(JSON.stringify(res.error??res.result.exceptionDetails))
 return method==="Runtime.evaluate"?res.result.result.value:res.result
}
const invoke=(name,args)=>call('window.__TAURI_INTERNALS__.invoke('+JSON.stringify(name)+','+JSON.stringify(args??{})+')')
const read=request=>invoke('national_repair',{snapshot,request})


try {
 const cases=[
  ['2026-12-03','GTFS:20261203:77000C612420'],
  ['2026-12-04','GTFS:20261204:77000C612420'],
  ['2026-11-30','GTFS:20261130:77000C614220'],
  ['2026-12-03','GTFS:20261203:8e0000C61210'],
  ['2026-12-19','GTFS:20261219:8e0000C61210'],
 ];
 await mkdir(out,{recursive:true});
 const pack=await poll(()=>invoke('list_data_packs'));
 assert.equal(pack.repair_start_snapshot,snapshot);
 const ui=async expression=>call('(()=>{'+expression+'})()');
 const click=(expr)=>ui('const b='+expr+';if(!b)return false;b.click();return true;');
 const summary=[];
 const needStages=process.env.RS_EXPECT_STATION_STAGES==='1';
 for(const [day,run] of cases){
  const v=await read({action:'shared',day,run});
  const rows=v.group?v.rows:v.projection;
  const evidenced=rows.filter(r=>r.clips?.length);
  let exact=0;
  for(const r of evidenced)for(let start=0;start<r.clips.length;start+=96){
   const overlap=start>0?1:0, clips=r.clips.slice(start-overlap,start+96);
   const back=await read({action:'ports',query:{operation:'junction_trace',clips}});
   assert.deepEqual(back.map(c=>[c.edge,c.forward,c.start,c.end]),clips);
   assert.ok(back.every(c=>c.from&&c.to&&c.way));
   exact+=back.length-overlap;
  }
  assert.equal(exact,evidenced.reduce((n,r)=>n+r.clips.length,0));
  if(v.code==='C6124'){
   assert.equal(v.first,'宜宾');assert.ok(v.group);assert.ok(rows[0].physical_line_labels.includes('渝昆高速线'));
   assert.ok(rows.some(r=>r.line_name==='川南城际铁路'));
   assert.ok(rows.flatMap(r=>r.reference_calls??[]).some(c=>c.name==='自贡'));
   if(needStages){
    assert.equal(rows[0].station_stage?.from.name,'宜宾');
    assert.equal(rows[0].station_stage?.to.name,'自贡');
    assert.deepEqual(rows[0].station_stage.lines,['渝昆高速线','川南城际铁路（成自宜高速线）']);
    assert.equal(rows[1].folded_under,0);
    assert.equal(rows[2].station_stage_anchor?.name,'自贡');
    assert.equal(rows[0].station_stage.clips.length,178);
   }
  }
  if(v.code==='C6142'){
   assert.equal(v.first,'宜宾');assert.equal(v.group,null);
   assert.equal(rows.filter(r=>r.status==='failed'&&!r.clips?.length).length,3);
   assert.ok(rows.find(r=>r.from.name==='自贡')?.physical_line_labels.includes('成自宜高速线'));
  }
  if(v.code==='C612')assert.equal(v.first,'中川机场东');
  summary.push({day,run,code:v.code,physicalRows:evidenced.length,exact,failures:v.presentation_proof.input_failed,
    callNames:[...new Set(rows.flatMap(r=>(r.reference_calls??[]).map(c=>c.name)))]});
  if(!((v.code==='C6124'&&day==='2026-12-04')||v.code==='C6142'))continue;
  await poll(()=>ui('return !!document.querySelector("[aria-label=国铁运营日]")'));
  await ui('const e=document.querySelector("[aria-label=国铁运营日]");e.value='+JSON.stringify(day)+';e.dispatchEvent(new Event("change",{bubbles:true}));');
  await poll(()=>ui('const e=document.querySelector("[aria-label=搜索全国车次]");if(!e)return false;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,'+JSON.stringify(v.code)+');e.dispatchEvent(new Event("input",{bubbles:true}));return true;'));
  await poll(()=>click('[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes('+JSON.stringify(v.code)+')&&x.textContent.includes('+JSON.stringify(v.first)+')&&x.textContent.includes('+JSON.stringify(v.last)+'))'));
  await poll(()=>click('[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent==="通道")'));
  await poll(()=>ui('return document.querySelectorAll(".shared-record").length==='+String(rows.length+1-rows.filter(r=>Number.isInteger(r.folded_under)).length)));
  if(needStages&&v.code==='C6124'){
   assert.ok(await ui('return ![...document.querySelectorAll(".shared-record input")].some(x=>x.value.includes("区间"))'));
   assert.ok(await ui('return [...document.querySelectorAll(".shared-record input")].some(x=>x.value==="自贡")'));
   assert.ok(await ui('return [...document.querySelectorAll(".shared-record input")].some(x=>x.placeholder.includes("渝昆高速线")&&x.placeholder.includes("成自宜高速线"))'));
  }
  await click('document.querySelector(".shared-record .shared-junction-button")');
  await poll(()=>ui('return !!document.querySelector(".shared-junction-detail ol li")'));
  const verifyFirst=await ui('return document.querySelector(".shared-junction-detail ol li").innerText');
  assert.ok(verifyFirst.includes(rows[0].clips[0][0]));
  const shot=await call("",'Page.captureScreenshot',{format:'png'});
  await writeFile(join(out,v.code+'-departure-detail.png'),Buffer.from(shot.data,'base64'));
  if(v.code==='C6124'){
   if(needStages){
    await click('[...document.querySelectorAll(".shared-record button")].find(b=>b.textContent.includes("展开原分行"))');
    await poll(()=>ui('return document.querySelectorAll(".shared-record").length==='+String(rows.length+1)));
    await click('[...document.querySelectorAll(".shared-record button")].find(b=>b.textContent.includes("收起原分行"))');
   }
   await click('[...document.querySelectorAll(".shared-record")].at(-1).querySelector(".shared-junction-button")');
   const last=rows.at(-1).clips.at(-1)[0];
   await poll(()=>ui('return !![...document.querySelectorAll(".shared-junction-detail ol li")].at(-1)?.innerText.includes('+JSON.stringify(last)+')'));
   const terminal=await call("",'Page.captureScreenshot',{format:'png'});
   await writeFile(join(out,v.code+'-terminal-detail.png'),Buffer.from(terminal.data,'base64'));
  }
 }
 await writeFile(join(out,'all-row-track-witness.json'),JSON.stringify(summary,null,2));
 console.log(JSON.stringify(summary));
}finally{w.close()}
