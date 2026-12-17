import {useEffect,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {Crosshair,GitPullRequest} from 'lucide-react'
import type {Geometry} from 'geojson'
import type {MapController} from './map'
import {corridorKey,describeError,opsApi,type ControlPoint,type Corridor} from './operations-api'
import type {PlanDetail} from './research-data'
import type {RepairLine} from './national-repair'

type Track=[string,boolean]
type Patch={index:number;from:string;to:string;line:string;tracks:Track[]}
type Row=Patch&{status:string;reason:string;from_name:string;to_name:string;from_station:string|null;to_station:string|null;
  display_tracks:Track[];points:[number,number][];geometry:Geometry;original:Omit<Patch,'index'>;candidates:Track[][]}
type Join={index:number;status:string;reason:string|null;arrival?:string;departure?:string;points?:([number,number]|null)[]}
type Result={name:string;rows:Row[];joins:Join[];failed:number;clock_conflict:boolean;revision:number;
  changed:number[];edits:Patch[];ready:boolean;reference?:{id:string;version?:number;source:string;verification:string};publish_error?:string;published?:Corridor}
type Gap={from_id:string;to_id:string;from:string;to:string;profile:string;affected:number;runs:{id:string;code:string;index:number}[]}
type Library={corridors:Pick<Corridor,'id'|'version'|'name'>[];gaps:Gap[];published:{id:string;code:string;origin:string;destination:string;corridor:string}[]}
const profileNames:Record<string,string>={classic:'普速',mixed:'动车／城际',fast:'高速'}
const states:Record<string,string>={bound:'已接通',ok:'物理校验通过',failed:'未接通',unknown:'待核实',separate:'时刻冲突'}
const query=<T,>(snapshot:string,args:Record<string,unknown>)=>invoke<T>('national_repair',{snapshot,request:{action:'local',query:args}})
const idPart=(x:string)=>x.slice(0,8)
const span=(a:number,b:number)=>a===b?'第 '+(a+1)+' 行':'第 '+(a+1)+'–'+(b+1)+' 行'
const routeRow=(row:Row)=>[row.from_name||idPart(row.from)||'起点',row.to_name||idPart(row.to)||'终点'].join(' → ')
const textTracks=(tracks:Track[])=>tracks.map(([id,dir])=>id+' '+(dir?'+':'−')).join('\n')

type Props={snapshot:string;day:string;line?:RepairLine;run?:PlanDetail|null;focus?:{run:string;index:number};
  chooseRun:(id:string,index?:number)=>void;map?:MapController;selectedTrack?:string;accepted:(corridor:Corridor)=>void}
export function LocalCorridorRepair({snapshot,day,line,run,focus,chooseRun,map,selectedTrack,accepted}:Props){
  const [library,setLibrary]=useState<Library>()
  const [version,setVersion]=useState('')
  const [result,setResult]=useState<Result>()
  const [edits,setEdits]=useState<Patch[]>([])
  const [windowRows,setWindow]=useState<[number,number]>()
  const [active,setActive]=useState<number>()
  const [source,setSource]=useState('')
  const [pending,setPending]=useState(false)
  const [stale,setStale]=useState(false)
  const [status,setStatus]=useState('')
  const [raw,setRaw]=useState<Record<number,string>>({})
  const activeRun=run&&run.day===day?run.id:undefined
  const origin=version||(activeRun&&run?.manual_corridor?corridorKey(run.manual_corridor):'')
  const showRows=(data:Result,index:number,join?:Join)=>{
    const shapes=data.rows.slice(Math.max(0,index-1),index+2).flatMap(row=>
      row.geometry.type==='MultiLineString'?row.geometry.coordinates.map(coordinates=>({type:'LineString',coordinates} as Geometry)):[])
    if(shapes.length)map?.setCorridorPath({type:'GeometryCollection',geometries:shapes})
    else map?.setCorridorPath(null)
    const points=join?.points?.filter((p):p is [number,number]=>!!p)??data.rows[index]?.points??[]
    const fallback=run?.stops.slice(index,index+2).filter(s=>s.x!=null&&s.y!=null).map(s=>[s.x!,s.y!] as [number,number])??[]
    const markers=points.length?points:fallback
    map?.setExact(markers.length?{type:'MultiPoint',coordinates:markers}:null)
    if(markers.length){
      const x=markers.map(p=>p[0]),y=markers.map(p=>p[1])
      map?.fit([Math.min(...x),Math.min(...y),Math.max(...x),Math.max(...y)],14)
    }
  }
  useEffect(()=>()=>{map?.setCorridorPath(null);map?.setExact(null)},[map])
  useEffect(()=>{
    setVersion('');setLibrary(undefined);setResult(undefined);setActive(undefined)
    if(!line||!day)return
    let live=true
    void query<Library>(snapshot,{day,line:line.id}).then(x=>{if(live)setLibrary(x)})
      .catch(e=>{if(live)setStatus(describeError(e))})
    return ()=>{live=false}
  },[day,line?.id,snapshot])
  function args(){
    if(origin){
      const i=origin.lastIndexOf(':')
      return {day,line:line?.id,run:activeRun,origin:origin.slice(0,i),version:Number(origin.slice(i+1))}
    }
    return {day,line:line?.id,run:activeRun}
  }
  useEffect(()=>{
    setResult(undefined);setWindow(undefined);setActive(undefined);setEdits([]);setRaw({});setStale(false);setStatus('')
    if(!day||(!origin&&!activeRun))return
    let live=true
    void query<Result>(snapshot,args()).then(data=>{
      if(!live)return
      setResult(data);setEdits(data.edits)
      const requested=focus?.run===activeRun?focus?.index:undefined
      const issue=data.rows.findIndex(r=>r.status==='failed')
      const index=requested??(issue>=0?issue:undefined)
      if(index!=null&&data.rows[index]){setActive(index);showRows(data,index)}
    }).catch(e=>{if(live)setStatus(describeError(e))})
    return ()=>{live=false}
  },[snapshot,day,origin,activeRun,focus?.index])
  function openRow(index:number,join?:Join){
    if(!result)return
    setActive(index);setWindow(!join&&result.rows[index]?.status==='bound'?undefined:join?[index,index+1]:[index,index]);showRows(result,index,join)
  }
  function adjust(index:number, update:Partial<Patch>){
    if(!result||!windowRows||index<windowRows[0]||index>windowRows[1])return
    setEdits(old=>[...old.filter(x=>x.index!==index),{
      index,...result.rows[index].original,...old.find(x=>x.index===index),...update,
    }].sort((a,b)=>a.index-b.index))
    setStale(true)
  }
  async function preview(action:'preview'|'draft'|'publish'){
    if(!result||pending)return
    setPending(true);setStatus('')
    try {
      const next=await query<Result>(snapshot,{...args(),edits,expected:result.revision,source:source.trim(),
        save:action==='draft',publish:action==='publish'})
      setResult(next);setEdits(next.edits);setStale(false)
      if(active!=null)showRows(next,active)
      setStatus(action==='draft'?'已保存独立草稿，可继续修改其他断点。':action==='publish'?'已保存完整通道版本。应用前须核验本运营日整趟。':'预览完成')
      if(next.published)accepted(next.published)
    }catch(e){setStatus(describeError(e))}finally{setPending(false)}
  }
  return <section className="local-corridor" aria-label="通道断点局部修复">
    <h3><GitPullRequest size={18}/>通道断点局部修复</h3>
    {line&&<div className="local-library"><b>{line.name} · {day}</b>
      <label>通道版本<select aria-label="通道版本选择" value={version} onChange={e=>{
        if(!stale||window.confirm('放弃当前未预览编辑并切换通道版本？'))setVersion(e.target.value)
      }}><option value="">选择通道版本或下方车次</option>
        {library?.corridors.map(item=><option key={corridorKey(item)} value={corridorKey(item)}>{item.name} · v{item.version}</option>)}
      </select></label>
      {library?.published.length?<details className="dossier-subsection">
        <summary>已接通车次 · {library.published.length}{library.published.length===60?'+':''}</summary>
        <div className="local-gap-list">
          {library.published.map(item=><button className="secondary compact" key={item.id} title={item.corridor} onClick={()=>{
            if(stale&&!window.confirm('放弃当前未预览编辑并切换实例？'))return
            setVersion('');chooseRun(item.id)
          }}>{item.code} · {item.origin} → {item.destination}</button>)}
        </div>
      </details>:null}
      <div className="local-gap-list">
        {library?.gaps.map(gap=><details key={gap.profile+gap.from_id+gap.to_id}>
          <summary><strong>未接通</strong><span>{gap.from} → {gap.to} · {profileNames[gap.profile]} · {gap.affected} 趟</span></summary>
          <small>当前计划缺同方向区间候选 · 两站均为线路成员 · 实际断点待核实</small>
          {gap.runs.map(r=><button key={r.id} className="secondary compact" onClick={()=>{
            if(stale&&!window.confirm('放弃当前未预览编辑并切换实例？'))return
            setVersion('');chooseRun(r.id,r.index)
          }}>{r.code} · 第 {r.index+1} 行</button>)}
        </details>)}
        {library&&!library.gaps.length&&<small>该日没有两端均为本线成员的缺候选区间。</small>}
      </div>
    </div>}
    {!result&&(activeRun||origin)&&<p>正在读取原走行顺序与现有区间证据…</p>}
    {result&&<>
      <div className="local-overview"><b>{result.name}</b><span>{result.failed} 处未接通 · {result.rows.filter(r=>r.status==='unknown').length} 行待核实</span></div>
      {result.reference&&<small title={result.reference.id}>{result.reference.version?('通道 v'+result.reference.version):'已入库参考径路'}
        {' · '+result.reference.source}</small>}
      {result.clock_conflict&&<p className="local-clock">此实例存在时刻或来源冲突。时刻需要单独核对。</p>}
      <div className="local-rows">
        {result.rows.map((row,i)=>{
          const join=result.joins[i]
          const patch=edits.find(e=>e.index===i)
          const input=patch??{index:i,...row.original}
          const editing=!!windowRows&&i>=windowRows[0]&&i<=windowRows[1]
          return <div key={i}>
            <button className="local-row" data-state={row.status} aria-current={active===i?'true':undefined} onClick={()=>openRow(i)}>
              <b>{i+1}</b><span>{routeRow(row)}<small>{row.reason}</small></span><strong>{states[row.status]}</strong>
            </button>
            {row.status==='bound'&&active===i&&<details className="dossier-subsection">
              <summary>当前参考轨道 · {row.display_tracks.length} 段</summary>
              <ol>{row.display_tracks.map(([id,forward],seq)=><li key={seq}><code>{id}</code> {forward?'+':'−'}</li>)}</ol>
            </details>}
            {editing&&<div className="local-edit" aria-label={'编辑第 '+(i+1)+' 行'}>
              <b>编辑 {span(i,i)}</b>
              <div className="local-inputs">
                <NodeField label="起点／出站节点" station={row.from_station} snapshot={snapshot} value={input.from}
                  change={from=>adjust(i,{from})}/>
                <NodeField label="终点／进站节点" station={row.to_station} snapshot={snapshot} value={input.to}
                  change={to=>adjust(i,{to})}/>
              </div>
              <label>经由线路 ID<input value={input.line} placeholder={line?.name??'线路稳定 ID'} onChange={e=>adjust(i,{line:e.target.value})}/></label>
              {line&&<button className="secondary compact" onClick={()=>adjust(i,{line:line.id})}>用当前线路 · {line.name}</button>}
              <div className="local-end-track"><small>出站股道 {input.tracks[0]?.[0]??'未指定'}</small><small>进站股道 {input.tracks.at(-1)?.[0]??'未指定'}</small></div>
              <label>实际走行轨道与方向<textarea rows={3} aria-label="实际走行轨道与方向" value={raw[i]??textTracks(input.tracks)}
                onChange={e=>{
                  const value=e.target.value
                  setRaw(old=>({...old,[i]:value}))
                  const tracks:Track[]=value.split('\n').map(s=>s.trim()).filter(Boolean).map(row=>{
                    const [id,dir]=row.split(/\s+/)
                    return [id??'',dir==='+'||dir==='true']
                  })
                  adjust(i,{tracks})
                }}/></label>
              <small>每行写稳定轨道 ID 和 + / −，首末轨道分别约束出站与进站。交界处前一行控制进站，后一行控制出站。</small>
              {selectedTrack&&<div className="local-actions">
                {[true,false].map(dir=><button className="secondary compact" key={String(dir)} onClick={()=>{
                  const tracks:Track[]=[...input.tracks,[selectedTrack,dir]]
                  setRaw(old=>({...old,[i]:textTracks(tracks)}));adjust(i,{tracks})
                }}>追加地图轨道 {dir?'+':'−'}</button>)}
              </div>}
              {!!row.candidates.length&&<div className="local-actions">{row.candidates.map((candidate,k)=><button
                className="secondary compact" key={k} onClick={()=>{
                  setRaw(old=>({...old,[i]:textTracks(candidate)}));adjust(i,{tracks:candidate})
                }}>选已存候选 {k+1} · {candidate.length} 轨段</button>)}</div>}
              <button className="secondary compact" onClick={()=>{
                setRaw(old=>({...old,[i]:textTracks(row.original.tracks)}))
                setEdits(old=>old.filter(x=>x.index!==i));setStale(true)
              }}>此行恢复原值</button>
            </div>}
            {join?.status==='failed'&&<button className="local-join" onClick={()=>openRow(i,join)}>
              <Crosshair size={15}/>未接通 · 第 {i+1}/{i+2} 行站内接续 <small>{join.reason}</small>
            </button>}
          </div>
        })}
      </div>
      {windowRows&&<div className="local-actions">
        <b>修改范围 {span(...windowRows)}</b>
        <button className="secondary compact" disabled={windowRows[0]===0} onClick={()=>setWindow([windowRows[0]-1,windowRows[1]])}>加入上一行</button>
        <button className="secondary compact" disabled={windowRows[1]+1>=result.rows.length} onClick={()=>setWindow([windowRows[0],windowRows[1]+1])}>加入下一行</button>
      </div>}
      {(edits.length>0||windowRows)&&<div className="local-preview">
        <b>预览与应用</b>
        <span>{stale?'草稿待预览':result.changed.length?'已预览修改第 '+result.changed.map(i=>i+1).join('、')+' 行':'当前为原走行'}</span>
        {windowRows&&!stale&&<small>前端接口 {displayJoin(result.joins[windowRows[0]-1])} · 后端接口 {displayJoin(result.joins[windowRows[1]])}</small>}
        {result.publish_error&&<span role="alert">{result.publish_error}</span>}
        <label>证据来源<input aria-label="局部修复证据来源" value={source} onChange={e=>setSource(e.target.value)}/></label>
        <div className="local-actions">
          <button className="secondary compact" disabled={pending} onClick={()=>void preview('preview')}>校验并预览局部修改</button>
          <button className="secondary compact" disabled={pending||!source.trim()} onClick={()=>void preview('draft')}>保存修复草稿</button>
          <button className="primary compact" disabled={pending||stale||!result.ready||!source.trim()} onClick={()=>void preview('publish')}>保存完整通道版本</button>
        </div>
      </div>}
    </>}
    {status&&<p role="status">{status}</p>}
  </section>
}

function displayJoin(value?:Join) { return !value?'通道边界':['ok','bound'].includes(value.status)?'已接通':value.status==='failed'?'未接通':'待核实' }

function NodeField({label,station,snapshot,value,change}:{label:string;station:string|null;snapshot:string;value:string;change:(id:string)=>void}){
  const [options,setOptions]=useState<ControlPoint[]>()
  return <div className="local-node">
    <label>{label}<input value={value} onChange={e=>change(e.target.value)} placeholder="稳定轨道节点 ID"/></label>
    {station&&<button className="secondary compact" onClick={()=>void opsApi.corridorQuery<ControlPoint[]>(snapshot,'controls',{id:station})
      .then(x=>setOptions(x.filter(c=>c.evidence!=='nearby_track_reference'))).catch(()=>setOptions([]))}>读取已关联端点</button>}
    {options&&<select aria-label={label+'候选'} value={options.some(c=>c.id===value)?value:''} onChange={e=>change(e.target.value)}>
      <option value="">{options.length?'选择有来源的端点':'无来源端点'}</option>
      {options.map(c=><option key={c.id} value={c.id}>{c.name} · {idPart(c.id)}</option>)}
    </select>}
  </div>
}
