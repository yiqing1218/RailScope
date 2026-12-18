import {useEffect,useState,type ReactNode} from 'react'
import {invoke} from '@tauri-apps/api/core'
import type {Geometry} from 'geojson'
import type {PlanDetail} from './research-data'
import type {Summary} from './api'
import {WheelSelect} from './corridor-workbench'
import {NamedPortPicker} from './named-port-picker'
import {describeError,opsApi,type ControlPoint,type ControlStep,type Corridor,type CorridorPreview} from './operations-api'

type Endpoint={id:string; name:string; point?:[number,number]; clip?:boolean}
type Line={id:string;name:string}
type Row={from:Endpoint;to:Endpoint;line_id?:string|null;line_name?:string|null;line_options?:Record<string,string>;status:string;reason?:string;local_index?:number;track_count?:number;trace?:[string,boolean][]|null;diagnostic_only?:boolean;candidate_lines?:string[];reported_join?:{station?:string;reason?:string};clock?:{departure:number;arrival:number;seconds:number}}
type Shared={group?:string|null;corridor?:string;reference_source?:string;refs:{code:string;run:string}[];rows:Row[];first:string;last:string}
export type RepairFocus={index?:number;join?:boolean;tracks?:string[]}
type Props={snapshot:string;day:string;run:PlanDetail;selected?:Summary;highlight?:number;
  show:(g:Geometry|null)=>void;locate:(p:[number,number])=>void;
  accepted:(c:Corridor)=>void;chooseRun:(id:string)=>void;renderRepair?:(focus:RepairFocus)=>ReactNode}
const blank=()=>({id:'',name:''})
const atClock=(x:number)=>{const n=Math.floor(x/86400);const h=Math.floor(x/3600)%24;const m=Math.floor(x/60)%60;
  return (n?'+'+n+'天 ':'')+String(h).padStart(2,'0')+':'+String(m).padStart(2,'0')}
const empty=(from=blank()):Row=>({from,to:blank(),status:'pending',line_id:null})
const lookup=<T,>(snapshot:string,op:string,args:Record<string,unknown>)=>opsApi.corridorQuery<T>(snapshot,op,args)
export function SharedRouteTable({snapshot,day,run,highlight,show,locate,accepted,chooseRun,renderRepair}:Props){
  const [data,setData]=useState<Shared>()
  const [rows,setRows]=useState<Row[]>([])
  const [name,setName]=useState('')
  const [pending,setPending]=useState(false)
  const [editing,setEditing]=useState(false)
  const [active,setActive]=useState<number>()
  const [repair,setRepair]=useState<RepairFocus>()
  const [result,setResult]=useState<CorridorPreview>()
  const [error,setError]=useState('')
  const [status,setStatus]=useState('')
  const start=run.stops[0]
  useEffect(()=>{
    let live=true
    setData(undefined);setRows([]);setRepair(undefined);setActive(undefined);setResult(undefined);setEditing(false);setError('');setStatus('');setName('')
    void invoke<Shared>('national_repair',{snapshot,request:{action:'shared',day:run.day,run:run.id}})
      .then(x=>{if(!live)return;setData(x);setRows(x.rows.length?x.rows:[empty()]);setName(x.first+' → '+x.last)})
      .catch(e=>{if(live)setError(describeError(e))})
    return ()=>{live=false}
  },[snapshot,run.id,run.day])
  useEffect(()=>{
    if(highlight==null||!data)return
    const n=data.rows.findIndex(x=>x.local_index===highlight);if(n<0)return
    setActive(n);setRepair({index:highlight});document.getElementById('shared-row-'+n)?.scrollIntoView({block:'nearest'})
  },[highlight,data])
  useEffect(()=>{if(repair)document.getElementById('inline-corridor-repair')?.scrollIntoView({block:'nearest'})},[repair])
  function pickRepair(i:number,r:Row,join=false){
    setActive(i);setRepair({index:r.local_index,join,tracks:r.trace?.map(t=>t[0])})
  }
  function change(next:Row[]){
    if(!canEdit||pending)return
    setRows(next);setEditing(true);setResult(undefined);setError('');setStatus('');show(null)
  }
  function chooseEnd(i:number,choice:ControlPoint){
    const endpoint:Endpoint={id:choice.id,name:choice.name,point:choice.point}
    if(rows[i]?.to.id===choice.id&&!rows[i].to.clip){locate(choice.point);return}
    change(rows.map((r,j)=>i===j?{...r,to:endpoint,status:'pending',reason:'终点已更改，待局部校验'}:i+1===j?
      {...r,from:endpoint,status:'pending',reason:'保留原线路和终点，仅复验与前一段的接续'}:r))
    locate(choice.point)
  }
  function chooseStart(choice:ControlPoint){
    if(rows[0]?.from.id===choice.id&&!rows[0].from.clip){locate(choice.point);return}
    change(rows.map((r,i)=>i? r:{...r,from:{id:choice.id,name:choice.name,point:choice.point},
      status:'pending',reason:'保留原线路，起点已改待复验'}))
    locate(choice.point)
  }
  const canPreview=editing&&rows.length>0&&rows.length<=17&&rows.every((r,i)=>r.from.id&&r.to.id&&r.line_id&&!r.from.clip&&!r.to.clip&&(!i||rows[i-1].to.id===r.from.id))
  async function preview(){
    if(!canPreview||pending)return
    setPending(true);setError('');setResult(undefined)
    try{
      const steps:ControlStep[]=rows.map(r=>({node_id:r.from.id,line_id:r.line_id??null,via_edge:null}))
      steps.push({node_id:rows.at(-1)!.to.id,line_id:null,via_edge:null})
      const value=await lookup<CorridorPreview>(snapshot,'resolve',{name,mode:'rail',steps,strict:false})
      const resolved=value.corridor.edge_refs.map(e=>[e.edge_id,e.forward] as const)
      let cursor=0
      for(const [index,r] of rows.entries()){
        const original=data?.rows[index]
        if(!original?.trace?.length||original.from.id!==r.from.id||original.to.id!==r.to.id||original.line_id!==r.line_id)continue
        const trace=original.trace
        const first=resolved.findIndex((_,i)=>i>=cursor&&trace.every(([id,f],j)=>resolved[i+j]?.[0]===id&&resolved[i+j]?.[1]===f))
        if(first<0)throw new Error('第 '+(index+1)+' 行原径路会被改动，已阻止保存。请只调整需要变更的行。')
        cursor=first+trace.length
      }
      setResult(value);show(value.geometry);setStatus('拓扑参考已通过。保存为新版本后，再选择适用车次。')
    }catch(e){setError(describeError(e));setStatus('整趟未通过，未改已保存的通道。')}
    finally{setPending(false)}
  }
  async function save(){
    if(!result||pending)return
    setPending(true);setError('')
    try{
      const c=await opsApi.saveCorridor(snapshot,{...result.corridor,name})
      setStatus('共享通道已另存。不会自动替换其他车次。');accepted(c)
    }catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  const canEdit=run.day===day
  return <section className="shared-route-table" aria-label="共享走行通道">
    <header><strong>走行通道</strong>
      {data?.group&&<small title={data.group}>同日 {data.refs.length>=501?'至少 501':data.refs.length} 个运行实例共用</small>}
      {data&&!data.group&&<small>尚未绑定完整通道</small>}
    </header>
    {run.manual_corridor&&<p className="corridor-hint">当前运行有个人覆盖。下表是正式参考；应用和撤销在表下方。</p>}
    {data?.reference_source?.includes('模拟')&&<small>当前为模拟参考，非实车调度径路。</small>}
    {!!data&&<div className="shared-grid shared-heading"><span>起点／换线点</span><span>接轨线路</span><span>下个端点</span></div>}
    {data&&!data.group&&<p className="corridor-hint">这是待修区间，不是已贯通的通道。点「修这一段」直接选择走法；没有候选时可指定实际端点。</p>}
    {!data&&!error&&<p className="atlas-empty">正在读取通道与原始线路…</p>}
    {rows.map((r,i)=><div className="shared-record" id={'shared-row-'+i} key={i} data-state={r.status} data-active={active===i}>
      <div className="shared-grid">
        {r.diagnostic_only?<output title={r.from.name}>{r.from.name}</output>:i===0?<details className="shared-start"><summary title={r.from.name}>{r.from.name||'选择起点'}</summary>
          <NamedPortPicker snapshot={snapshot} line={r.line_id} role="departure" initial={start?.name} placeId={start?.rail_id} onPick={chooseStart}/>
        </details>:<output title={r.from.name}>{r.from.name||'承接上一行'}</output>}
        {r.diagnostic_only?<><output title={r.candidate_lines?.join('、')}>{r.candidate_lines?.length?r.candidate_lines.join(' / '):'走法待核实'}</output><output title={r.to.name}>{r.to.name}</output></>:
          <SegmentChoices snapshot={snapshot} row={r} enabled={canEdit&&!pending}
          onLine={line=>change(rows.map((q,j)=>j===i?{...q,line_id:line.id,line_name:line.name,status:'pending',reason:''}:q))}
          onEnd={choice=>chooseEnd(i,choice)}/>}
      </div>
      {r.status==='failed'&&<small className="shared-fault" role="status">{r.reason||'这一段未接通'}</small>}
      {r.status==='pending'&&!editing&&!r.diagnostic_only&&<small className="shared-unknown">走法待核实</small>}
      {r.diagnostic_only&&r.status!=='failed'&&r.reason&&<small className="shared-unknown">{r.reason}</small>}
      {r.clock&&<small className="shared-clock">时刻表 {atClock(r.clock.departure)} → {atClock(r.clock.arrival)} · {Math.floor(r.clock.seconds/60)} 分{r.clock.seconds%60?' '+r.clock.seconds%60+' 秒':''}</small>}
      {canEdit&&renderRepair&&(r.diagnostic_only||r.status==='failed'||r.from.clip||r.to.clip)&&<div className="shared-row-tools">
        <button type="button" className="secondary compact" aria-label={'修这一段 '+r.from.name+'到'+r.to.name} aria-expanded={!!repair&&active===i}
          onClick={()=>pickRepair(i,r)}>修这一段</button>
        {r.reported_join&&<button type="button" className="secondary compact" title={r.reported_join.reason}
          onClick={()=>pickRepair(i,r,true)}>修 {r.reported_join.station||r.to.name} 接续</button>}
      </div>}
    </div>)}
    {repair&&renderRepair&&<div className="shared-repair-panel" id="inline-corridor-repair">{renderRepair(repair)}</div>}
    {data?.group&&<div className="shared-actions">
      <button className="secondary compact" disabled={!canEdit||pending||rows.length>=17||!rows.at(-1)?.to.id} onClick={()=>change([...rows,empty(rows.at(-1)?.to)])}>添加下一段</button>
      <button className="secondary compact" disabled={pending} onClick={()=>{setRows(data.rows.length?data.rows:[empty()]);setEditing(false);setResult(undefined);setError('');setStatus('');show(null)}}>恢复原通道</button>
      <button className="secondary compact" disabled={pending||!canPreview||!name.trim()} onClick={()=>void preview()}>校验并预览</button>
      <button className="primary compact" disabled={pending||!result} onClick={()=>void save()}>另存共享通道</button>
    </div>}
    {editing&&rows.some(r=>r.from.clip||r.to.clip)&&<small>原径路的轨内停点保留。编排新版本时，请先把修改涉及的端点选为实体节点。</small>}
    {status&&<p role="status">{status}</p>}
    {error&&<p role="alert" className="error-text">{error}</p>}
    {data&&data.refs.length>1&&<details><summary>使用这条通道的车次</summary>
      <select value={run.id} aria-label="打开同通道车次" onChange={e=>chooseRun(e.target.value)}>
        {data.refs.map(x=><option key={x.run} value={x.run}>{x.code}</option>)}
      </select>
    </details>}
  </section>
}

function SegmentChoices({snapshot,row,enabled,onLine,onEnd}:{snapshot:string;row:Row;enabled:boolean;onLine:(l:Line)=>void;onEnd:(p:ControlPoint)=>void}){
  const [lines,setLines]=useState<Line[]>()
  const [loadLine,setLoadLine]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    let live=true;setLines(undefined);setError('')
    if(loadLine&&row.from.id&&!row.from.clip)void lookup<Line[]>(snapshot,'lines',{node:row.from.id,mode:'rail'}).then(v=>{if(live)setLines(v)}).catch(e=>{if(live)setError(describeError(e))})
    return ()=>{live=false}
  },[loadLine,snapshot,row.from.id,row.from.clip])
  const available=lines??[]
  return <>
    <WheelSelect value={row.line_id??''} aria-label="接轨线路" disabled={!enabled||!row.from.id||row.from.clip} onFocus={()=>setLoadLine(true)} onValue={id=>{const found=available.find(l=>l.id===id);if(found)onLine(found)}} title={error||row.line_name||undefined}>
      <option value="">{loadLine&&!lines?'正在筛选接轨线路…':row.line_name||'选择接轨线路'}</option>
      {row.line_id&&!available.some(x=>x.id===row.line_id)&&<option value={row.line_id} disabled>{row.line_name||'当前线路'}</option>}
      {available.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}
    </WheelSelect>
    <details className="shared-start">
      <summary title={row.to.name}>{row.to.name||'选择车站或线路所'}</summary>
      {!enabled?<small>此运营日不可编辑</small>:<NamedPortPicker key={row.to.name} snapshot={snapshot} line={row.line_id}
        role="arrival" initial={row.to.name==='未命名接轨点'?'':row.to.name} onPick={onEnd}/>}
    </details>
  </>
}
