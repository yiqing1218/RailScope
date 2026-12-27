import {useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {CalendarDays,ChevronLeft,ChevronRight,ClipboardList,Clock3,Crosshair,Download,Pause,Play,Search,TrainFront,X} from 'lucide-react'
import type {MapController} from './map'
import {families,trainColor} from './train-color'
import {type PlanMarker,externalUrl,research,type PlanDetail,type PlanIndex,type PlanPage,type PlanRun,type PlanStop} from './research-data'
import type {Summary} from './api'
import {NationalCorridorApply} from './national-corridor-apply'
import {StationBoardEvidence} from './station-board-evidence'
import {SharedRouteTable} from './shared-route-table'
import {requestMapCorridorPick,type MapLineCandidate,type MapLinePick} from './map-corridor-pick'
import {corridorKey} from './operations-api'
import {downloadFile} from './presentation'
import {emptySection,formatPlanTime as fmt,NationalSectionChart,type SectionEndpoints} from './national-section-chart'
import {NationalRepair,type RepairLine} from './national-repair'
import {LocalCorridorRepair} from './corridor-local'
import type {ScheduleStation} from './research-data'

const reason:Record<string,string>={
  source_time_conflict:'源时刻顺序冲突',no_timetable:'仅有公告或观测',incomplete_topology:'存在未贯通的参考区段',
  station_track_discontinuity:'站内股道接续需要核对',unresolved_track_turn:'道岔转向待核',
}
const timed=(s:PlanStop)=>s.departure??s.arrival
const stationPoint=(s:PlanStop):[number,number]|undefined=>s.x!=null&&s.y!=null?[s.x,s.y]:undefined
const clockLimit=72*3600-1
const noMarkers:PlanMarker[]=[]

function RunningChart({run,time,seek}:{run:PlanDetail;time:number;seek:(value:number)=>void}){
  const width=344,left=52,right=330,top=16,step=17
  const board=run.stops.filter(stop=>timed(stop)!=null)
  const bottom=top+step*Math.max(1,board.length-1)
  const from=Math.max(0,Math.floor(((run.departure??0)-900)/3600)*3600)
  const to=Math.max(from+3600,Math.ceil(((run.arrival??from)+900)/3600)*3600)
  const x=(s:number)=>left+(right-left)*(s-from)/(to-from)
  const positions=new Map(board.map((stop,index)=>[stop.station_id,top+step*index]))
  function path(stops:PlanStop[],self=false){
    return stops.flatMap((stop,index)=>{
      const y=self?top+step*index:positions.get(stop.station_id)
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
      {run.parallel?.map(other=><polyline points={path(other.stops)} style={{stroke:trainColor(other.code)}} className="parallel" key={other.id}><title>{other.code}</title></polyline>)}
      <polyline points={path(board,true)} style={{stroke:trainColor(run.code)}} className="selected"/>
      {time>=from&&time<=to&&<line x1={x(time)} x2={x(time)} y1={top} y2={bottom} className="now"/>}
    </g>
  </svg></div>
}

export function NationalSchedule({map,selection,select,locateStation,close,editCorridor,snapshot,initialCorridor,rightDock,revealRight,repairEntry,localLine,selectedRepairTrack,mapLineCandidate}:{mapLineCandidate?:MapLineCandidate;rightDock:HTMLDivElement|null;revealRight:()=>void;repairEntry?:{line?:RepairLine;seq:number};localLine?:(RepairLine&{seq:number});selectedRepairTrack?:string;snapshot:string;initialCorridor:string;map:MapController|undefined;
  selection:string;select:(id:string)=>void;locateStation:(point:[number,number])=>void;close:()=>void;editCorridor:(a:Summary,b:Summary,whole:boolean)=>void}){
  const [index,setIndex]=useState<PlanIndex|null>()
  const [day,setDay]=useState('')
  const [query,setQuery]=useState('')
  const [category,setCategory]=useState('')
  const [offset,setOffset]=useState(0)
  const [page,setPage]=useState<PlanPage|null>()
  const [detail,setDetail]=useState<PlanDetail|null>()
  const [revision,refreshRevision]=useState(0)
  const refreshRoute=()=>refreshRevision(old=>old+1)
  const previewCorridor=useCallback((shape:import('geojson').Geometry|null)=>{
    map?.setExact(shape)
  },[map])
  const previewJunction=useCallback((shape:import('geojson').Geometry|null)=>{
    map?.setExact(shape)
    if(!map||shape?.type!=='MultiLineString')return
    const points=shape.coordinates.flat()
    if(!points.length)return
    const bounds=points.reduce<[number,number,number,number]>((b,[x,y])=>[
      Math.min(b[0],x),Math.min(b[1],y),Math.max(b[2],x),Math.max(b[3],y)
    ],[Infinity,Infinity,-Infinity,-Infinity])
    setFollow(false);map.fit(bounds,15)
  },[map])
  const previewReference=useCallback((features:import('geojson').FeatureCollection|null,fit=false)=>{
    map?.setSeamPreview(features)
    if(!fit||!map)return
    const bounds:[number,number,number,number]=[Infinity,Infinity,-Infinity,-Infinity]
    for(const f of features?.features??[]){
      if(f.geometry.type!=='MultiLineString')continue
      for(const line of f.geometry.coordinates)for(const [x,y] of line){
        bounds[0]=Math.min(bounds[0],x);bounds[1]=Math.min(bounds[1],y)
        bounds[2]=Math.max(bounds[2],x);bounds[3]=Math.max(bounds[3],y)
      }
    }
    if(bounds.every(Number.isFinite)){setFollow(false);map.fit(bounds,13)}
  },[map])
  const [localFocus,setLocalFocus]=useState<{run:string;index:number;join?:boolean}>()
  const [localApply,setLocalApply]=useState<{run:string;key:string}>()
  const [mapLineSelection,setMapLineSelection]=useState<{run:string;day:string;snapshot:string;pick:MapLinePick}>()
  const mapLineNonce=useRef(0)
  const [view,setView]=useState<'stops'|'chart'|'corridor'>(initialCorridor?'corridor':'stops')
  useEffect(()=>{setMapLineSelection(undefined)},[snapshot,selection,day,view])
  const [chartView,setChartView]=useState<'train'|'section'>('section')
  const [section,setSection]=useState<SectionEndpoints>(emptySection)
  const [error,setError]=useState('')
  const [time,setTime]=useState(28800)
  const [playing,setPlaying]=useState(false)
  const [rate,setRate]=useState(1)
  const [jumpTime,setJumpTime]=useState('08:00:00')
  const [jumpDay,setJumpDay]=useState(0)
  const [showJump,setShowJump]=useState(false)
  const [frame,setFrame]=useState<{day:string;time:number;markers:PlanMarker[]}>()
  const [moving,setMoving]=useState(false)
  const [filter,setFilter]=useState('')
  const [limit,setLimit]=useState(80)
  const [follow,setFollow]=useState(false)
  const [showTrains,setShowTrains]=useState(true)
  const current=useRef(time)
  const frameTime=useRef(time)
  frameTime.current=time
  current.current=time
  useEffect(()=>{
    let active=true
    void research.status().then(value=>{
      if(!active)return
      setIndex(value)
      const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
      if(!selection)setDay(value?.days.find(date=>date.day===today)?.day??
        value?.days.filter(date=>date.day<=today).at(-1)?.day??value?.days[0]?.day??today)
    }).catch(cause=>{if(active){setIndex(null);setError(String(cause))}})
    return ()=>{active=false}
  },[])
  const date=index?.days.find(value=>value.day===day)
  useEffect(()=>{
    if(!day||!date){setPage(null);return}
    let active=true
    const timer=window.setTimeout(()=>void research.runs(day,query.trim(),category,offset).then(value=>{if(active)setPage(value)})
      .catch(cause=>{if(active)setError(String(cause))}),160)
    return ()=>{active=false;window.clearTimeout(timer)}
  },[day,date,query,category,offset])
  useEffect(()=>{
    let active=true
    setDetail(current=>current?.id===selection?current:undefined)
    if(selection)void research.run(selection).then(value=>{if(active){setDetail(value);if(value?.day)setDay(value.day)}})
      .catch(cause=>{if(active)setError(String(cause))})
    return ()=>{active=false}
  },[selection,revision])
  useEffect(()=>{
    setFollow(false)
  },[selection])
  useEffect(()=>{
    if(!playing)return
    const start=performance.now(), at=current.current
    const advance=window.setInterval(()=>{
      const next=Math.min(clockLimit,at+Math.floor((performance.now()-start)*rate/1000))
      if(next!==current.current)setTime(next)
      if(next>=clockLimit)setPlaying(false)
    },200)
    return ()=>clearInterval(advance)
  },[playing,rate])
  useEffect(()=>{
    if(!map)return
    const stops=detail?.stops.flatMap(stop=>{
      const point=stationPoint(stop)
      return point&&stop.rail_id?[{point,name:stop.name}]:[]
    })??[]
    map.setNationalRoute(detail?.geometry??null,detail?.code,stops)
    return ()=>map.setNationalRoute(null)
  },[map,detail])
  useEffect(()=>{
    if(!day||!date||!showTrains){setFrame(undefined);return}
    let active=true,working=false,requested=-1
    async function update(){
      if(!active||working||requested===frameTime.current)return
      working=true
      requested=frameTime.current
      try{
        const points=await research.frame(day,requested)
        if(active)setFrame({day,time:requested,markers:points??noMarkers})
      }catch(cause){
        if(active){setFrame(undefined);setError(String(cause))}
      }finally{working=false}
    }
    void update()
    const timer=window.setInterval(()=>void update(),160)
    return ()=>{active=false;window.clearInterval(timer)}
  },[day,date,showTrains,revision])
  const sameDay=frame?.day===day
  const frameCurrent=sameDay&&frame?.time===time
  const markers=sameDay?frame?.markers??noMarkers:noMarkers
  const showSelectedMarker=frameCurrent||playing
  useEffect(()=>()=>map?.setNationalTrains([]),[map])
  useEffect(()=>{
    map?.setNationalTrains(showSelectedMarker?markers:markers.filter(m=>m.id!==selection),selection)
  },[map,markers,selection,showSelectedMarker])
  const train=showSelectedMarker?markers.find(m=>m.id===selection):undefined
  useEffect(()=>{
    if(follow&&train&&map)map.focusTrain(train.point,true)
  },[map,train,follow])
  useEffect(()=>{
    if(follow)return ()=>map?.stopFollowing()
  },[map,follow])
  const visible=useMemo(()=>moving?markers.filter(marker=>marker.label.toUpperCase().includes(filter.trim().toUpperCase())):[],[moving,markers,filter])
  const routeBounds=useMemo(()=>{
    if(detail?.geometry?.type!=='MultiLineString')return
    const out:[number,number,number,number]=[Infinity,Infinity,-Infinity,-Infinity]
    for(const path of detail.geometry.coordinates)for(const [x,y] of path){
      out[0]=Math.min(out[0],x);out[1]=Math.min(out[1],y);out[2]=Math.max(out[2],x);out[3]=Math.max(out[3],y)
    }
    return Number.isFinite(out[0])?out:undefined
  },[detail])

  function changeDay(value:string){
    if(value===day)return
    setDay(value);select('');setOffset(0);setPlaying(false);setFrame(undefined);setPage(undefined);setError('')
  }
  function pick(run:PlanRun){
    revealRight()
    select(run.id)
    if(run.departure!=null&&(time<run.departure||time>=(run.arrival??clockLimit)))seek(run.departure)
    setView('stops')
  }
  function pickSectionRun(id:string,departure:number){
    select(id)
    seek(departure)
  }
  function locateEndpoints(stations:ScheduleStation[]){
    const points=stations.flatMap(({x,y})=>x!=null&&y!=null?[[x,y]]:[])
    if(!points.length)return
    setFollow(false)
    const x=points.map(point=>point[0]),y=points.map(point=>point[1])
    map?.fit([Math.min(...x),Math.min(...y),Math.max(...x),Math.max(...y)],13)
  }
  function openSection(stops:PlanStop[]){
    const [first,last]=[stops[0],stops.at(-1)]
    if(first&&last&&first.station_id!==last.station_id){
      const station=(s:PlanStop)=>({id:s.station_id,name:s.name,x:s.rail_id?s.x:null,y:s.rail_id?s.y:null})
      setSection({from:station(first),to:station(last)})
    }
    setChartView('section')
    setView('chart')
    revealRight()
  }
  const [showIssues,setShowIssues]=useState(false)
  useEffect(()=>{if(repairEntry){setShowIssues(true);setView('corridor')}},[repairEntry])
  useEffect(()=>{
    if(localLine){setLocalFocus(undefined);setView('corridor');revealRight()}
  },[localLine?.seq,localLine?.id])
  function showLocal(run:string,index?:number,join?:boolean){
    setLocalFocus(index===undefined?undefined:{run,index,join});select(run);setView('corridor');setShowIssues(false);setPlaying(false);revealRight()
  }
  useEffect(()=>{if(initialCorridor)setView('corridor')},[initialCorridor])
  function locateRun(){
    if(locating)return
    setFollow(false)
    if(train)map?.focusTrain(train.point,false)
    else if(routeBounds)map?.fit(routeBounds,11)
    else if(detail)locateEndpoints(detail.stops.map(s=>({id:s.station_id,name:s.name,x:s.rail_id?s.x:null,y:s.rail_id?s.y:null})))
  }
  function seekRun(value:number){
    if(detail&&detail.day!==day)setDay(detail.day)
    seek(value)
  }
  function seek(value:number){
    setPlaying(false)
    setTime(Math.min(clockLimit,Math.max(0,value)))
  }
  const chartTime=detail?time+(Date.parse(day)-Date.parse(detail.day))/1000:time
  const locating=showTrains&&!!detail?.corridor&&!!date&&!frameCurrent&&!playing&&!error
  const next=detail?.stops.find(stop=>(timed(stop)??-1)>=chartTime)
  const status=!detail||detail.departure==null?'无发车时刻':chartTime<detail.departure?'尚未发车':
    !next?'已到终点':next.arrival!=null&&chartTime>=next.arrival?'停靠 · '+next.name:'下一站 · '+next.name
  function cell(value:number|null|undefined){
    return value==null?'—':<button className="station-link" title="跳至该时刻" onClick={()=>{setPlaying(false);seekRun(value)}}>{fmt(value)}</button>
  }
  function exportStops(){
    if(!detail)return
    const fields=(values:unknown[])=>values.map(value=>'"'+String(value??'').replaceAll('"','""')+'"').join(',')
    const content=['运营日,来源车次,到达车次,发出车次,站序,车站,到达,出发,依据',...detail.stops.map(s=>fields(
      [detail.day,s.code,s.arrival_code??s.code,s.departure_code??s.code,s.seq+1,s.name,fmt(s.arrival),fmt(s.departure),detail.source?.label]))].join('\r\n')
    downloadFile(new Blob(['\ufeff',content],{type:'text/csv;charset=utf-8'}),detail.day+'-'+(detail.display_code??detail.code).replaceAll('/','-'),'csv')
  }
  function openRepair(){
    setShowIssues(true)
    setView('corridor')
    setPlaying(false)
    revealRight()
  }
  return <><section className="atlas-card national-schedule" aria-label="国铁运行目录与时间控制">
    <header className="atlas-panel-heading"><span className="atlas-panel-icon"><TrainFront size={20}/></span>
      <div><h2>国铁运行</h2><small>全国计划回放 · 北京时间</small></div>
      <button className="icon framed" aria-label="退出国铁运行" onClick={close}><X size={17}/></button></header>
    <button className="secondary national-repair-entry" aria-expanded={view==='corridor'&&showIssues} onClick={openRepair}>
      <ClipboardList size={17}/><span>查看通道问题</span><ChevronRight size={16}/>
    </button>
    {index===undefined?<p className="atlas-empty">正在读取时刻索引…</p>:!index?<p className="atlas-empty">当前安装缺少已编译资料。</p>:<>
      <div className="national-plan-clock">
        <div className="national-clock-top">
          <button className="icon framed" aria-label={playing?'暂停全国计划':'播放全国计划'} disabled={!date} onClick={()=>{
            if(!playing&&time>=clockLimit)setTime(0)
            setPlaying(!playing)
          }}>
            {playing?<Pause size={15}/>:<Play size={15}/>}</button>
          <strong aria-label="全国仿真时刻">{fmt(time)}<small>:{String(time%60).padStart(2,'0')}</small></strong>
          <select aria-label="全国仿真倍率" value={rate} onChange={e=>setRate(Number(e.target.value))}>
            {[1,2,3,5,10,15,30,60,180,360].map(n=><option key={n} value={n}>{n}×</option>)}
          </select>
        </div>
        <input type="range" aria-label="全国运营时间轴" min={0} max={clockLimit} value={time} onChange={e=>seek(e.target.valueAsNumber)}/>
        <div className="national-clock-ticks"><span>0时</span><span>次日</span><span>第三日</span><span>72时</span></div>
        <div className="national-clock-actions">
          <button className="secondary compact" onClick={()=>seek(time-900)}>−15 分</button>
          <button className="secondary compact" onClick={()=>seek(time+900)}>+15 分</button>
          <button className="secondary compact" aria-expanded={showJump} onClick={()=>{
            const seconds=time%86400
            setJumpTime([seconds/3600,seconds%3600/60,seconds%60].map(value=>String(Math.floor(value)).padStart(2,'0')).join(':'))
            setJumpDay(Math.floor(time/86400));setShowJump(!showJump)
          }}>跳到时刻</button>
        </div>
        {showJump&&<form className="national-clock-actions" onSubmit={e=>{
          e.preventDefault()
          const [h,m,s=0]=jumpTime.split(':').map(Number)
          if(jumpTime){seek(jumpDay*86400+h*3600+m*60+s);setShowJump(false)}
        }}>
          <select value={jumpDay} aria-label="跳转日期偏移" onChange={e=>setJumpDay(Number(e.target.value))}>
            <option value={0}>运营日</option><option value={1}>次日</option><option value={2}>第三日</option>
          </select>
          <input aria-label="跳转时刻" type="time" step={1} value={jumpTime} required onChange={e=>setJumpTime(e.target.value)}/>
          <button className="primary compact" type="submit">确定</button>
        </form>}
        <div className="national-clock-actions national-date">
          <label><CalendarDays size={14}/><select aria-label="国铁运营日" value={date?.day??''} onChange={e=>changeDay(e.target.value)}>
            <option value="" disabled>运营日</option>
            {index.days.map(item=><option key={item.day}>{item.day}</option>)}</select></label>
          <label><input type="checkbox" checked={showTrains} onChange={e=>setShowTrains(e.target.checked)}/>地图列车</label>
        </div>
        {day&&!date&&<p className="atlas-empty">此日暂无计划资料。</p>}
        <div className="atlas-metrics"><span><b>{date?.runs.toLocaleString()}</b> 计划车次</span>
          <span><b>{date?.bound.toLocaleString()}</b> 参考径路</span><span><b>{markers.length.toLocaleString()}</b> 在图列车</span></div>
        {!!date?.runs&&<details className="train-coverage">
          <summary>径路覆盖 · {Math.round(date.bound/date.runs*100)}%</summary>
          <progress aria-label="完整参考径路覆盖率" max={date.runs} value={date.bound}/>
          <ul>{index?.gaps?.filter(item=>item.day===date.day).map(item=><li key={item.reason}>
            <span>{reason[item.reason]||'径路未绑定'}</span><b>{item.count.toLocaleString()}</b>
          </li>)}</ul>
          <small>只有匹配到完整参考径路的车次参加轨道回放。其余车次可查看时刻。</small>
        </details>}
      </div>
      <div className="train-key">{Object.entries(families).map(([key,hue])=>
        <span key={key}><i style={{background:`hsl(${hue},78%,42%)`}}/>{key}</span>)}<span><i style={{background:trainColor('0')}}/>其他</span></div>
        <nav className="atlas-segmented train-tabs">
          <button aria-pressed={!moving} onClick={()=>setMoving(false)}>车次查询</button>
          <button aria-pressed={moving} onClick={()=>{setMoving(true);setShowTrains(true)}}>在图列车 · {markers.length}</button>
        </nav>
        {moving?<>
          <label className="national-search"><Search size={15}/><input placeholder="筛选在图车次" value={filter} onChange={e=>{setFilter(e.target.value);setLimit(80)}}/></label>
          <div className="atlas-data-scroll national-results">
            {visible.slice(0,limit).map(m=><button className="national-run-row" key={m.id} disabled={!frameCurrent&&!playing}
              aria-current={selection===m.id?'true':undefined} onClick={()=>{
              revealRight();select(m.id);setView('stops');map?.focusTrain(m.point,false)
            }}><strong style={{color:trainColor(m.label)}}>{m.label}</strong><span>定位并查看时刻</span><ChevronRight size={14}/></button>)}
            {!visible.length&&<p className="atlas-empty">{showTrains?'该时刻没有匹配的在图车次':'请开启地图列车'}</p>}
            {visible.length>limit&&<button className="secondary compact" onClick={()=>setLimit(limit+80)}>再显示 80 趟</button>}
          </div>
        </>:<>
        <div className="national-filters">
          <select aria-label="国铁列车类别" value={category} onChange={e=>{setCategory(e.target.value);setOffset(0)}}>
            <option value="">全部列车</option>{index.categories.map(key=><option key={key}>{key}</option>)}</select>
          <label className="national-search"><Search size={15}/><input aria-label="搜索全国车次" placeholder="车次 / 经停站"
            value={query} onChange={e=>{setQuery(e.target.value);setOffset(0)}}/></label>
        </div>
        <div className="atlas-data-scroll national-results">
          {page?.items.map(run=><button className="national-run-row" key={run.id} aria-current={selection===run.id?'true':undefined} onClick={()=>pick(run)}>
            <span><strong style={{color:trainColor(run.code)}}>{(run.display_code??run.code)||'资料记录'}</strong><small>{fmt(run.departure)}</small></span>
            <span><b>{run.origin||'—'} → {run.destination||'—'}</b><small>{run.corridor?'自动参考径路':reason[run.reason]||'资料记录'}</small></span>
            <ChevronRight size={14}/></button>)}
          {page&&!page.items.length&&<p className="atlas-empty">没有匹配的车次。</p>}
        </div>
        <footer className="atlas-pagination">
          <span>{page? `共 ${page.total.toLocaleString()} 条 · 第 ${offset/80+1} 页`:'正在查询…'}</span>
          <button className="icon framed" aria-label="上一页车次" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-80))}><ChevronLeft size={15}/></button>
          <button className="icon framed" aria-label="下一页车次" disabled={page?.next==null} onClick={()=>setOffset(page!.next!)}><ChevronRight size={15}/></button>
        </footer></>}
    </>}
    {error&&<small role="alert" className="error-text">{error}</small>}
  </section>
  {rightDock&&createPortal(<section className="atlas-card national-inspector" aria-label="国铁运行工作区">
    <header className="atlas-panel-heading national-inspector-heading">
      <span className="atlas-panel-icon"><TrainFront size={19}/></span>
      <div><h2>{detail?(detail.display_code??detail.code):'运行工作区'}</h2>
        <small>{detail?`${detail.origin} → ${detail.destination}`:selection?'正在读取车次…':'时刻、运行图与通道'}</small></div>
      {selection&&<button className="icon framed" aria-label="清除选中车次" onClick={()=>select('')}><X size={16}/></button>}
    </header>
    {detail&&<>
          <div className="train-position"><b>{status}</b>
            {train&&<button className="secondary compact" aria-pressed={follow} onClick={()=>{
              if(!follow)map?.focusTrain(train.point,false)
              setFollow(!follow)
            }}><Crosshair size={13}/>{follow?'退出跟随':'跟随列车'}</button>}
          </div>
          <div className="atlas-run-meta"><span>{detail.day}</span><span>{detail.category||'资料记录'}</span>
            <span title={detail.reference?[detail.reference.source,detail.reference.snapshot].filter(Boolean).join(' · '):undefined}>
              {detail.manual_corridor?`手动通道 · ${detail.manual_corridor.name} · v${detail.manual_corridor.version}`:detail.corridor?`自动参考 · ${((detail.meters??0)/1000).toFixed(0)} km`:reason[detail.reason]||'径路未绑定'}</span>
            {detail.aliases&&<span>{detail.aliases}</span>}</div>
    </>}
    <nav className="atlas-segmented national-work-tabs" aria-label="运行工作区选项">
      <button aria-pressed={view==='stops'} onClick={()=>setView('stops')}>时刻表</button>
      <button aria-pressed={view==='chart'} onClick={()=>setView('chart')}>运行图</button>
      <button aria-pressed={view==='corridor'} onClick={()=>{setShowIssues(false);setView('corridor')}}>通道</button>
    </nav>
    {detail&&<div className="national-inspector-actions">
      <button className="secondary compact" onClick={locateRun} disabled={locating}><Crosshair size={14}/>{locating?'更新列车位置…':'地图定位'}</button>
      <button className="secondary compact" disabled={detail.departure==null}
        onClick={()=>seekRun(detail.departure??0)}><Clock3 size={14}/>跳到始发</button>
      {view==='stops'&&<button className="icon framed" aria-label="导出该车次时刻" onClick={exportStops}><Download size={14}/></button>}
      {view==='corridor'&&routeBounds&&<button className="secondary compact" onClick={()=>{setFollow(false);map?.fit(routeBounds,12)}}>查看全程</button>}
    </div>}
    <div className="national-inspector-content">
      {view==='stops'&&(detail?<>
        {detail.stops.length>1&&<div className="section-shortcut"><button className="secondary compact"
          onClick={()=>openSection(detail.stops)}>用首末站查区间运行图</button></div>}
        {detail.stops.length?
            <table className="national-stops"><thead><tr><th>车站</th><th>到达</th><th>出发</th><th>到达车次</th><th>发出车次</th></tr></thead>
              <tbody>{detail.stops.map(stop=>{
                const point=stationPoint(stop)
                return <tr key={stop.seq} aria-current={next===stop&&chartTime>=(detail.departure??0)?"step":undefined}>
                  <td><button className="station-link" disabled={!point} onClick={()=>{setFollow(false);if(point)locateStation(point)}}>{stop.name}</button></td>
                  <td>{cell(stop.seq===0?null:stop.arrival)}</td><td>{cell(stop.seq===detail.stops.length-1?null:stop.departure)}</td>
                  <td>{stop.seq===0?"—":stop.arrival_code??stop.code}</td>
                  <td>{stop.seq===detail.stops.length-1?"—":stop.departure_code??stop.code}</td></tr>
              })}</tbody></table>:<p className="atlas-empty">该记录暂无逐站时刻。</p>}
          {!!detail.identity_events?.length&&<ul className="atlas-provenance">
            {detail.identity_events.map(e=><li key={e.seq+':'+e.kind}>
              {detail.stops.find(s=>s.seq===e.seq)?.name??'第 '+(e.seq+1)+' 站'} · {e.kind==='number_change'?'车次号变化':'有证据的换向'}
              {externalUrl(e.url)&&<> · <a href={e.url} target="_blank" rel="noreferrer">依据</a></>}
            </li>)}</ul>}
          <StationBoardEvidence key={detail.day+':'+detail.id} run={detail}/>
          {detail.source&&<small className="atlas-provenance">{externalUrl(detail.source.url)?
            <a href={externalUrl(detail.source.url)} target="_blank" rel="noreferrer">{detail.source.label}</a>:detail.source.label}
            {detail.source.version&&` · ${detail.source.version}`}</small>}
      </>:<p className="atlas-empty">{selection?'正在读取逐站时刻…':'从左侧目录或地图选择车次。'}</p>)}
      {view==='chart'&&<>
        <nav className="atlas-segmented section-scope-tabs" aria-label="运行图范围">
          <button aria-pressed={chartView==='section'} onClick={()=>setChartView('section')}>区间多车次</button>
          <button aria-pressed={chartView==='train'} onClick={()=>setChartView('train')}>所选车次</button>
        </nav>
        {chartView==='train'?(detail?.stops.length?<RunningChart run={detail} time={chartTime} seek={seekRun}/>:
          <p className="atlas-empty">选择具备逐站时刻的车次。</p>):
          <NationalSectionChart day={date?.day??''} time={time} endpoints={section} setEndpoints={setSection}
            selection={selection} openRun={pickSectionRun} seek={seek} locate={locateEndpoints}/>}
      </>}
      {view==='corridor'&&<section aria-label="统一通道工作区">
        <button className="secondary compact" aria-expanded={showIssues} onClick={()=>setShowIssues(v=>!v)}>
          {showIssues?'收起共用问题':'查看共用问题'}
        </button>
        {showIssues&&<NationalRepair snapshot={snapshot} day={day} line={repairEntry?.line??localLine} selectedTrack={selectedRepairTrack}
          chooseRun={select} openLocal={showLocal} show={geometry=>map?.setExact(geometry)} refresh={revision}
          focus={points=>{if(points.length){
            const xs=points.map(p=>p[0]),ys=points.map(p=>p[1])
            map?.fit([Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)],14)
          }}}/>}
        {!detail&&localLine&&<LocalCorridorRepair snapshot={snapshot} day={day} line={localLine} run={detail}
          focus={localFocus} chooseRun={showLocal} map={map} selectedTrack={selectedRepairTrack} accepted={()=>{}}/>}
        {detail?<>{detail.id===selection&&mapLineCandidate?.snapshot===snapshot&&<aside className="map-corridor-action">
          <span>{mapLineCandidate.edgeId?'地图股道':'地图线路'}{mapLineCandidate.lineName?' · '+mapLineCandidate.lineName:''}</span>
          <button className="secondary compact" type="button" onClick={()=>{
            const pick=requestMapCorridorPick(mapLineCandidate,snapshot,++mapLineNonce.current)
            if(pick){setMapLineSelection({run:detail.id,day:detail.day,snapshot,pick});setShowIssues(false);revealRight()}
          }}>把地图选择用于当前通道</button>
        </aside>}
        <SharedRouteTable key={detail.id} snapshot={snapshot} day={detail.day} run={detail}
          {...(mapLineSelection?.run===detail.id&&mapLineSelection.day===detail.day&&mapLineSelection.snapshot===snapshot
            ?{mapLinePick:mapLineSelection.pick}:{})}
          highlight={localFocus?.run===detail.id?localFocus.index:undefined} chooseRun={showLocal}
          locate={point=>{setFollow(false);map?.fit([...point,...point],15)}} showSelection={previewJunction} showReference={previewReference} show={g=>map?.setCorridorPath(g)}
          renderRepair={focus=><LocalCorridorRepair snapshot={snapshot} day={detail.day} run={detail} embedded
            focus={{...focus,run:detail.id}} chooseRun={showLocal} map={map} selectedTrack={selectedRepairTrack}
            accepted={corridor=>setLocalApply({run:detail.id,key:corridorKey(corridor)})}/>}
          accepted={corridor=>setLocalApply({run:detail.id,key:corridorKey(corridor)})} applied={refreshRoute}/>
          <NationalCorridorApply key={detail.id+':'+(localApply?.run===detail.id?localApply.key:initialCorridor)} snapshot={snapshot} run={detail} initialCorridor={localApply?.run===detail.id?localApply.key:initialCorridor} show={previewCorridor} refresh={refreshRoute}/>
      </>:!localLine&&<p className="atlas-empty">选择车次或线路后可查看通道原顺序和局部修复。</p>}
      </section>}
    </div>
  </section>,rightDock)}
  </>
}
