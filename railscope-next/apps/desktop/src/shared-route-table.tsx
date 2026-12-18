import {useEffect,useRef,useState,type ReactNode} from 'react'
import {invoke} from '@tauri-apps/api/core'
import type {Geometry} from 'geojson'
import type {PlanDetail} from './research-data'
import type {Summary} from './api'
import {WheelSelect} from './corridor-workbench'
import {describeError,opsApi,type ControlStep,type Corridor,type CorridorPreview} from './operations-api'

type End={id:string;name:string;point?:[number,number];clip?:boolean;place_id?:string;group?:boolean;entry?:string;choice_key?:string;connector?:[string,boolean][]}
type Line={id:string;name:string}
type Segment={from:End|null;to:End|null;line_id?:string|null;line_name?:string|null;status:string;reason?:string
  local_index?:number;trace?:[string,boolean][]|null;diagnostics?:{index:number;from:string;to:string;reason:string}[]}
type Readback={group?:string|null;reference_source?:string;refs:{code:string;run:string}[];rows:Segment[];
  projection?:Segment[];first:string;last:string}
type Draft={key:number;end:End|null;line:Line|null;segment?:Segment;status:string}
type SavedRow=Pick<Draft,"key"|"end"|"line"|"status">
type Saved={revision:number;proposed:{signature:string;order:number[];edits:SavedRow[]}}
const DRAFT="shared-two-column-v1"
type Response<T>={options:T[];limited:boolean;direct_count?:number;crossover_count?:number}
export type RepairFocus={index?:number;join?:boolean;tracks?:string[]}
type Props={snapshot:string;day:string;run:PlanDetail;selected?:Summary;highlight?:number;
  show:(g:Geometry|null)=>void;locate:(p:[number,number])=>void;
  accepted:(c:Corridor)=>void;chooseRun:(id:string)=>void;renderRepair?:(focus:RepairFocus)=>ReactNode}
const query=<T,>(snapshot:string,operation:string,args:Record<string,unknown>)=>
  invoke<T>('national_repair',{snapshot,request:{action:'ports',query:{operation,...args}}})
const anchor=(e:End|null|undefined,arrival=false)=>e?.id?{id:(e.group||e.clip)&&e.place_id?e.place_id:arrival?e.entry??e.id:e.id,group:!!(e.group||(e.clip&&e.place_id))}:null
const fixed=(label:string,group?:string|null,source?:End|null):End=>source?.id?
  {...source,name:label,place_id:group??source.place_id}:{id:group??'',name:label,place_id:group??undefined,group:!!group}
function initial(d:Readback,run:PlanDetail):Draft[]{
  const control=d.group?d.rows:d.projection??[]
  const a=run.stops[0]?.rail_id,z=run.stops.at(-1)?.rail_id
  if(!control.length)return [{key:0,end:fixed(d.first,a),line:null,status:'failed'},
    {key:1,end:fixed(d.last,z),line:null,status:'terminal'}]
  const rows:Draft[]=control.map((r,i)=>({key:i,end:i===0?fixed(d.first,a,r.from):r.from,
    line:r.line_id?{id:r.line_id,name:r.line_name??'已绑定线路'}:null,status:r.status,segment:r}))
  rows.push({key:rows.length,end:fixed(d.last,z,control.at(-1)?.to),line:null,status:'terminal'})
  return rows
}
export function SharedRouteTable({snapshot,day,run,highlight,show,locate,accepted,chooseRun,renderRepair}:Props){
  const [data,setData]=useState<Readback>(), [rows,setRows]=useState<Draft[]>([])
  const [active,setActive]=useState<number>(),[repair,setRepair]=useState<RepairFocus>()
  const [result,setResult]=useState<CorridorPreview>(),[pending,setPending]=useState(false)
  const [changed,setChanged]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
  const nextKey=useRef(10000)
  const [revision,setRevision]=useState(0)
  const base=useRef<Draft[]>([])
  const signature=useRef('')
  const repairCall=<T,>(action:string,args:Record<string,unknown>={})=>
    invoke<T>('national_repair',{snapshot,request:{action,day:run.day,id:run.id,issue:DRAFT,...args}})
  const enabled=run.day===day&&!pending
  useEffect(()=>{
    let live=true
    setRows([]);setData(undefined);setChanged(false);setPending(false);setResult(undefined)
    setActive(undefined);setRepair(undefined);setNotice('');setError('');setRevision(0);base.current=[];signature.current=''
    void Promise.all([
      invoke<Readback>('national_repair',{snapshot,request:{action:'shared',day:run.day,run:run.id}}),
      repairCall<Saved|null>('draft').catch(()=>null)
    ]).then(([d,s])=>{
      if(!live)return
      const original=initial(d,run)
      base.current=original
      let hash=2166136261
      for(const c of JSON.stringify([d.group??null,original.map(r=>[r.end?.id,r.line?.id,r.status])]))
        hash=Math.imul(hash^c.charCodeAt(0),16777619)>>>0
      signature.current=hash.toString(16)
      setData(d);setRows(original);setRevision(s?.revision??0)
      if(s?.proposed.signature!==signature.current||!s.proposed.order.length||!s.proposed.edits.length)return
      const byKey=new Map(original.map(r=>[r.key,r]))
      const patches=new Map(s.proposed.edits.map(r=>[r.key,r]))
      const final=original.at(-1)!
      if(s.proposed.order[0]!==0||s.proposed.order.at(-1)!==final.key||s.proposed.order.length>384)return
      const restored=s.proposed.order.map(k=>{
        const raw=byKey.get(k), patch=patches.get(k)
        if(!patch)return raw
        const fixedName=k===0||k===final.key?raw?.end?.name:undefined
        return {...raw,...patch,end:fixedName&&patch.end?{...patch.end,name:fixedName}:patch.end}
      }).filter((r):r is Draft=>!!r)
      if(restored.length===s.proposed.order.length){
        nextKey.current=Math.max(10000,...s.proposed.order)+1
        setRows(restored);setChanged(true);setNotice('已载入本运营日的编排草稿，未应用到运行。')
      }
    }).catch(e=>{if(live)setError(describeError(e))})
    return ()=>{live=false}
  },[snapshot,run.id,run.day])
  useEffect(()=>{
    if(highlight==null||!data)return
    const row=rows.find(r=>r.segment?.local_index===highlight||r.segment?.diagnostics?.some(x=>x.index===highlight))
    if(row){setActive(row.key);setRepair({index:highlight});document.getElementById('shared-row-'+row.key)?.scrollIntoView({block:'nearest'})}
  },[highlight,data])
  function change(v:Draft[]){
    if(!enabled)return
    setRows(v);setChanged(true);setResult(undefined);setNotice('');setError('');show(null)
  }
  function endpoint(i:number,e:End){
    change(rows.map((v,j)=>j===i?{...v,end:e,status:j===rows.length-1?'terminal':v.status==='failed'?'failed':'pending'}:
      j===i-1?{...v,status:v.status==='failed'?'failed':'pending'}:v))
    if(e.point)locate(e.point)
  }
  function insert(i:number) {
    if(rows.length>=384)return
    // The old outgoing line still belongs to the old row; don't silently
    // move it to the inserted endpoint or change any following choices.
    const newRow:Draft={key:nextKey.current++,end:null,line:null,status:'failed'}
    change([...rows.slice(0,i+1),newRow,...rows.slice(i+1)])
  }
  const usable=(r:Draft)=>r.end?.id&&!r.end.clip&&!r.end.group
  const previewable=enabled&&changed&&rows.length>=2&&rows.length<=384&&rows.every((r,i)=>usable(r)&&(i===rows.length-1||r.line?.id))
  async function preview(){
    if(!previewable||!data)return
    setPending(true);setError('');setResult(undefined)
    try{
      const steps:ControlStep[]=rows.map(r=>({node_id:r.end!.id,line_id:r.line?.id??null,via_edge:null}))
      const name=data.first+' → '+data.last
      const value=await query<CorridorPreview>(snapshot,'compose_channel',{name,steps:rows.map((r,i)=>({
        entry:r.end!.entry??r.end!.id,exit:r.end!.id,line:steps[i].line_id,connector:r.end!.connector??[]
      }))})
      const resolved=value.corridor.edge_refs
      let cursor=0
      for(let i=0;i<rows.length-1;i++){
        const r=rows[i],o=r.segment
        if(!o?.trace?.length||o.from?.id!==r.end?.id||o.to?.id!==(rows[i+1].end?.entry??rows[i+1].end?.id)||o.line_id!==r.line?.id)continue
        const n=resolved.findIndex((_,j)=>j>=cursor&&o.trace!.every(([id,f],k)=>resolved[j+k]?.edge_id===id&&resolved[j+k]?.forward===f))
        if(n<0)throw new Error('第 '+(i+1)+' 行已核验的轨段将被改动，已阻止保存。')
        cursor=n+o.trace.length
      }
      setResult(value);show(value.geometry);setNotice('拓扑参考已通过。另存后仍须按当天逐站和时刻验证才可应用。')
    }catch(e){setError(describeError(e));setNotice('未改原通道。')}finally{setPending(false)}
  }
  async function saveDraft(){
    if(!enabled||!data)return
    setPending(true);setError('')
    try{
      const original=new Map(base.current.map(r=>[r.key,r]))
      const edits:SavedRow[]=rows.flatMap(r=>{
        const prev=original.get(r.key)
        if(prev&&r.end===prev.end&&r.line===prev.line&&r.status===prev.status)return []
        return [{key:r.key,end:r.end,line:r.line,status:r.status}]
      })
      const out=await repairCall<{revision:number}>('save',{kind:'evidence',source:'界面手动端点和线路编排（草稿）',
        original:{},proposed:{signature:signature.current,order:rows.map(r=>r.key),edits},expected:revision})
      setRevision(out.revision);setNotice('编排草稿已保存，本车实际径路未改。')
    }catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  async function save(){
    if(!result||pending)return
    setPending(true)
    try{const c=await opsApi.saveCorridor(snapshot,result.corridor);accepted(c);setNotice('共享参考另存成功，未自动应用本车或其他车次。')}
    catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  function pickDiagnostic(r:Draft,index:number){
    setActive(r.key);setRepair({index,tracks:r.segment?.trace?.map(x=>x[0])})
    requestAnimationFrame(()=>document.getElementById('inline-corridor-repair')?.scrollIntoView({block:'nearest'}))
  }
  return <section className="shared-route-table" aria-label="共享走行通道">
    <header><strong>走行通道</strong>{data?.group?<small>同日 {data.refs.length>=501?'至少 501':data.refs.length} 个运行实例共用</small>:data?<small>尚未绑定整趟通道</small>:null}</header>
    {run.manual_corridor&&<p className="corridor-hint">本车存在个人覆盖；下方以正式参考为编排底稿。</p>}
    {data?.reference_source?.includes('模拟')&&<small>当前为模拟参考，不是实车调度径路。</small>}
    {data?<div className="shared-grid shared-heading"><span>端点</span><span>线路（驶向下一端点）</span></div>:
      !error&&<p className="atlas-empty">正在读取通道…</p>}
    {data&&!data.group&&<p className="corridor-hint">红行是尚未核定的物理走法。可先挑两条线路，再从中间端点筛选实际接轨点。</p>}
    {rows.map((r,i)=>{
      const terminal=i===rows.length-1
      return <div className="shared-record" id={'shared-row-'+r.key} key={r.key} data-state={r.status} data-active={active===r.key}>
        <div className="shared-grid" data-testid="two-column-row">
          <EndpointCell snapshot={snapshot} end={r.end} locked={i===0||terminal} disabled={!enabled}
            incoming={rows[i-1]?.line} outgoing={r.line} onPick={e=>endpoint(i,e)}/>
          {terminal?<output aria-label="终点无后续线路">—</output>:
            <LineCell snapshot={snapshot} value={r.line} from={r.end} to={rows[i+1]?.end} disabled={!enabled}
              onPick={line=>change(rows.map((x,j)=>j===i?{...x,line,status:x.status==='failed'?'failed':'pending'}:x))}/>}
        </div>
        {r.status==='failed'&&<small className="shared-fault">{r.segment?.reason||'走法待核定'}</small>}
        {!terminal&&enabled&&<div className="shared-row-tools">
          <button type="button" className="secondary compact" disabled={rows.length>=384} onClick={()=>insert(i)}>下方插入端点</button>
          {i>0&&r.key>=10000&&<button type="button" className="secondary compact" onClick={()=>change(rows.filter(x=>x.key!==r.key))}>移除此插入行</button>}
          {r.segment?.diagnostics?.length&&renderRepair?<details>
            <summary>展开诊断记录（{r.segment.diagnostics.length}）</summary>
            {r.segment.diagnostics.map(q=><div key={q.index}>
              <button type="button" className="secondary compact" onClick={()=>pickDiagnostic(r,q.index)}>{q.from} → {q.to}</button>
              {q.reason&&<small>{q.reason}</small>}
            </div>)}
          </details>:null}
        </div>}
      </div>
    })}
    {repair&&renderRepair&&<div id="inline-corridor-repair" className="shared-repair-panel">{renderRepair(repair)}</div>}
    {data&&<div className="shared-actions">
      <button type="button" className="secondary compact" disabled={!changed||pending} onClick={()=>{
        setRows(initial(data,run));setChanged(false);setResult(undefined);setNotice('');setError('');show(null)}}>恢复原通道</button>
      <button type="button" className="secondary compact" disabled={!enabled||!changed&&revision===0} onClick={()=>void saveDraft()}>保存编排草稿</button>
      <button type="button" className="secondary compact" disabled={!previewable} onClick={()=>void preview()}>校验并预览</button>
      <button type="button" className="primary compact" disabled={!result||pending} onClick={()=>void save()}>另存共享通道</button>
    </div>}
    {changed&&!previewable&&<small>先补齐各行线路和实际接轨端点。首末站身份固定，只能展开选择该站的有来源端口。</small>}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="error-text">{error}</p>}
    {!!data&&data.refs.length>1&&<details><summary>使用这条通道的车次</summary>
      <select value={run.id} aria-label="打开同通道车次" onChange={e=>chooseRun(e.target.value)}>
        {data.refs.map(x=><option key={x.run} value={x.run}>{x.code}</option>)}
      </select></details>}
  </section>
}
function LineCell({snapshot,value,from,to,disabled,onPick}:{snapshot:string;value:Line|null;from?:End|null;to?:End|null;disabled:boolean;onPick:(l:Line)=>void}){
  const [open,setOpen]=useState(false), [name,setName]=useState(''),[busy,setBusy]=useState(false)
  const [options,setOptions]=useState<Line[]>([]),[note,setNote]=useState('')
  const [lineFirst,setLineFirst]=useState(false)
  const left=lineFirst?null:anchor(from),right=lineFirst?null:anchor(to,true)
  useEffect(()=>{
    if(!open)return
    let current=true
    setBusy(true);setNote('');setOptions([])
    const timer=setTimeout(()=>void query<Response<Line>>(snapshot,'anchor_lines',{from:left,to:right,name})
      .then(r=>{if(current){setOptions(r.options);setNote(r.limited?'搜索到达上限，未返回的线路不能判为不通。':!r.options.length?'没有已确认的符合项。':'')}})
      .catch(e=>{if(current)setNote(describeError(e))}).finally(()=>{if(current)setBusy(false)}),name?180:0)
    return ()=>{current=false;clearTimeout(timer)}
  },[snapshot,open,name,left?.id,left?.group,right?.id,right?.group])
  return <details className="two-column-cell" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary title={value?.name}>{value?.name||'选择线路'}</summary>
    {!disabled&&open&&<div className="two-column-options">
      <input placeholder={left||right?'筛选符合端点的线路':'输入线路名称'} aria-label="查找线路" value={name} onChange={e=>setName(e.target.value)}/>
      <WheelSelect value={value?.id??''} aria-label="选择驶向下一端点的线路" disabled={busy} onValue={id=>{
        const found=options.find(x=>x.id===id);if(found)onPick(found)}}>
        <option value="">{busy?'正在核对有向接续…':'选择线路'}</option>
        {value&&!options.some(l=>l.id===value.id)&&<option disabled value={value.id}>{value.name}（当前）</option>}
        {options.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}
      </WheelSelect>
      {note&&<small>{note}</small>}
      {!!(from||to)&&<button type="button" className="secondary compact" onClick={()=>setLineFirst(v=>!v)}>
        {lineFirst?'改按两端筛线路':'先选线路，再找接轨端点'}
      </button>}
      {lineFirst&&<small>线路优先候选；尚未核对与固定端点的接续。</small>}
    </div>}
  </details>
}
function EndpointCell({snapshot,end,locked,incoming,outgoing,disabled,onPick}:{
  snapshot:string;end:End|null;locked:boolean;incoming?:Line|null;outgoing?:Line|null;disabled:boolean;onPick:(e:End)=>void}){
  const [open,setOpen]=useState(false), [name,setName]=useState('')
  const [places,setPlaces]=useState<(End&{kind:string})[]>([])
  const [choices,setChoices]=useState<End[]>([]),[note,setNote]=useState('')
  const [busy,setBusy]=useState(false), [placesError,setPlacesError]=useState('')
  const [outside,setOutside]=useState(false)
  const g=!outside?(end?.place_id??(end?.group?end.id:undefined)):undefined
  const shouldFind=!!g||!!incoming&&!!outgoing
  useEffect(()=>{
    if(!open||!shouldFind)return
    let current=true
    setChoices([]);setBusy(true);setNote('')
    const args=g?{place:{id:g,group:true},incoming:incoming?.id??null,outgoing:outgoing?.id??null}:
      {incoming:incoming!.id,outgoing:outgoing!.id,group:null}
    void query<Response<End>>(snapshot,g?'anchor_ports':'transfer_points',args)
      .then(r=>{if(current){setChoices(r.options);setNote(r.limited?'候选较多，建议先指定站或线路所缩小范围。':!r.options.length?
        '未找到共同节点或限定范围内的实际短渡线。':r.direct_count===0&&r.crossover_count?
        '没有同一个接轨节点；以下是有实轨证据的短渡线，两端有区别。':'')}})
      .catch(e=>{if(current)setNote(describeError(e))}).finally(()=>{if(current)setBusy(false)})
    return ()=>{current=false}
  },[open,shouldFind,snapshot,g,incoming?.id,outgoing?.id])
  useEffect(()=>{
    if(!open||locked||!name.trim()){setPlaces([]);return}
    let current=true;setPlaces([]);setPlacesError('')
    const timer=setTimeout(()=>void query<(End&{kind:string})[]>(snapshot,'search_places',{name})
      .then(r=>{if(current)setPlaces(r)}).catch(e=>{if(current)setPlacesError(describeError(e))}),180)
    return ()=>{current=false;clearTimeout(timer)}
  },[snapshot,open,locked,name])
  return <details className="two-column-cell" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary title={end?.name}>{end?.name||'选择端点'}{locked&&<small> · 固定</small>}</summary>
    {!disabled&&open&&<div className="two-column-options">
      {!locked&&<input aria-label="按名称找车站或线路所" placeholder="站名或线路所名" value={name} onChange={e=>setName(e.target.value)}/>}
      {!!places.length&&<WheelSelect aria-label="按站或线路所选择端点组" value="" onValue={v=>{
        const e=places.find(p=>p.id===v);if(e){setOutside(false);onPick({...e,group:true,place_id:e.id})}
      }}><option value="">选择站／线路所</option>{places.map(e=><option key={e.id} value={e.id}>{e.name} · {e.kind==='station'?'车站':'线路所'}</option>)}</WheelSelect>}
      {!locked&&end?.place_id&&incoming&&outgoing&&<button type="button" className="secondary compact"
        onClick={()=>setOutside(x=>!x)}>{outside?'只查该站／所实际关联端点':'查看两条线路全部接轨端点'}</button>}
      {busy&&<small>查找实际轨道接续…</small>}
      {!!choices.length&&<WheelSelect aria-label="选择有向接轨端点" value={choices.some(x=>(x.choice_key??x.id)===(end?.choice_key??end?.id))?(end!.choice_key??end!.id):''} onValue={v=>{
        const e=choices.find(p=>(p.choice_key??p.id)===v);if(e)onPick({...e,name:locked?end!.name:e.name,place_id:g??e.place_id,group:false})
      }}><option value="">选择实际接轨端点</option>{choices.map((e,i)=><option key={e.choice_key??e.id} value={e.choice_key??e.id}>
        {e.name}{choices.some((x,j)=>j!==i&&x.name===e.name)?' · 接轨 '+(i+1):''}</option>)}</WheelSelect>}
      {note&&<small>{note}</small>}{placesError&&<small>{placesError}</small>}
      {!shouldFind&&<small>{locked?'该站暂缺可关联的端点。':'选相邻两条线路，或按站／所名称指定端点组。'}</small>}
    </div>}
  </details>
}
