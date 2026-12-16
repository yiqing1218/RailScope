import {useEffect,useId,useState} from 'react'
import {ArrowLeftRight,ChevronLeft,ChevronRight,Search} from 'lucide-react'
import {research,type ScheduleStation,type SectionRun} from './research-data'

export type SectionEndpoints={from:ScheduleStation|null;to:ScheduleStation|null}
export const emptySection:SectionEndpoints={from:null,to:null}

export function formatPlanTime(value:number|null|undefined){
  if(value==null)return '—'
  const hour=Math.floor(value/3600),minute=Math.floor(value/60)%60
  return (hour>=24?`+${Math.floor(hour/24)}日 `:'')+
    String(hour%24).padStart(2,'0')+':'+String(minute).padStart(2,'0')
}

function StationField({label,station,onSelect}:{label:string;station:ScheduleStation|null;onSelect:(station:ScheduleStation|null)=>void}){
  const [query,setQuery]=useState('')
  const [matches,setMatches]=useState<ScheduleStation[]>()
  const [failed,setFailed]=useState(false)
  const id=useId()
  useEffect(()=>{
    if(station||!query.trim())return
    let current=true
    const timer=window.setTimeout(()=>void research.scheduleStations(query)
      .then(items=>{if(current)setMatches(items)})
      .catch(()=>{if(current)setFailed(true)}),180)
    return ()=>{current=false;window.clearTimeout(timer)}
  },[station,query])
  return <div className="section-station-field">
    <label htmlFor={station?undefined:id}>{label}</label>
    {station?<button className="section-station-value" title={station.id} onClick={()=>{
      setQuery('');setMatches(undefined);setFailed(false);onSelect(null)
    }}><b>{station.name}</b><span>更换</span></button>:<>
      <div className="national-search"><Search size={14}/><input id={id} value={query} placeholder="输入国铁站名"
        onChange={event=>{setQuery(event.target.value);setMatches(undefined);setFailed(false)}} onKeyDown={event=>{
          if(event.key==='Enter'&&matches?.length===1){onSelect(matches[0]);setQuery('')}
        }}/></div>
      {query.trim()&&<div className="section-station-results" aria-live="polite">
        {failed?'车站搜索暂不可用':!matches?'搜索中…':!matches.length?'没有匹配的国铁站':matches.map(item=>
          <button key={item.id} onClick={()=>{onSelect(item);setQuery('');setMatches(undefined)}} title={item.id}>
            {item.name}{matches.some(other=>other.id!==item.id&&other.name===item.name)&&<small>{item.id}</small>}
          </button>)}
      </div>}
    </>}
  </div>
}

const dayLimit=72*3600
const directionColor={forward:'var(--atlas-accent)',reverse:'var(--section-reverse)'}

export function NationalSectionChart({day,time,endpoints,setEndpoints,selection,openRun,seek,locate}:{
  day:string;time:number;endpoints:SectionEndpoints;setEndpoints:(section:SectionEndpoints)=>void
  selection:string;openRun:(id:string,departure:number)=>void;seek:(time:number)=>void
  locate:(points:ScheduleStation[])=>void
}){
  const {from,to}=endpoints
  const [windowAt,setWindowAt]=useState<number>()
  const [hours,setHours]=useState(3)
  const [direction,setDirection]=useState<'both'|'forward'|'reverse'>('both')
  const [result,setResult]=useState<{key:string;items:SectionRun[]}|{key:string;error:string}>()
  const clip=useId()
  const key=JSON.stringify([day,from?.id,to?.id])
  useEffect(()=>{
    setWindowAt(undefined)
    if(!day||!from||!to||from.id===to.id)return
    let current=true
    void research.sectionRuns(day,from.id,to.id).then(items=>{if(current)setResult({key,items})})
      .catch(cause=>{if(current)setResult({key,error:String(cause)})})
    return ()=>{current=false}
  },[key,day,from,to])
  const data=result?.key===key?result:undefined
  const items=data&&'items' in data?data.items:undefined
  const matching=items?.filter(run=>direction==='both'||run.forward===(direction==='forward'))??[]
  const first=matching[0]?.departure??0
  const windowSeconds=hours*3600
  const tickCount=hours===1?4:hours
  const start=windowAt??Math.min(dayLimit-windowSeconds,Math.floor(first/windowSeconds)*windowSeconds)
  const end=start+windowSeconds
  const visible=matching.filter(run=>run.departure<end&&run.arrival>=start)
  const x=(seconds:number)=>22+318*(seconds-start)/windowSeconds
  const chosen=visible.filter(run=>run.id===selection)
  const others=visible.filter(run=>run.id!==selection)
  const color=(run:SectionRun)=>run.id===selection?'var(--ink)':directionColor[run.forward?'forward':'reverse']
  return <div className="section-chart">
    <div className="section-station-picker">
      <StationField label="区间起点" station={from} onSelect={from=>setEndpoints({...endpoints,from})}/>
      <button className="icon framed" aria-label="交换区间两端" disabled={!from||!to}
        onClick={()=>setEndpoints({from:to,to:from})}><ArrowLeftRight size={15}/></button>
      <StationField label="区间终点" station={to} onSelect={to=>setEndpoints({...endpoints,to})}/>
    </div>
    {!from||!to?<p className="atlas-empty">选择两个国铁站，查看同一趟车在两端的计划到发。</p>:
      from.id===to.id?<p className="atlas-empty" role="status">请选择两个不同的车站。</p>:
      !day?<p className="atlas-empty">请选择有计划资料的运营日。</p>:
      data&&'error' in data?<p className="error-text" role="alert">区间查询失败。{data.error}</p>:
      !items?<p className="atlas-empty" role="status">正在查询区间车次…</p>:<>
        <div className="section-chart-toolbar">
          <div><b>{new Set(items.map(run=>run.id)).size} 趟</b><small>{day} · 计划到发</small></div>
          <select aria-label="区间运行方向" value={direction} onChange={event=>setDirection(event.target.value as typeof direction)}>
            <option value="both">双向</option><option value="forward">起点 → 终点</option><option value="reverse">终点 → 起点</option>
          </select>
          <button className="secondary compact" disabled={![from,to].some(station=>station.x!=null&&station.y!=null)}
            onClick={()=>locate([from,to])}>定位两端</button>
        </div>
        {matching.length>0?<>
          <div className="section-chart-window">
            <button className="icon framed" aria-label="上一个区间时段" disabled={!start}
              onClick={()=>setWindowAt(start-windowSeconds)}><ChevronLeft size={15}/></button>
            <span>{formatPlanTime(start)}–{formatPlanTime(end)}</span>
            <button className="icon framed" aria-label="下一个区间时段" disabled={end>=dayLimit}
              onClick={()=>setWindowAt(end)}><ChevronRight size={15}/></button>
            <select aria-label="区间图时间跨度" value={hours} onChange={event=>{setHours(Number(event.target.value));setWindowAt(undefined)}}>
              {[1,3,6].map(value=><option key={value} value={value}>{value} 小时</option>)}
            </select>
            <button className="secondary compact" onClick={()=>setWindowAt(Math.min(dayLimit-windowSeconds,Math.floor(time/windowSeconds)*windowSeconds))}>仿真时段</button>
          </div>
          <div className="section-chart-plot">
            <div><b>{from.name}</b><b>{to.name}</b></div>
            <svg viewBox="0 0 362 150" role="img" aria-label={`${from.name}与${to.name}计划运行图`}
              onClick={event=>{
                const box=event.currentTarget.getBoundingClientRect()
                const ratio=((event.clientX-box.left)/box.width*362-22)/318
                if(ratio>=0&&ratio<=1)seek(Math.round(start+ratio*windowSeconds))
              }}>
              <defs><clipPath id={clip}><rect x={22} y={4} width={318} height={119}/></clipPath></defs>
              {Array.from({length:tickCount+1},(_,i)=>{
                const at=start+i*windowSeconds/tickCount
                return <g key={i}><line x1={x(at)} x2={x(at)} y1="6" y2="119"/>
                  <text x={x(at)} y="140" textAnchor="middle">{formatPlanTime(at).split(' ').at(-1)}</text></g>
              })}
              <line x1="22" x2="340" y1="6" y2="6"/><line x1="22" x2="340" y1="119" y2="119"/>
              <g clipPath={`url(#${clip})`}>
                {[...others,...chosen].map(run=>{
                  const d=`M ${x(run.departure)} ${run.forward?6:119} L ${x(run.arrival)} ${run.forward?119:6}`
                  return <g key={`${run.id}:${run.seq}`} className="section-chart-trace" data-selected={run.id===selection}
                    onClick={event=>{event.stopPropagation();openRun(run.id,run.departure)}}>
                    <path d={d} stroke={color(run)}/><path d={d} stroke="transparent" strokeWidth="10"/>
                    <title>{run.code} · {formatPlanTime(run.departure)} → {formatPlanTime(run.arrival)}</title>
                  </g>
                })}
                {time>=start&&time<=end&&<line className="section-clock-line" x1={x(time)} x2={x(time)} y1="6" y2="119"/>}
              </g>
            </svg>
          </div>
          <div className="section-legend">
            <span><i style={{background:directionColor.forward}}/>起点 → 终点</span>
            <span><i style={{background:directionColor.reverse}}/>终点 → 起点</span>
          </div>
          {visible.length?<div className="section-run-list">
            {visible.map(run=><button key={`${run.id}:${run.seq}`} className="section-run-row"
              aria-current={selection===run.id?'true':undefined} onClick={()=>openRun(run.id,run.departure)}>
              <strong style={{color:color(run)}}>{run.code}</strong><span>{run.forward?'→':'←'}</span>
              <span>{formatPlanTime(run.departure)}–{formatPlanTime(run.arrival)}</span>
            </button>)}
          </div>:<p className="atlas-empty">这个时段暂无匹配的计划车次。</p>}
        </>:<p className="atlas-empty">所选方向暂无具备两端到发时刻的车次。</p>}
        <p className="section-chart-note">纳入有两端计划时刻的车次。线条连接到发时刻，实际经由请查看车次通道。</p>
      </>}
  </div>
}
