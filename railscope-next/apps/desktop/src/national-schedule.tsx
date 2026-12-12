import {useEffect,useMemo,useRef,useState} from 'react'
import {CalendarDays,ChevronLeft,ChevronRight,Clock3,Crosshair,Download,Pause,Play,Search,TrainFront,X} from 'lucide-react'
import type {MapController} from './map'
import {externalUrl,research,type PlanDetail,type PlanIndex,type PlanPage,type PlanRun,type PlanStop} from './research-data'
import {downloadFile} from './presentation'

const reason:Record<string,string>={
  source_time_conflict:'源时刻顺序冲突',no_timetable:'仅有公告或观测',incomplete_topology:'存在未贯通的参考区段',
  station_track_discontinuity:'站内股道接续需要核对',
}
const fmt=(value:number|null|undefined)=>{
  if(value==null)return '—'
  const hour=Math.floor(value/3600),minute=Math.floor(value/60)%60
  return String(hour).padStart(2,'0')+':'+String(minute).padStart(2,'0')
}
const timed=(s:PlanStop)=>s.departure??s.arrival
const stationPoint=(s:PlanStop):[number,number]|undefined=>s.x!=null&&s.y!=null?[s.x,s.y]:undefined
const clockLimit=72*3600

function RunningChart({run,time,seek}:{run:PlanDetail;time:number;seek:(value:number)=>void}){
  const width=344,left=52,right=330,top=16,step=17
  const board=run.stops.filter(stop=>timed(stop)!=null)
  const bottom=top+step*Math.max(1,board.length-1)
  const from=Math.max(0,Math.floor(((run.departure??0)-900)/3600)*3600)
  const to=Math.max(from+3600,Math.ceil(((run.arrival??from)+900)/3600)*3600)
  const x=(s:number)=>left+(right-left)*(s-from)/(to-from)
  const positions=new Map(board.map((stop,index)=>[stop.station_id,top+step*index]))
  function path(stops:PlanStop[]){
    return stops.flatMap(stop=>{
      const y=positions.get(stop.station_id)
      if(y===undefined)return []
      const values=[stop.arrival,stop.departure].filter((value,i,all):value is number=>value!=null&&all.indexOf(value)===i)
      return values.map(t=>x(t)+','+y)
    }).join(' ')
  }
  const clip='plan-chart-'+run.id.replace(/[^0-9a-z]/ig,'-')
  return <div className="national-chart"><svg viewBox={`0 0 ${width} ${bottom+24}`} role="img" aria-label="车次时距图"
    onClick={event=>{
      const box=event.currentTarget.getBoundingClientRect()
      const ratio=((event.clientX-box.left)/box.width*width-left)/(right-left)
      if(ratio>=0&&ratio<=1)seek(Math.round(from+ratio*(to-from)))
    }}>
    <defs><clipPath id={clip}><rect x={left} y={0} width={right-left} height={bottom+3}/></clipPath></defs>
    {board.map((stop,i)=><g key={stop.seq}>
      <text x={left-4} y={top+i*step+3} textAnchor="end">{stop.name}</text>
      <line x1={left} x2={right} y1={top+i*step} y2={top+i*step}/>
    </g>)}
    {[0,1,2,3].map(i=>{
      const at=from+(to-from)*i/3
      return <g key={i}><line x1={x(at)} x2={x(at)} y1={top} y2={bottom}/>
        <text x={x(at)} y={bottom+15} textAnchor="middle">{fmt(at)}</text></g>
    })}
    <g clipPath={`url(#${clip})`}>
      {run.parallel?.map(other=><polyline points={path(other.stops)} className="parallel" key={other.id}><title>{other.code}</title></polyline>)}
      <polyline points={path(run.stops)} className="selected"/>
      {time>=from&&time<=to&&<line x1={x(time)} x2={x(time)} y1={top} y2={bottom} className="now"/>}
    </g>
  </svg></div>
}

export function NationalSchedule({map,selection,select,locateStation,close}:{map:MapController|undefined;
  selection:string;select:(id:string)=>void;locateStation:(point:[number,number])=>void;close:()=>void}){
  const [index,setIndex]=useState<PlanIndex|null>()
  const [day,setDay]=useState('')
  const [query,setQuery]=useState('')
  const [category,setCategory]=useState('')
  const [offset,setOffset]=useState(0)
  const [page,setPage]=useState<PlanPage|null>()
  const [detail,setDetail]=useState<PlanDetail|null>()
  const [view,setView]=useState<'stops'|'chart'>('stops')
  const [error,setError]=useState('')
  const [time,setTime]=useState(28800)
  const [playing,setPlaying]=useState(false)
  const [rate,setRate]=useState(30)
  const [markers,setMarkers]=useState(0)
  const [showTrains,setShowTrains]=useState(true)
  const current=useRef(time)
  current.current=time
  useEffect(()=>{
    let active=true
    void research.status().then(value=>{
      if(!active)return
      setIndex(value)
      setDay(value?.days.find(item=>item.day==='2026-12-03')?.day??value?.days.at(-1)?.day??'')
    }).catch(cause=>{if(active){setIndex(null);setError(String(cause))}})
    return ()=>{active=false}
  },[])
  useEffect(()=>{
    if(!day)return
    let active=true
    const timer=window.setTimeout(()=>void research.runs(day,query.trim(),category,offset).then(value=>{if(active)setPage(value)})
      .catch(cause=>{if(active)setError(String(cause))}),160)
    return ()=>{active=false;window.clearTimeout(timer)}
  },[day,query,category,offset])
  useEffect(()=>{
    let active=true
    setDetail(undefined)
    if(selection)void research.run(selection).then(value=>{if(active)setDetail(value)})
      .catch(cause=>{if(active)setError(String(cause))})
    return ()=>{active=false}
  },[selection])
  useEffect(()=>{
    if(!playing)return
    const advance=window.setInterval(()=>{
      if(current.current>=clockLimit){setPlaying(false);return}
      setTime(old=>Math.min(clockLimit,old+Math.max(1,Math.round(rate/3))))
    },333)
    return ()=>clearInterval(advance)
  },[playing,rate])
  useEffect(()=>{
    if(!map)return
    map.setNationalRoute(detail?.geometry??null)
    return ()=>map.setNationalRoute(null)
  },[map,detail])
  useEffect(()=>{
    if(!map||!day)return
    let active=true
    let timer:number
    async function refresh(){
      try{
        const points=showTrains?await research.frame(day,current.current):[]
        if(!active)return
        map?.setNationalTrains(points??[],selection)
        setMarkers(points?.length??0)
      }catch(cause){if(active)setError(String(cause))}
      if(active)timer=window.setTimeout(refresh,510)
    }
    void refresh()
    return ()=>{active=false;window.clearTimeout(timer);map.setNationalTrains([])}
  },[map,day,selection,showTrains])
  const date=index?.days.find(value=>value.day===day)
  const routeBounds=useMemo(()=>{
    if(detail?.geometry?.type!=='MultiLineString')return
    const out:[number,number,number,number]=[Infinity,Infinity,-Infinity,-Infinity]
    for(const path of detail.geometry.coordinates)for(const [x,y] of path){
      out[0]=Math.min(out[0],x);out[1]=Math.min(out[1],y);out[2]=Math.max(out[2],x);out[3]=Math.max(out[3],y)
    }
    return Number.isFinite(out[0])?out:undefined
  },[detail])

  function pick(run:PlanRun){
    select(run.id)
    setView('stops')
  }
  function seekRun(value:number){
    if(detail&&detail.day!==day)setDay(detail.day)
    setTime(Math.min(clockLimit,value))
  }
  const chartTime=detail?time+(Date.parse(day)-Date.parse(detail.day))/1000:time
  function exportStops(){
    if(!detail)return
    const fields=(values:unknown[])=>values.map(value=>'"'+String(value??'').replaceAll('"','""')+'"').join(',')
    const content=['运营日,车次,站序,车站,到达,出发,依据',...detail.stops.map(s=>fields(
      [detail.day,s.code,s.seq+1,s.name,fmt(s.arrival),fmt(s.departure),detail.source?.label]))].join('\r\n')
    downloadFile(new Blob(['\ufeff',content],{type:'text/csv;charset=utf-8'}),detail.day+'-'+detail.code,'csv')
  }
  return <section className="atlas-card national-schedule" aria-label="全国国铁时刻表">
    <header className="atlas-panel-heading"><span className="atlas-panel-icon"><TrainFront size={20}/></span>
      <div><h2>全国国铁时刻表</h2><small>归档计划 · 北京时间</small></div>
      <button className="icon framed" aria-label="关闭全国时刻表" onClick={close}><X size={17}/></button></header>
    {index===undefined?<p className="atlas-empty">正在读取时刻索引…</p>:!index?<p className="atlas-empty">当前安装缺少已编译资料。</p>:<>
      <div className="national-plan-clock">
        <div className="national-clock-top">
          <button className="icon framed" aria-label={playing?'暂停全国计划':'播放全国计划'} onClick={()=>{
            if(!playing&&time>=clockLimit)setTime(0)
            setPlaying(!playing)
          }}>
            {playing?<Pause size={15}/>:<Play size={15}/>}</button>
          <strong aria-label="全国仿真时刻">{fmt(time)}</strong>
          <label><input type="checkbox" checked={showTrains} onChange={e=>setShowTrains(e.target.checked)}/>地图列车</label>
          <select aria-label="全国仿真倍率" value={rate} onChange={e=>setRate(Number(e.target.value))}>
            {[3,15,30,60,180].map(n=><option key={n} value={n}>{n}×</option>)}
          </select>
        </div>
        <input type="range" aria-label="全国运营时间轴" min={0} max={clockLimit} value={time} onChange={e=>setTime(e.target.valueAsNumber)}/>
        <div className="atlas-metrics"><span><b>{date?.runs.toLocaleString()}</b> 计划车次</span>
          <span><b>{date?.bound.toLocaleString()}</b> 参考径路</span><span><b>{markers.toLocaleString()}</b> 在图列车</span></div>
      </div>
      {selection?<div className="national-run">
        <div className="atlas-detail-heading">
          <button className="icon framed" aria-label="返回车次列表" onClick={()=>select('')}><ChevronLeft size={16}/></button>
          <div><strong>{detail?.code??'正在读取…'}</strong>{detail&&<small>{detail.origin} → {detail.destination}</small>}</div>
          {routeBounds&&<button className="secondary compact" onClick={()=>map?.fit(routeBounds,13)}><Crosshair size={14}/>径路</button>}
          {detail&&<button className="icon framed" aria-label="导出该车次时刻" onClick={exportStops}><Download size={14}/></button>}
        </div>
        {detail&&<>
          <div className="atlas-run-meta"><span>{detail.day}</span><span>{detail.category||'资料记录'}</span>
            <span>{detail.corridor?`自动参考 · ${((detail.meters??0)/1000).toFixed(0)} km`:reason[detail.reason]||'径路未绑定'}</span>
            {detail.aliases&&<span>{detail.aliases}</span>}</div>
          {detail.stops.length>0?<><nav className="atlas-segmented">
            <button aria-pressed={view==='stops'} onClick={()=>setView('stops')}>逐站时刻</button>
            <button aria-pressed={view==='chart'} onClick={()=>setView('chart')}>运行图{detail.parallel?.length? ` · ${detail.parallel.length+1} 趟`:''}</button>
            <button className="atlas-seek" onClick={()=>{seekRun(detail.departure??0);if(routeBounds)map?.fit(routeBounds,13)}}><Clock3 size={14}/>跳到始发</button>
          </nav>
          <div className="atlas-data-scroll">{view==='chart'?<RunningChart run={detail} time={chartTime} seek={seekRun}/>:
            <table className="national-stops"><thead><tr><th>车站</th><th>到达</th><th>出发</th><th>车次</th></tr></thead>
              <tbody>{detail.stops.map(stop=>{
                const point=stationPoint(stop)
                return <tr key={stop.seq}>
                  <td><button className="station-link" disabled={!point} onClick={()=>{if(point)locateStation(point)}}>{stop.name}</button></td>
                  <td>{fmt(stop.seq===0?null:stop.arrival)}</td><td>{fmt(stop.seq===detail.stops.length-1?null:stop.departure)}</td>
                  <td>{stop.code}</td></tr>
              })}</tbody></table>}</div></>:<p className="atlas-empty">本条资料无可展示的逐站时刻。</p>}
          {detail.source&&<small className="atlas-provenance">{externalUrl(detail.source.url)?
            <a href={externalUrl(detail.source.url)} target="_blank" rel="noreferrer">{detail.source.label}</a>:detail.source.label}
            {detail.source.version&&` · ${detail.source.version}`}</small>}
        </>}
      </div>:<>
        <div className="national-filters">
          <label><CalendarDays size={14}/><select aria-label="国铁运营日" value={day} onChange={e=>{setDay(e.target.value);setOffset(0);setPlaying(false)}}>
            {index.days.map(item=><option key={item.day}>{item.day}</option>)}</select></label>
          <select aria-label="国铁列车类别" value={category} onChange={e=>{setCategory(e.target.value);setOffset(0)}}>
            <option value="">全部列车</option>{index.categories.map(key=><option key={key}>{key}</option>)}</select>
          <label className="national-search"><Search size={15}/><input aria-label="搜索全国车次" placeholder="车次 / 经停站"
            value={query} onChange={e=>{setQuery(e.target.value);setOffset(0)}}/></label>
        </div>
        <div className="atlas-data-scroll national-results">
          {page?.items.map(run=><button className="national-run-row" key={run.id} onClick={()=>pick(run)}>
            <span><strong>{run.code||'资料记录'}</strong><small>{fmt(run.departure)}</small></span>
            <span><b>{run.origin||'—'} → {run.destination||'—'}</b><small>{run.corridor?'自动参考径路':reason[run.reason]||'资料记录'}</small></span>
            <ChevronRight size={14}/></button>)}
          {page&&!page.items.length&&<p className="atlas-empty">没有匹配的车次。</p>}
        </div>
        <footer className="atlas-pagination">
          <span>{page? `共 ${page.total.toLocaleString()} 条 · 第 ${offset/80+1} 页`:'正在查询…'}</span>
          <button className="icon framed" aria-label="上一页车次" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-80))}><ChevronLeft size={15}/></button>
          <button className="icon framed" aria-label="下一页车次" disabled={page?.next==null} onClick={()=>setOffset(page!.next!)}><ChevronRight size={15}/></button>
        </footer>
      </>}
    </>}
    {error&&<small role="alert" className="error-text">{error}</small>}
  </section>
}
