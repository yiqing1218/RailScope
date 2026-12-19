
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
 const day='2026-12-04',run='GTFS:20261204:800000C9031D';
 await mkdir(out,{recursive:true});
 const pack=await poll(()=>invoke('list_data_packs'));
 assert.equal(pack.repair_start_snapshot,snapshot);
 const shared=await read({action:'shared',day,run});
 const local=await read({action:'local',query:{day,run}});
 assert.equal(local.chain_complete,true);
 assert.equal(local.ready,false);
 assert.equal(local.passenger_verified,false);
 assert.equal(shared.group,null);
 const [row]=shared.projection;
 assert.equal(row.status,'candidate');
 assert.equal(row.reason,'连续参考走法／端点待核');
 assert.equal(row.clips,undefined);
 const options=row.reference_preview;
 const mustDiagnose=process.env.RS_EXPECT_C903_CONTACTS==='1';
 assert.equal(options.length,2);
 for(const x of options){
  const ref=local.rows[0].candidate_options.find(c=>c.key===x.key);
  assert.ok(ref?.within_time&&!ref.rejected&&ref.from_upstream&&ref.to_downstream);
  assert.equal(x.geometry.type,'MultiLineString');
  assert.equal(x.geometry.coordinates.length,ref.edge_count);
  assert.deepEqual(x.anchors[0],x.geometry.coordinates[0][0]);
  assert.deepEqual(x.anchors[1],x.geometry.coordinates.at(-1).at(-1));
  assert.ok(x.geometry.coordinates.every(coords=>coords.length>=2));
  if(mustDiagnose){
   assert.ok(x.railway_names?.some(n=>n==='沪昆线')&&x.railway_names?.some(n=>n==='沪昆客线'));
   assert.ok(x.railway_names.every(n=>!/^([CDG][0-9]+)+$/i.test(n)));
   assert.ok(x.contact_conflicts?.every(v=>typeof v==='string'&&v.length>0));
  }
 }
 const ui=async expression=>call('(()=>{'+expression+'})()');
 await poll(()=>ui('return !!document.querySelector("[aria-label=国铁运营日]")'));
 await ui('const e=document.querySelector("[aria-label=国铁运营日]");e.value="2026-12-04";e.dispatchEvent(new Event("change",{bubbles:true}));');
 await poll(()=>ui('const e=document.querySelector("[aria-label=搜索全国车次]");if(!e)return false;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"C903");e.dispatchEvent(new Event("input",{bubbles:true}));return true;'));
 await poll(()=>ui('const x=[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes("C903")&&x.textContent.includes("昆明")&&x.textContent.includes("曲靖"));if(!x)return false;x.click();return true;'));
 await poll(()=>ui('const x=[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent==="通道");if(!x)return false;x.click();return true;'));
 await poll(()=>ui('return document.querySelector(".shared-record[data-state=candidate]")?.textContent.includes("连续参考走法／端点待核");'));
 assert.equal(await ui('return document.querySelectorAll(".shared-record[data-state=failed]").length'),0);
 assert.equal(await ui('return document.querySelector("[aria-label=连续参考走法]").options.length'),2);
 if(mustDiagnose){
   assert.equal(await ui('return document.querySelectorAll("[data-departure-contact=conflict]").length'),1);
   assert.equal(await ui('return document.querySelectorAll("[data-arrival-contact=conflict]").length'),1);
   assert.ok(await ui('return [...document.querySelectorAll(".shared-record input[role=combobox]")].some(e=>e.placeholder.includes("沪昆客线"))'));
 }
 await poll(()=>ui('const b=[...document.querySelectorAll(".shared-row-tools button")].find(x=>x.textContent==="查看整段参考");if(!b)return false;b.click();return true;'));
 await new Promise(r=>setTimeout(r,1800));
 const screen=await call("",'Page.captureScreenshot',{format:'png'});
 await writeFile(join(out,'C903-continuous-preview.png'),Buffer.from(screen.data,'base64'));
 const distance=x=>x.geometry.coordinates.reduce((sum,path)=>sum+path.slice(1).reduce((n,[lon,lat],i)=>{
  const [x0,y0]=path[i],r=Math.PI/180, a=Math.sin((lat-y0)*r/2)**2+Math.cos(y0*r)*Math.cos(lat*r)*Math.sin((lon-x0)*r/2)**2;
  return n+12742*Math.asin(Math.min(1,Math.sqrt(a)));
 },0),0);
 const distancesKm=options.map(distance);
 assert.ok(distancesKm.every(x=>x>130&&x<150),'a partial shape or synthetic shortcut must not pass');
 const stats={day,run,distancesKm,railway_names:options.map(x=>x.railway_names),confirmed_candidate_conflicts:options.map(x=>x.contact_conflicts),status:row.status,committed:false,ready:local.ready,passenger_verified:local.passenger_verified,counts:options.map(x=>x.geometry.coordinates.length)};
 await writeFile(join(out,'C903-continuous-native.json'),JSON.stringify(stats,null,2));
 console.log(JSON.stringify(stats));
 const witnessDay='2026-11-30';
 const d=await read({action:'shared',day:witnessDay,run:'GTFS:20261130:1c0000D54603'});
 assert.ok(d.group&&d.corridor&&d.presentation_proof.clips_unchanged);
 const large=d.rows.flatMap(r=>r.internal_points??[]).find(r=>r.clips?.length>128);
 assert.ok(large);
 let covered=0;
 for(let start=0;start<large.clips.length;start+=96){
   const overlap=start>0?1:0, window=large.clips.slice(start-overlap,start+96);
   const readback=await read({action:'ports',query:{operation:'junction_trace',clips:window}});
   assert.deepEqual(readback.map(c=>[c.edge,c.forward,c.start,c.end]),window);
   assert.ok(readback.every(c=>!c.rejection));
   covered+=readback.length-overlap;
 }
 assert.equal(covered,large.clips.length);
 const gap=await read({action:'shared',day:witnessDay,run:'GTFS:20261130:77000C614220'});
 assert.equal(gap.group,null);
 const gaps=gap.projection.filter(r=>r.status==='failed');
 assert.equal(gaps.length,3);
 assert.ok(gaps.every(r=>r.reason&&!r.clips&&!r.reference_preview));
 assert.ok(gap.projection.every(r=>!r.reference_preview));
 await ui('const e=document.querySelector("[aria-label=国铁运营日]");e.value="2026-11-30";e.dispatchEvent(new Event("change",{bubbles:true}));');
 await poll(()=>ui('const e=document.querySelector("[aria-label=搜索全国车次]");if(!e)return false;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"C6142");e.dispatchEvent(new Event("input",{bubbles:true}));return true;'));
 await poll(()=>ui('const x=[...document.querySelectorAll(".national-run-row")].find(x=>x.textContent.includes("C6142")&&x.textContent.includes('+JSON.stringify(gap.first)+')&&x.textContent.includes('+JSON.stringify(gap.last)+'));if(!x)return false;x.click();return true;'));
 await poll(()=>ui('const x=[...document.querySelectorAll(".national-work-tabs button")].find(x=>x.textContent==="通道");if(!x)return false;x.click();return true;'));
 await poll(()=>ui('return document.querySelectorAll(".shared-record[data-state=failed]").length===3;'));
 const gapScreen=await call("",'Page.captureScreenshot',{format:'png'});
 await writeFile(join(out,'C6142-red-gaps.png'),Buffer.from(gapScreen.data,'base64'));
 const witness={D546:{formal:!!d.group,exactPagedClips:covered},C6142:{formal:!!gap.group,redRows:gaps.length,references:0}};
 await writeFile(join(out,'regression-witness.json'),JSON.stringify(witness,null,2));
 console.log(JSON.stringify(witness));
}finally{w.close()}
