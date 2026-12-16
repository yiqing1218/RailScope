import {useEffect,useMemo,useState} from 'react'
import {ArrowUpRight,CalendarDays,Crosshair,Milestone,Route,TrainTrack,X} from 'lucide-react'
import {api,type Inspection,type LineConnection,type LineHistory,type Summary} from './api'
import {archiveColor,externalUrl,research,type ArchiveEvent,type ArchiveLine} from './research-data'
import {urbanLinePaint,urbanPaletteCity,type UrbanPalette} from './urban-palette'
import {StationDepartures,type TimetableMode} from './station-departures'
import {stationsAtDate} from './history-stations'

const status:Record<string,string>={operating:'运营',construction:'在建',planned:'规划',disused:'停用',unknown:'资料待补'}
const empty:ArchiveEvent[]=[]

export function LineDossier({id,snapshot,title,classification,tint,inspection,palette,preview,locate,locateLine,openStation,openRun,openSchedule,historyDay,close,inspectConnectivity}:{id:string;snapshot:string;
  title:string;classification?:string;tint?:string|null;preview:(id:string|undefined,city:string|undefined,name:string,date?:string)=>void;
  inspection?:Inspection;palette?:UrbanPalette;locate?:(point:[number,number])=>void;locateLine?:()=>void;
  openStation?:(item:Summary)=>void;openRun?:(id:string,mode:TimetableMode)=>void;openSchedule?:()=>void;historyDay?:string;close?:()=>void;inspectConnectivity?:()=>void}){
  const [line,setLine]=useState<ArchiveLine|null>()
  const [existing,setExisting]=useState<LineHistory|null>()
  const [expanded,setExpanded]=useState(false)
  const [tab,setTab]=useState<'overview'|'history'|'stations'|'timetable'|'specs'>(historyDay?'stations':'overview')
  const [useHistory,setUseHistory]=useState(!!historyDay)
  const [chosenDate,setChosenDate]=useState('')
  const [boardStation,setBoardStation]=useState('')
  const [routes,setRoutes]=useState<{id:string;items:Summary[]}[]>()
  const [stationError,setStationError]=useState('')
  const [direction,setDirection]=useState('')
  useEffect(()=>{
    let active=true
    void research.line(id).then(result=>{if(active)setLine(result)}).catch(()=>{if(active)setLine(null)})
    if(!/^(rail|urban|osmdate|evidence-line):/.test(id)){
      void api.lineHistory(snapshot,id).then(result=>{if(active)setExisting(result)}).catch(()=>{if(active)setExisting(null)})
    }
    return ()=>{active=false}
  },[snapshot,id])
  const alternativeIds=line?.catalog_ids
  useEffect(()=>{
    if((tab!=='stations'&&tab!=='timetable')||(!inspection&&!alternativeIds?.length)||routes)return
    let active=true
    const ids=[...new Set([...(inspection?[id]:[]),...(inspection?.map_service_group??[]).map(item=>item.id),
      ...(alternativeIds??[])])].slice(0,16)
    void Promise.allSettled(ids.map(async route=>({id:route,items:await api.lineStations(snapshot,route)})))
      .then(result=>{
        if(!active)return
        const available=result.flatMap(value=>value.status==='fulfilled'&&value.value.items.length?[value.value]:[])
        setRoutes(available)
        if(result.some(value=>value.status==='rejected'))setStationError('部分站序读取失败')
      })
    return ()=>{active=false}
  },[snapshot,id,inspection,tab,routes,alternativeIds])
  const name=inspection?.workspace.value.name||line?.name||title
  const events=useMemo(()=>{
    if(line?.events.length)return line.events
    return existing?.events?.map<ArchiveEvent>(event=>({
      date:event.date,precision:'day',kind:status[event.status]??event.status,status:event.status,forecast:false,
      label:event.name,locator:'',section:null,section_name:'',origin:'',destination:'',geometry:null,geometry_source:'',
      source:(event.source??existing.source)?.reference??'',url:(event.source??existing.source)?.reference??'',
      version:(event.source??existing.source)?.version??'',
    }))??empty
  },[line,existing])
  const opening=events.find(event=>event.status==='operating'&&!event.forecast&&event.date)
  const work=events.find(event=>event.status==='construction'&&!event.forecast&&event.date)
  const recent=events.filter(event=>event.date&&!event.forecast&&event.status).at(-1)
  const displayed=expanded?events:events.slice(-8)
  const actualStatus=[line?.status,inspection?.entity.status].find(value=>value&&value!=='unknown')
  const current=actualStatus?status[actualStatus]:opening?'已有开通记录':recent?.status?status[recent.status]:undefined
  const tags=inspection?.entity.tags
  const city=line?.city??urbanPaletteCity(tags?.['network:zh']||tags?.network||tags?.operator||'')
  const paint=palette?.byService.get(id)??urbanLinePaint(palette,name,city)
  const savedTint=archiveColor(tint)
  const recordedColor=archiveColor(line?.color)??archiveColor(tags?.colour)
  const accent=savedTint??(paint?.origin==='snapshot'?paint.color:undefined)??recordedColor??paint?.color??'#0f7580'
  const linked=inspection?.workspace_stations??[]
  const route=routes?.find(item=>item.id===direction)??routes?.[0]
  const stations=route?.items??[]
  const boardStations=[...new Map((routes??[]).flatMap(item=>item.items).map(station=>[station.id,station])).values()]
  const board=boardStations.find(station=>station.id===boardStation)
  const boardRoute=inspection?id:routes?.find(item=>item.items.some(station=>station.id===boardStation))?.id
  const boardMode=line?.mode??(inspection?.entity.semantics.rail_system==='urban'?'metro':'rail')
  const origin=tags?.from||line?.origin||''
  const destination=tags?.to||line?.destination||''
  const operator=inspection?.workspace.value.operator||line?.operator||inspection?.entity.tags.operator
  const code=inspection?.workspace.value.designation||inspection?.entity.tags.ref
  const sections=line?.sections??[]
  const viewDate=historyDay||chosenDate
  const datedStations=useMemo(()=>line&&viewDate?stationsAtDate(line,viewDate):[],[line,viewDate])
  const profile=inspection?.workspace.value.profile
  const semantics=inspection?.entity.semantics
  const speed=profile?.speed_kmh??semantics?.speed_kmh
  const gauge=profile?.gauge_mm??semantics?.gauge_mm
  const electrical=profile?.electrification??semantics?.electrification
  const technology=[['速度资料',speed==null?'':speed+' km/h'],['轨距',gauge==null?'':gauge+' mm'],
    ['供电方式',({overhead:'接触网',third_rail:'第三轨',none:'无电气化',other:'其他'} as Record<string,string>)[electrical??'']??''],
    ['线路等级',profile?.railway_grade??''],['轨道型式',profile?.track_type??'']].filter(([,value])=>value)

  return <section className="line-dossier" aria-label="线路档案" style={{'--line-accent':accent} as React.CSSProperties}>
    <header className="line-dossier-title"><div className="line-dossier-kicker"><TrainTrack size={16}/>
      <span>{line?.class||classification||'线路档案'}</span>{current&&<b>{current}</b>}</div>
      <h2>{name}</h2>
      {(line?.city&&line.city!=='全国'||operator)&&<p>{[line?.city==='全国'?'':line?.city,operator].filter(Boolean).join(' · ')}</p>}
      {close&&<button className="icon framed dossier-close" aria-label="关闭线路档案" onClick={close}><X size={15}/></button>}
      {(origin||destination)&&<div className="line-terminal"><span>{origin||'—'}</span><i/><span>{destination||'—'}</span></div>}
    </header>
    {inspectConnectivity&&<button className="secondary compact dossier-connectivity" onClick={inspectConnectivity}>检查连通性</button>}
    <nav className="atlas-segmented dossier-tabs" aria-label="线路详情">
      {([['overview','概览'],['stations','站序'],['timetable','时刻表'],['history','沿革'],['specs','技术资料']] as const).map(([key,label])=>
        <button key={key} aria-pressed={tab===key} onClick={()=>setTab(key)}>{label}</button>)}
    </nav>
    {tab==='overview'&&<>
      <div className="line-dossier-facts">
        <div><span>有据开工</span><strong>{work?.date??'待补'}</strong></div>
        <div><span>有据开通</span><strong>{opening?.date??'待补'}</strong></div>
        <div><span>已收录分期</span><strong>{sections.length||'待补'}</strong></div>
      </div>
      <dl className="dossier-overview">
        {code&&<div><dt>线路编号</dt><dd>{code}</dd></div>}
        {operator&&<div><dt>运营方</dt><dd>{operator}</dd></div>}
        {line&&<div><dt>分期资料</dt><dd>{events.filter(event=>!event.forecast&&event.date).length} 个有日期节点</dd></div>}
      </dl>
      <div className="dossier-actions">
        {locateLine&&<button className="secondary compact" onClick={locateLine}><Crosshair size={14}/>定位线路</button>}
        {openRun&&<button className="secondary compact" onClick={()=>setTab('timetable')}>时刻表</button>}
        {events.some(event=>!!event.date&&!event.forecast)&&<button className="secondary compact" onClick={()=>preview(line?.id,line?.city,name)}><Milestone size={14}/>打开建设时间轴</button>}
      </div>
    </>}
    {tab==='history'&&<><div className="dossier-section-heading"><CalendarDays size={15}/><h3>建设与开通</h3>
      <button className="secondary compact" disabled={!events.some(event=>!!event.date&&!event.forecast)}
        onClick={()=>preview(line?.id,line?.city,name)}><Milestone size={13}/>时间轴</button></div>
    {!!historyDay&&<p className="dossier-date-note">地图时间轴 · <time>{historyDay}</time></p>}
    {displayed.length?<ol className="dossier-timeline">{displayed.map((event,index)=>{
      const url=externalUrl(event.url)
      return <li key={index} aria-current={historyDay===event.date||undefined} data-status={event.forecast?'planned':event.status??'unknown'}>
        <div className="dossier-event-date"><time>{event.date??'日期未详'}</time>
          <span>{event.forecast?'预计 · ':''}{event.kind}</span></div>
        {(event.section_name||event.origin||event.destination)&&<strong>{event.section_name||
          [event.origin,event.destination].filter(Boolean).join(' → ')}</strong>}
        {event.section_name&&event.origin&&event.destination&&
          <div className="dossier-event-route"><span>{event.origin}</span><i/><span>{event.destination}</span></div>}
        {event.label&&event.label!==event.section_name&&<p>{event.label}</p>}
        <small>{event.geometry_source?'区段几何 · '+event.geometry_source:'文字节点'}</small>
        <div className="dossier-event-links">
          {url&&<a href={url} target="_blank" rel="noreferrer" title={event.locator||event.source}>来源 <ArrowUpRight size={12}/></a>}
          {event.date&&!event.forecast&&<button className="station-link"
            onClick={()=>preview(line?.id,line?.city,name,event.date??undefined)}>查看节点</button>}
        </div>
      </li>
    })}</ol>:<p className="atlas-empty">{line===undefined?'正在读取线路资料…':'该线路暂无可显示的建设节点。'}</p>}
    {events.length>8&&<button className="dossier-more" onClick={()=>setExpanded(!expanded)} aria-expanded={expanded}>
      {expanded?'收起早期记录':`查看全部 ${events.length} 个建设节点`}</button>}</>}
    {tab==='stations'&&<div className="dossier-board-controls">
      <div className="atlas-segmented" aria-label="站序版本"><button aria-pressed={!useHistory} onClick={()=>setUseHistory(false)}>现行站序</button>
        <button aria-pressed={useHistory} onClick={()=>setUseHistory(true)}>按日期查看</button></div>
      {useHistory&&(historyDay?<time>{historyDay}</time>:<input type="date" aria-label="历史站序日期" value={chosenDate} onChange={e=>setChosenDate(e.target.value)}/>)}
      {useHistory&&chosenDate&&!historyDay&&<button className="secondary compact" onClick={()=>preview(line?.id,line?.city,name,chosenDate)}>同步到地图</button>}
    </div>}
    {tab==='stations'&&useHistory&&(datedStations.length?<>
      <p className="dossier-date-note">按有来源的开通分期和车站事件显示。坐标为现状参考。</p>
      <ol className="dossier-stations">{datedStations.map((station,index)=><li key={`${station.section_id}:${station.seq}:${index}`}>
        {locate&&station.x!=null&&station.y!=null?<button className="station-link" onClick={()=>locate([station.x!,station.y!])}>{station.displayName}</button>:<span>{station.displayName}</span>}
        <small>{station.section}{!station.originalName&&' · 站名参考'}{externalUrl(station.eventUrl??station.url)&&
          <a href={station.eventUrl??station.url} target="_blank" rel="noreferrer"> · 来源</a>}</small>
      </li>)}</ol>
    </>:<p className="atlas-empty">{viewDate?'这一天暂无能与开通记录对应的站序。可到沿革查看有来源的事件。':'选择日期后查看有资料支持的站序。'}</p>)}
    {tab==='stations'&&!useHistory&&inspection&&!routes&&<p className="atlas-empty" role="status">正在读取沿线站序…</p>}
    {tab==='stations'&&!useHistory&&stationError&&<p className="atlas-empty">{stationError}</p>}
    {tab==='stations'&&!useHistory&&!!stations.length&&<>
      <div className="dossier-section-heading"><Route size={15}/><h3>现行站序</h3><small>{stations.length} 站 · 快照参考</small></div>
      {routes&&routes.length>1&&<select className="dossier-direction" aria-label="线路方向或交路" value={route?.id} onChange={e=>setDirection(e.target.value)}>
        {routes.map(({id,items})=><option key={id} value={id}>{items[0].name} → {items.at(-1)?.name} · {items.length} 站</option>)}
      </select>}
      <ol className="dossier-stations">{stations.map((station,index)=><li key={station.id+'/'+index}>
        <button className="station-link" onClick={()=>openStation?openStation(station):
          locate?.([(station.bounds[0]+station.bounds[2])/2,(station.bounds[1]+station.bounds[3])/2])}>{station.name}</button>
      </li>)}</ol>
    </>}
    {tab==='stations'&&!useHistory&&(!inspection||routes)&&!stations.length&&!line?.stations?.length&&<p className="atlas-empty">暂无带顺序的车站资料。</p>}
    {tab==='stations'&&!useHistory&&!!linked.length&&<details className="dossier-subsection">
      <summary>工作区关联车站 <small>{linked.length} 站</small></summary>
      <div className="dossier-actions">{linked.map(item=><button className="secondary compact" key={item.id} onClick={()=>openStation?.(item)}>{item.name}</button>)}</div>
    </details>}
    {tab==='stations'&&!useHistory&&!!line?.stations?.length&&<details className="dossier-subsection" open={!stations.length}>
      <summary><Route size={14}/>分期站序 <small>{line.stations.length} 条站点资料</small></summary>
      <ol className="dossier-stations">{line.stations.map((station,index)=><li key={index}>
        {locate&&station.x!=null&&station.y!=null?<button className="station-link" onClick={()=>locate([station.x!,station.y!])}>{station.name}</button>:<span>{station.name}</span>}
        <small>{station.section}{station.current?' · 现状参考':''}{externalUrl(station.url)&&<a href={station.url} target="_blank" rel="noreferrer" title={station.source_locator}> · 来源{station.source_date?' '+station.source_date:''}</a>}</small></li>)}</ol>
    </details>}
    {tab==='stations'&&!useHistory&&inspection&&boardMode==='rail'&&
      <LineConnections snapshot={snapshot} id={id} openObject={openStation}/>}
    {tab==='timetable'&&<>
      <div className="dossier-section-heading"><CalendarDays size={15}/><h3>沿线车站时刻</h3>
        {openSchedule&&<button className="secondary compact" onClick={openSchedule}>运行图</button>}</div>
      {!!boardStations.length?<div className="dossier-board-controls">
        <label>车站<select aria-label="线路时刻表车站" value={boardStation} onChange={e=>setBoardStation(e.target.value)}>
          <option value="">选择车站</option>
          {boardStations.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        {board&&openStation&&<button className="secondary compact" onClick={()=>openStation(board)}>查看车站 <ArrowUpRight size={14}/></button>}
      </div>:<p className="atlas-empty">{routes===undefined&&(inspection||alternativeIds?.length)?'正在读取沿线车站…':'暂无与地图站点关联的站序。补齐站点关联后可查分站时刻。'}</p>}
      {board&&boardRoute&&openRun&&<StationDepartures key={`${boardRoute}:${board.id}`} id={board.id} snapshot={snapshot}
        mode={boardMode} fixedLine={{id:boardRoute,name}} openRun={openRun}/>}
    </>}
    {tab==='specs'&&<>
      <dl className="dossier-overview">
        {(paint||savedTint||recordedColor)&&<div><dt>线路显示色</dt><dd><i className="dossier-swatch" style={{background:accent}}/>
          {accent.toUpperCase()} · {savedTint?'工作区配色':paint?.origin==='snapshot'?'地图快照':recordedColor?'线路资料':'屏幕参考色'}</dd></div>}
        {!savedTint&&(paint?.origin==='snapshot'||!recordedColor)&&!!paint?.sources.length&&<div><dt>颜色来源</dt><dd>
          {paint.sources.map(source=>externalUrl(source)?<a key={source} href={source} target="_blank" rel="noreferrer">参考资料 </a>:
            <span key={source}>{source} </span>)}</dd></div>}
        {technology.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        {line?.profile?.map((item,index)=><div key={index}><dt>{item.label}</dt><dd>{item.value}
          {externalUrl(item.url)&&<a href={item.url} target="_blank" rel="noreferrer"> 来源</a>}</dd></div>)}
        {inspection&&<><div><dt>数据快照</dt><dd>{snapshot}</dd></div><div><dt>对象来源</dt><dd>{inspection.entity.source_ref}</dd></div></>}
      </dl>
      {!technology.length&&!line?.profile?.length&&<p className="atlas-empty">技术资料待补。</p>}
    </>}
  </section>
}

function LineConnections({snapshot,id,openObject}:{snapshot:string;id:string;openObject?:(item:Summary)=>void}){
  const [open,setOpen]=useState(false)
  const [connections,setConnections]=useState<LineConnection[]>()
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    if(!open)return
    let active=true
    void api.lineConnections(snapshot,id).then(value=>{if(active)setConnections(value)})
      .catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false}
  },[snapshot,id,open])
  return <details className="dossier-subsection" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>接轨节点</summary>
    {open&&(failed?<p className="atlas-empty" role="alert">未能读取接轨节点。</p>:connections?.length?<ol className="dossier-stations">
      {connections.map(({site,line,node_id,source_ref})=><li key={`${node_id}:${site.id}:${line.id}`}>
        <button className="station-link" disabled={!openObject} onClick={()=>openObject?.(site)}>{site.name}</button>
        <small title={`${node_id} · ${source_ref}`}>共用轨道节点 · <button className="station-link" disabled={!openObject}
          onClick={()=>openObject?.(line)}>{line.name}</button></small>
      </li>)}
    </ol>:<p className="atlas-empty">{connections?'当前快照没有带名称且可确认共用节点的接轨站或线路所。':'正在读取轨道节点…'}</p>)}
  </details>
}
