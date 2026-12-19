import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {mkdir,readFile,writeFile,appendFile} from 'node:fs/promises'
import {join} from 'node:path'
import {performance} from 'node:perf_hooks'
import {traceWindows} from '../src/junction-trace-window.ts'

const [snapshot,manifestPath,output]=process.argv.slice(2)
assert.ok(snapshot&&manifestPath&&output,'usage: node national-junction-sample-native.mjs SNAPSHOT IMMUTABLE-MANIFEST OUT-DIR')
const manifestBytes=await readFile(manifestPath)
const sha=createHash('sha256').update(manifestBytes).digest('hex')
assert.equal(sha,process.env.RS_FROZEN_MANIFEST_SHA256,'manifest must match its independently frozen hash')
assert.ok(process.env.RS_NATIONAL_FREEZE==='1','do not sample before national artifact freeze')
const manifest=JSON.parse(manifestBytes.toString('utf8').replace(/^\uFEFF/,''))
const rows=(Array.isArray(manifest)?manifest:manifest.rows).map((r,i)=>({
  index:i+1,day:r.day,run:r.run,expected:r.expected??r.stratum
}))
assert.equal(rows.length,120)
assert.equal(new Set(rows.map(x=>x.day+'|'+x.run)).size,120)
for(const r of rows){
  assert.equal(r.expected,r.index<=80?'completed':'incomplete')
  assert.match(r.day,/^\d{4}-\d\d-\d\d$/)
  assert.ok(typeof r.run==='string'&&r.run.length>0)
}

const base=process.env.RS_PORT_TEST_CDP??'http://127.0.0.1:9264'
assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/)
const pause=ms=>new Promise(r=>setTimeout(r,ms))
async function wait(f,msg){
  let last
  for(let i=0;i<900;i++){try{const value=await f();if(value)return value}catch(e){last=e}await pause(400)}
  throw Error('Timed out '+msg+(last?': '+last.message:''))
}
const page=await wait(async()=>(await(await fetch(base+'/json/list')).json())
  .find(p=>p.type==='page'&&p.webSocketDebuggerUrl&&/tauri\.localhost|127\.0\.0\.1:1420/.test(p.url)),'isolated native WebView')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((ok,bad)=>{ws.addEventListener('open',ok,{once:true});ws.addEventListener('error',bad,{once:true})})
let serial=0
const pending=new Map()
ws.addEventListener('message',({data})=>{
  const r=JSON.parse(data),p=pending.get(r.id)
  if(p){pending.delete(r.id);clearTimeout(p.timer);r.error?p.bad(r.error):p.ok(r.result)}
})
ws.addEventListener('close',()=>{
  for(const [,p]of pending){clearTimeout(p.timer);p.bad(Error('isolated native WebView closed'))}
  pending.clear()
})
const cdp=(method,params={})=>new Promise((ok,bad)=>{
  const id=++serial
  pending.set(id,{ok,bad,timer:setTimeout(()=>{pending.delete(id);bad(Error(method+' timeout'))},150_000)})
  ws.send(JSON.stringify({id,method,params}))
})
async function evaluate(expression){
  const x=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(x.exceptionDetails){
    const exception=x.exceptionDetails.exception
    const detail=exception?.value
    throw Error(typeof detail==='string'?detail:detail?JSON.stringify(detail):exception?.description??x.exceptionDetails.text)
  }
  return x.result.value
}
const invoke=(name,args={})=>evaluate('window.__TAURI_INTERNALS__.invoke('+JSON.stringify(name)+','+JSON.stringify(args)+')')
const info=await wait(()=>invoke('list_data_packs'),'native IPC')
assert.equal(info.repair_start_snapshot,snapshot,'refusing to inspect the normal user profile')
assert.equal(info.active.snapshot,snapshot)
const normalizedScope=info.active.files?.['canonical.sqlite']?snapshot+':'+info.active.files['canonical.sqlite']:snapshot
await mkdir(output,{recursive:true})
const metaPath=join(output,'batch-meta.json')
const receipt=join(output,'batch-receipt.jsonl')
const metadata={manifestSha256:sha,snapshot,normalizedScope,expected:{completed:80,incomplete:40},
  executableSha256:process.env.RS_TEST_EXECUTABLE_SHA256,
  junctionNamesSha256:process.env.RS_TEST_JUNCTION_NAMES_SHA256,
  partialCorridorSha256:process.env.RS_TEST_PARTIAL_CORRIDOR_SHA256}
for(const k of ['executableSha256','junctionNamesSha256','partialCorridorSha256'])
  assert.match(metadata[k]??'',/^[a-fA-F0-9]{64}$/,k+' required')
try{assert.deepEqual(JSON.parse(await readFile(metaPath,'utf8')),metadata,'resume artifact hashes must not change')}
catch(e){if(e.code!=='ENOENT')throw e;await writeFile(metaPath,JSON.stringify(metadata,null,2),{flag:'wx'})}
const prior=await readFile(receipt,'utf8').catch(e=>{if(e.code==='ENOENT')return '';throw e})
const results=prior.trim()?prior.trim().split('\n').map(s=>JSON.parse(s)):[]
assert.ok(results.length<=120)
for(const [i,r]of results.entries())assert.deepEqual({index:r.index,day:r.day,run:r.run,expected:r.expected},rows[i])
const genericMain=new Set(['铁路设施','国铁设施','铁路车站','国铁车站','车站','火车站','线路所','道岔',
  '铁路道岔','股道','国铁轨道','铁路轨道','未命名接轨点','未命名车站','客场','货场','综合场','站场',
  '高速场','到发场','调车场','编组场','联络线','铁路站场','未知','不明'])
const validMainName=v=>!genericMain.has(typeof v==='string'?v.trim():'')&&typeof v==='string'&&v.trim()&&!/未命名接轨点|\bosm:(?:node|way|relation):|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|^\d{6,}$/i.test(v)
const validClip=c=>Array.isArray(c)&&c.length===4&&typeof c[0]==='string'&&typeof c[1]==='boolean'
  &&c.slice(2).every(x=>Number.isFinite(x)&&x>=0&&x<=1)&&c[2]!==c[3]&&c[1]===(c[3]>c[2])

async function audit(input){
  const d=await invoke('national_repair',{snapshot,request:{action:'shared',day:input.day,run:input.run}})
    .catch(e=>{throw Error('读取正式车次/编排通道：'+e.message)})
  assert.equal(d.day,input.day);assert.equal(d.run,input.run)
  if(input.expected==='completed'){
    assert.ok(d.group&&d.corridor,'completed sample lost the existing reference')
    assert.equal(d.projection,undefined,'completed sample did not use the fixed reference branch')
  }else{
    assert.equal(d.group,null,'incomplete sample must not become a published corridor')
    assert.equal(d.corridor,undefined)
  }
  const sequence=input.expected==='completed'?d.rows:d.projection
  assert.ok(sequence?.length,'empty route creates no editable workspace')
  const proof=d.presentation_proof
  assert.equal(proof?.version,'junction_main_detail_v1')
  assert.equal(proof.fallback,false,'presentation fallback retained raw internals instead of using verified display')
  assert.equal(proof.clips_unchanged,true)
  assert.equal(proof.failures_unchanged,true)
  assert.equal(proof.input_clips,proof.output_clips)
  assert.equal(proof.input_digest,proof.output_digest)
  assert.equal(proof.input_failed,proof.output_failed)
  const stats={code:d.code,mainRows:sequence.length,verified:0,candidate:0,failed:0,transfers:0,folds:0,detailClips:0,
    unavailableOwner:0,orderedClips:proof.output_clips,proofDigest:proof.output_digest}
  const requests=[]
  for(const [i,r]of sequence.entries()){
    const row=i+1
    assert.ok(['bound','candidate','failed'].includes(r.status),'unsupported display status at row '+row)
    stats[r.status==='bound'?'verified':r.status]++
    for(const e of [r.from,r.to]){
      assert.ok(e&&validMainName(e.name),'raw/unnamed endpoint in main at row '+row+': '+JSON.stringify(e?.name))
      if(e.name_basis==='route_context'||e.name_basis==='audited_context')stats.unavailableOwner++
      if(e.name_basis==='audited_context')assert.ok(!e.junction_evidence,'context promoted to actual ownership')
    }
    if(r.line_name)assert.ok(r.line_id&&validMainName(r.line_name),'non-business main line name at row '+row)
    if(r.status==='failed')assert.ok(typeof r.reason==='string'&&r.reason.trim(),'failure lost its reason at row '+row)
    if(r.clips)assert.ok(r.clips.every(validClip),'malformed stable signed clips at row '+row)
    if(r.junction){
      const j=r.junction;stats.transfers++
      assert.equal(j.status,'verified')
      assert.ok(j.incoming?.id&&j.outgoing?.id&&j.incoming.id!==j.outgoing.id,'fake same-line junction at row '+row)
      assert.equal(j.outgoing.id,r.line_id)
      assert.ok(j.entry?.id&&j.exit?.id&&j.reason?.trim())
      assert.ok(j.clips?.length&&j.clips.every(validClip),'real transfer lost detail clips')
      assert.ok(j.connector_clips?.every(validClip),'connector lost original signed clips')
      requests.push({row,kind:'transfer',clips:j.clips})
    }
    for(const passage of r.internal_points??[]){
      stats.folds++
      assert.ok(passage.arrival?.id&&passage.departure?.id&&passage.reason?.trim())
      assert.ok(passage.clips?.length&&passage.clips.every(validClip),'same-line passage lost signed detail')
      requests.push({row,kind:'same-line passage',clips:passage.clips})
    }
  }
  assert.equal(stats.failed,proof.output_failed)
  for(let i=0;i<requests.length;i+=4){
    await Promise.all(requests.slice(i,i+4).map(async p=>{
      let count=0
      for(const window of traceWindows(p.clips)){
        const signed=await invoke('national_repair',{snapshot,request:{action:'ports',query:{operation:'junction_trace',clips:window.request}}})
          .catch(e=>{throw Error('读取第 '+p.row+' 行 '+p.kind+' 第 '+(window.index+1)+' 页：'+e.message)})
        assert.equal(signed.length,window.request.length,p.kind+' count at row '+p.row)
        for(const [j,hit]of signed.entries()){
          const raw=window.request[j]
          assert.deepEqual([hit.edge,hit.forward,hit.start,hit.end],raw,p.kind+' changed directed sequence at row '+p.row)
          assert.ok(hit.from&&hit.to&&hit.way,p.kind+' lost stable node / OSM-source readback at row '+p.row)
          assert.ok(!hit.rejection,p.kind+' failed native revalidation at row '+p.row+': '+hit.rejection)
        }
        count+=signed.length-window.overlap
      }
      assert.equal(count,p.clips.length,p.kind+' did not read every clip once at row '+p.row)
      stats.detailClips+=count
    }))
  }
  return stats
}
try{
  for(const input of rows.slice(results.length)){
    assert.equal(ws.readyState,WebSocket.OPEN,'native stopped; resume without changing the manifest')
    const start=performance.now()
    let r
    try{r={...input,pass:true,...await audit(input)}}
    catch(e){r={...input,pass:false,error:String(e?.message??e)}}
    r.ms=Math.round(performance.now()-start)
    await appendFile(receipt,JSON.stringify(r)+'\n')
    results.push(r)
    console.log(JSON.stringify(r))
  }
  const out={...metadata,checked:results.length,passed:results.filter(r=>r.pass).length,
    failures:results.filter(r=>!r.pass),byStratum:Object.fromEntries(['completed','incomplete'].map(s=>{
      const stratum=results.filter(r=>r.expected===s)
      return [s,{tested:stratum.length,passed:stratum.filter(r=>r.pass).length}]
    }))}
  await writeFile(join(output,'batch-summary.json'),JSON.stringify(out,null,2))
  if(out.passed!==120)process.exitCode=1
}finally{ws.close()}
