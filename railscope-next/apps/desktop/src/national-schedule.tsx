import {useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {ChevronLeft,ChevronRight,ClipboardList,Clock3,Crosshair,Download,Pause,Play,Search,TrainFront,X} from 'lucide-react'
import type {MapController} from './map'
import {families,trainColor} from './train-color'
import {type NationalFrame,type NationalRun,externalUrl,research,type PlanDetail,type PlanIndex,type PlanStop} from './research-data'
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
import {axisWindow,beijing,parseBeijing,observe as observeClock,rates,readClock,sessionClock,spans,updateSessionClock,type ClockAction} from './national-clock'
import './national-clock.css'

const noMarkers:NationalFrame['markers']=[]
const clockLabels={live:'北京时间同步',paused:'已暂停',replay:'自由回放'}
const trainTypes=[...Object.keys(families),'其他']
const family=(code:string)=>families[code.trim()[0]?.toUpperCase()]!=null?code.trim()[0].toUpperCase():'其他'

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
  const [clock,setClock]=useState(sessionClock)
  const [reading,setReading]=useState(readClock)
  const [clockJump,setClockJump]=useState(false)
  const instant=observeClock(clock,reading)
  const currentBeijing=beijing(instant)
  const realBeijing=beijing(reading.instant)
  const day=currentBeijing.date,time=currentBeijing.second
  const playing=clock.mode!=='paused'
  const [epoch,setEpoch]=useState(0)
  const [scale,setScale]=useState(24)
  const axisRef=useRef<{hours:number;base:number}|undefined>(undefined)
  const base=axisWindow(instant,scale,axisRef.current?.hours===scale?axisRef.current.base:undefined)
  axisRef.current={hours:scale,base}
  const action=(command:ClockAction)=>{
    if(command.type==='seek'&&!Number.isFinite(command.instant))return
    const now=readClock(),before=sessionClock()
    setClock(updateSessionClock(command,now));setReading(now)
    if(command.type==='live')setClockJump(false)
    if(command.type==='seek'||command.type==='live'||(command.type==='toggle'&&before.mode!=='paused')){
      setEpoch(n=>n+1);setOffset(0);setFrame(undefined)
    }
  }
  useEffect(()=>{
    let prior=readClock()
    const refresh=()=>{
      const fresh=readClock()
      if(Math.abs((fresh.instant-prior.instant)-(fresh.monotonic-prior.monotonic))>15000)setClockJump(true)
      prior=fresh;setReading(fresh)
    }
    const timer=window.setInterval(refresh,250)
    document.addEventListener('visibilitychange',refresh);window.addEventListener('focus',refresh)
    return ()=>{window.clearInterval(timer);document.removeEventListener('visibilitychange',refresh);window.removeEventListener('focus',refresh)}
  },[])
  const [query,setQuery]=useState('')
  const [offset,setOffset]=useState(0)
  const [pageData,setPage]=useState<{key:string;asOf?:number;items:NationalRun[];next:number|null;total:number}|null>()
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
  useEffect(()=>{setMapLineSelection(undefined)},[snapshot,selection,view])
  const [chartView,setChartView]=useState<'train'|'section'>('section')
  const [section,setSection]=useState<SectionEndpoints>(emptySection)
  const [error,setError]=useState('')
  const [frame,setFrame]=useState<NationalFrame|null>()
  const [moving,setMoving]=useState(false)
  const [follow,setFollow]=useState(false)
  const [showTrains,setShowTrains]=useState(true)
  const [types,setTypes]=useState(()=>new Set(trainTypes))
  const [inView,setInView]=useState(0)
  const frameTime=useRef({day,time})
  frameTime.current={day,time}
  useEffect(()=>{
    let active=true
    void research.status().then(value=>{if(active)setIndex(value)}).catch(cause=>{if(active){setIndex(null);setError(String(cause))}})
    return ()=>{active=false}
  },[])
  const pageKey=JSON.stringify([day,moving,query,offset,epoch])
  const page=pageData?.key===pageKey?pageData:undefined
  const listClock=useRef<{day:string;seconds:number}|undefined>(undefined)
  listClock.current=frame?.day===day?frame:undefined
  useEffect(()=>{
    let active=true,working=false,last=-1
    async function update(){
      if(!active||working)return
      const instant=moving?listClock.current:undefined
      const seconds=moving?instant?.seconds:0
      if(seconds==null||seconds===last||moving&&instant?.day!==day)return
      working=true;last=seconds
      try{
        const value=await research.nationalRuns(day,seconds,moving?'running':'day',query.trim(),offset)
        if(active)setPage(value?{...value,key:pageKey,asOf:moving?seconds:undefined}:null)
      }catch(cause){
        if(active){setPage(undefined);setError(String(cause))}
      }finally{working=false}
    }
    const initial=window.setTimeout(()=>void update(),120)
    const timer=moving?window.setInterval(()=>void update(),350):undefined
    return ()=>{active=false;window.clearTimeout(initial);window.clearInterval(timer)}
  },[day,moving,query,offset,epoch,revision,pageKey])
  useEffect(()=>{
    let active=true
    setDetail(current=>current?.id===selection?current:undefined)
    if(selection)void research.run(selection).then(value=>{if(active)setDetail(value)})
      .catch(cause=>{if(active)setError(String(cause))})
    return ()=>{active=false}
  },[selection,revision])
  useEffect(()=>{setFollow(false)},[selection])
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
    let active=true,working=false,requested=''
    async function update(){
      const point=frameTime.current
      const key=point.day+'/'+point.time
      if(!active||working||key===requested)return
      working=true;requested=key
      try{
        const next=await research.nationalFrame(point.day,point.time)
        if(active)setFrame(next)
      }catch(cause){
        if(active){setFrame(undefined);setError(String(cause))}
      }finally{working=false}
    }
    void update()
    const timer=window.setInterval(()=>void update(),200)
    return ()=>{active=false;window.clearInterval(timer)}
  },[epoch,revision,day])
  const frameForDay=frame?.day===day?frame:undefined
  const markers=frame?.markers??noMarkers
  const displayMarkers=useMemo(()=>showTrains?markers.filter(m=>types.has(family(m.label))):noMarkers,[markers,showTrains,types])
  const train=markers.find(m=>m.id===selection)
  useEffect(()=>()=>map?.setNationalTrains([]),[map])
  useEffect(()=>{map?.setNationalTrains(displayMarkers,selection)},[map,displayMarkers,selection])
  useEffect(()=>{
    if(!map){setInView(0);return}
    const recount=()=>{
      const [w,s,e,n]=map.view().bounds
      setInView(displayMarkers.filter(m=>m.point[0]>=w&&m.point[0]<=e&&m.point[1]>=s&&m.point[1]<=n).length)
    }
    recount()
    return map.onNationalViewport(recount)
  },[map,displayMarkers])
  useEffect(()=>{if(follow&&train&&map&&showTrains)map.focusTrain(train.point,true)},[map,train,follow,showTrains])
  useEffect(()=>{if(follow&&showTrains)return ()=>map?.stopFollowing()},[map,follow,showTrains])
  const routeBounds=useMemo(()=>{
    if(detail?.geometry?.type!=='MultiLineString')return
    const out:[number,number,number,number]=[Infinity,Infinity,-Infinity,-Infinity]
    for(const path of detail.geometry.coordinates)for(const [x,y] of path){
      out[0]=Math.min(out[0],x);out[1]=Math.min(out[1],y);out[2]=Math.max(out[2],x);out[3]=Math.max(out[3],y)
    }
    return Number.isFinite(out[0])?out:undefined
  },[detail])

  function changeDay(value:string){action({type:'seek',instant:parseBeijing(value,currentBeijing.time)})}
  function pick(run:NationalRun){
    revealRight();select(run.id);setView('stops')
    const marker=markers.find(m=>m.id===run.id)
    if(marker)map?.focusTrain(marker.point,false)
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
    setLocalFocus(index===undefined?undefined:{run,index,join});select(run);setView('corridor');setShowIssues(false);revealRight()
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
    action({type:'seek',instant:parseBeijing(detail?.day??day)+value*1000})
  }
  function seek(value:number){action({type:'seek',instant:currentBeijing.midnight+value*1000})}
  const chartTime=detail?Math.floor((instant-parseBeijing(detail.day))/1000):time
  const locating=showTrains&&!!detail?.corridor&&clock.mode==='paused'&&!frameForDay&&!error
  const next=detail?.stops.find(stop=>(timed(stop)??-1)>=chartTime)
  const status=!detail||detail.departure==null?'无发车时刻':chartTime<detail.departure?'尚未发车':
    !next?'已到终点':next.arrival!=null&&chartTime>=next.arrival?'停靠 · '+next.name:'下一站 · '+next.name
  function cell(value:number|null|undefined){
    return value==null?'—':<button className="station-link" title="跳至该时刻" onClick={()=>seekRun(value)}>{fmt(value)}</button>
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
    revealRight()
  }
  const stats=frame?.stats
  const percent=stats&&stats.planned_today>0?100*stats.reference_today/stats.planned_today:null
  const coverage=frame?.coverage
  const clockOffset=Math.floor(Math.abs(instant-reading.instant)/1000)
  function runStatus(run:NationalRun){
    if(moving&&run.active)return '计划运行中'
    if(run.record!=='dated_plan'||run.departure==null||run.arrival==null||run.arrival<=run.departure)return '运行状态待核'
    const relative=(instant-parseBeijing(run.day))/1000
    return relative<run.departure?'未始发':relative<run.arrival?'计划运行中':'已到终点'
  }
  const count=(value?:number)=>value==null?'—':value.toLocaleString('zh-CN')
  const tick=(value:number)=>{const b=beijing(value);return b.date.slice(5)+' '+b.time.slice(0,5)}
  return <><section className="atlas-card national-schedule"  aria-label="国铁运行目录与时间控制">
    <header className="atlas-panel-heading"><span className="atlas-panel-icon"><TrainFront size={20}/></span>
      <div><h2>国铁运行</h2><small>全国铁路 · 计划运行（非实时定位）</small></div>
      <button className="icon framed" aria-label="退出国铁运行" onClick={close}><X size={17}/></button></header>
    <div className="national-plan-clock clock-live-panel">
      <div className="national-clock-top"><b>运行时钟</b><span className="clock-mode" data-mode={clock.mode}>{clockLabels[clock.mode]}</span></div>
      <strong className="clock-readout" aria-label="全国仿真时刻" data-instant={Math.floor(instant/1000)}>{currentBeijing.time}</strong>
      <small className="clock-real" title="基于本机系统时间换算为 UTC+8；若与实际北京时间不符，请校准系统时钟。">当前北京时间 {realBeijing.date} {realBeijing.time} · 本机时钟，未联网授时</small>
      {clockJump&&<small className="clock-coverage-note" role="status">检测到本机时钟发生跳变，请核对系统时间。</small>}
      <small>{clock.mode==='live'?'与北京时间同步':clockOffset===0?'与现实相差不足 1 秒':(instant<reading.instant?'回看 ':'预览 ')+(clockOffset>=60?Math.floor(clockOffset/60)+' 分钟':clockOffset+' 秒')}</small>
      <div className="national-clock-actions">
        <input aria-label="观察日期" title="任意北京时间日期" type="date" value={day} onChange={e=>changeDay(e.target.value)}/>
        <button className="primary compact" onClick={()=>action({type:'live'})}>回到北京时间</button>
      </div>
      <div className="national-clock-actions">
        <button className="secondary compact" aria-label={playing?'暂停全国计划':'播放全国计划'} onClick={()=>action({type:'toggle'})}>
          {playing?<Pause size={14}/>:<Play size={14}/>} {playing?'暂停':'播放'}</button>
        <button className="secondary compact" onClick={()=>action({type:'seek',instant:instant-900000})}>−15 分</button>
        <button className="secondary compact" onClick={()=>action({type:'seek',instant:instant+900000})}>+15 分</button>
        <select aria-label="全国仿真倍率" value={clock.speed} onChange={e=>action({type:'speed',speed:Number(e.target.value)})}>
          {rates.map(n=><option key={n} value={n}>{n}×</option>)}
        </select>
      </div>
      <div className="national-clock-actions">
        <input aria-label="跳转时刻" type="time" step={1} value={currentBeijing.time}
          onChange={e=>action({type:'seek',instant:parseBeijing(day,e.target.value)})}/>
        <select aria-label="时间轴范围" value={scale} onChange={e=>setScale(Number(e.target.value))}>
          {spans.map(n=><option key={n} value={n}>{n} 小时</option>)}
        </select>
      </div>
      <input type="range" aria-label="全国运营时间轴" min={0} max={scale*3600-1} value={Math.floor((instant-base)/1000)}
        onChange={e=>action({type:'seek',instant:base+e.target.valueAsNumber*1000})}/>
      <div className="national-clock-ticks"><span>{tick(base)}</span><span>{tick(base+scale*3600000)}</span></div>
    </div>
    <section className="clock-sidebar-part clock-national-summary" aria-label="全国运行概况">
      <div className="clock-coverage-rate"><b>全国运行概况</b>{frame&&<small>截至 {frame.day.slice(5)} {beijing(parseBeijing(frame.day)+frame.seconds*1000).time}</small>}</div>
      <div className="clock-stat-grid">
        <div><small>当前计划运行中</small><strong>{count(stats?.active)}</strong></div>
        <div><small>当前可定位</small><strong>{count(stats?.located)}</strong></div>
      </div>
      <div className="clock-coverage-rate"><span>参考径路覆盖率</span><strong>{percent==null?'—':percent.toFixed(1)+'%'}</strong></div>
      {percent!=null&&<progress aria-label="参考径路覆盖率" max={100} value={percent}/>}
    </section>
    {coverage&&coverage.status!=='complete_for_imported_window'&&<p className="clock-coverage-note clock-coverage-alert" role="status">资料覆盖不足，不代表没有列车。
      {coverage.missing_days.length>0&&<small title={coverage.missing_days.join('、')}> 缺 {coverage.missing_days.length} 个日期：{coverage.missing_days.slice(0,2).join('、')}{coverage.missing_days.length>2?'…':''}</small>}
      {coverage.partial_days.length>0&&<small title={coverage.partial_days.join('、')}> · {coverage.partial_days.length} 日仅部分资料</small>}</p>}
    {!frame&&index===null&&<small className="clock-coverage-alert">当前安装缺少已编译的时刻资料。</small>}
    <div className="clock-sidebar-part clock-diagnosis-entry">
      <button className="secondary national-repair-entry" aria-expanded={view==='corridor'&&showIssues} onClick={openRepair}>
        <ClipboardList size={16}/><span>查看通道问题</span><ChevronRight size={15}/></button>
    </div>
    <section className="clock-sidebar-part" aria-label="列车显示">
      <div className="clock-coverage-rate"><b>列车显示</b><label><input type="checkbox" checked={showTrains} onChange={e=>setShowTrains(e.target.checked)}/>地图列车</label></div>
      <div className="train-key clock-family-filters">{trainTypes.map(key=><label key={key}>
        <input aria-label={'显示 '+key+' 类'} type="checkbox" checked={types.has(key)} onChange={e=>{
          const checked=e.target.checked
          setTypes(previous=>{const next=new Set(previous);if(checked)next.add(key);else next.delete(key);return next})
        }}/><i style={{background:trainColor(key==='其他'?'0':key)}}/>{key}</label>)}</div>
      <small>当前视口显示 {inView.toLocaleString('zh-CN')} 列 · 只影响地图</small>
    </section>
    <nav className="atlas-segmented train-tabs">
      <button aria-pressed={!moving} onClick={()=>{if(moving){setMoving(false);setOffset(0)}}}>全部车次</button>
      <button aria-pressed={moving} onClick={()=>{if(!moving){setMoving(true);setOffset(0)}}}>运行中 · {count(stats?.active)}</button>
    </nav>
    <small className="clock-query-range">{moving?(page?.asOf==null?'含此前所有仍运行的始发实例':'含跨日始发 · 截至 '+beijing(parseBeijing(day)+page.asOf*1000).time):day+' 北京时间始发'}</small>
    <label className="national-search"><Search size={15}/><input aria-label="搜索全国车次" placeholder="车次 / 经停站"
      value={query} onChange={e=>{setQuery(e.target.value);setPage(undefined);setOffset(0)}}/></label>
    <div className="atlas-data-scroll national-results">
      {page?.items.map(run=><button className="national-run-row" key={run.id} data-run-instance={run.id}
        aria-current={selection===run.id?'true':undefined} onClick={()=>pick(run)}>
        <span><strong style={{color:trainColor(run.code)}}>{(run.display_code??run.code)||'资料记录'}</strong>
          <small>{(run.origin_operating_date??run.day)} 始发 · {fmt(run.departure)}</small></span>
        <span><b>{run.origin||'—'} → {run.destination||'—'}</b><small>{runStatus(run)} · {run.corridor?'参考径路':reason[run.reason]||'无参考径路'}</small></span>
        <ChevronRight size={14}/></button>)}
      {page&&!page.items.length&&<p className="atlas-empty">没有匹配的车次。</p>}
    </div>
    <footer className="atlas-pagination">
      <span>{page?`共 ${page.total.toLocaleString()} 条 · 第 ${Math.floor(offset/80)+1} 页`:'正在查询…'}</span>
      <button className="icon framed" aria-label="上一页车次" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-80))}><ChevronLeft size={15}/></button>
      <button className="icon framed" aria-label="下一页车次" disabled={page?.next==null} onClick={()=>setOffset(page!.next!)}><ChevronRight size={15}/></button>
    </footer>
    {error&&<small role="alert" className="error-text">{error}</small>}
  </section>
  {rightDock&&createPortal(<section className="atlas-card national-inspector" aria-label="国铁运行工作区">
    <header className="atlas-panel-heading national-inspector-heading">
      <span className="atlas-panel-icon"><TrainFront size={19}/></span>
      <div><h2>{detail?(detail.display_code??detail.code):'运行工作区'}</h2>
        <small>{detail?`${detail.origin} → ${detail.destination} · ${detail.day} 始发`:selection?'正在读取车次…':'时刻、运行图与通道'}</small></div>
      {selection&&<button className="icon framed" aria-label="清除选中车次" onClick={()=>select('')}><X size={16}/></button>}
    </header>
    {detail&&<>
          <div className="train-position"><b>{status}</b>
            {train&&showTrains&&<button className="secondary compact" aria-pressed={follow} onClick={()=>{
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
          <NationalSectionChart day={day} time={time} endpoints={section} setEndpoints={setSection}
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
