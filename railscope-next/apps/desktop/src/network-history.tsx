import {useEffect,useMemo,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {Clapperboard,Crosshair,Pause,Play,X} from 'lucide-react'
import {api,type Bounds,type MetroAtlas,type UrbanNetwork} from './api'
import {historyPlayback,type HistoryLine} from './history-model'
import {historyGroups,prepareHistoryMap,projectName,snapshotFeatures} from './map-history-model'
import {openingSource,projectSource,shanghaiConstructionDates,shanghaiOpenings,shanghaiProjects} from './shanghai-milestones'
import type {MapController} from './map'
import {archiveHistory,externalUrl,research,type ArchiveLine} from './research-data'
import type {UrbanPalette} from './urban-palette'
import type {Feature,Point} from 'geojson'
import {endOfPeriod,stationsAtDate} from './history-stations'

export type HistoryExport={lines:HistoryLine[];atlas?:MetroAtlas;title:string;bounds?:Bounds;from?:string;to?:string;seconds?:number;follow?:boolean}
export type HistoryRequest={lineId?:string;lineName?:string;lineBounds?:Bounds;archiveId?:string;archiveCity?:string;milestone?:string}
type Props={snapshot:string;national:boolean;map:MapController|undefined;initial:HistoryRequest;palette?:UrbanPalette;
  bottomDock:HTMLElement|null;close:()=>void;exportVideo:(value:HistoryExport)=>void;importData:()=>void;openLine?:(id:string)=>void;
  onDateChange?:(date:string)=>void}

const national='全国路网'
const area='当前地图范围'
const local='上海'
const collections={playable:'可回放分期',dated:'有日期 · 无分期线路',alignment:'仅现状走向',missing:'待补轨迹与日期'}
type Collection=keyof typeof collections
const shanghaiBounds:Bounds=[120.6,30.5,122.3,31.9]
const empty:HistoryLine[]=[]
const noNames:string[]=[]
const shanghaiNames=[...new Set([...Object.keys(shanghaiProjects),...Object.keys(shanghaiOpenings)])]
const archiveId=(id:string)=>/^(rail|urban|osmdate|evidence-line):/.test(id)

function mapBounds(map:MapController|undefined):Bounds|undefined {
  const b=map?.map.getBounds()
  if(b)return [b.getWest(),b.getSouth(),b.getEast(),b.getNorth()]
}

export function NetworkHistory({snapshot,national:wholeCountry,map,palette,initial={},bottomDock,close,exportVideo,importData,openLine,onDateChange}:Omit<Props,'initial'>&{initial?:HistoryRequest}){
  const [systems,setSystems]=useState<UrbanNetwork[]>([])
  const [scope,setScope]=useState(()=>{
    if(initial.archiveCity==='上海')return local
    if(initial.archiveCity==='全国')return national
    if(initial.archiveCity&&initial.archiveCity!=='全国')return '资料 · '+initial.archiveCity
    if(initial.archiveId)return national
    if(!wholeCountry)return local
    const b=initial.lineBounds
    if(b&&b[0]>=120.9&&b[2]<=122.2&&b[1]>=30.65&&b[3]<=31.9)return local
    return b?area:local
  })
  const [bounds,setBounds]=useState<Bounds|undefined>(()=>scope===local?shanghaiBounds:initial.lineBounds)
  const [view,setView]=useState('history')
  const [line,setLine]=useState('')
  const [lineKey,setLineKey]=useState('')
  const [search,setSearch]=useState('')
  const [collection,setCollection]=useState<Collection|'all'>('all')
  const [atlas,setAtlas]=useState<MetroAtlas>()
  const [records,setRecords]=useState<HistoryLine[]>(empty)
  const [imported,setImported]=useState<ArchiveLine[]>([])
  const [archiveCities,setArchiveCities]=useState<string[]>([])
  const [networkType,setNetworkType]=useState<'all'|'rail'|'metro'>('all')
  const [recordName,setRecordName]=useState('')
  const [activity,setActivity]=useState('')
  const [pending,setPending]=useState(true)
  const [progress,setProgress]=useState(0)
  const [playing,setPlaying]=useState(false)
  const [follow,setFollow]=useState(false)
  const [speed,setSpeed]=useState(40)
  const [notes,setNotes]=useState(false)
  const [limit,setLimit]=useState(60)
  const [archivePending,setArchivePending]=useState(true)
  const fitted=useRef('')
  const [fromYear,setFromYear]=useState('')
  const [toYear,setToYear]=useState('')
  const progressRef=useRef(0)
  const moved=useRef(false)
  const pendingDate=useRef(initial.milestone)
  const shanghai=scope===local

  useEffect(()=>{
    let active=true
    void api.urbanNetworks(snapshot).then(items=>{if(active)setSystems(items)})
      .catch(cause=>{if(active)setActivity(String(cause))})
    void research.status().then(item=>{if(active)setArchiveCities(item?.cities??[])}).catch(()=>{})
    return ()=>{active=false}
  },[snapshot])
  useEffect(()=>{
    if(!map)return
    const stop=(event:{originalEvent?:unknown})=>{if(event.originalEvent)setFollow(false)}
    map.map.on('movestart',stop)
    return ()=>{map.map.off('movestart',stop);map.setHistory(null);map.setNetworkStatus()}
  },[map])
  useEffect(()=>{
    let active=true
    setPending(true);setActivity('');setAtlas(undefined);setRecords(empty);setRecordName('')
    const geometry=bounds?api.urbanTracks(snapshot,bounds,shanghai):Promise.resolve(undefined)
    const history=api.networkHistories(snapshot,bounds).then(async entries=>{
      const matches=entries.find(entry=>initial.lineId&&entry.aliases.includes(initial.lineId))
      const results=await Promise.allSettled(entries.map(async entry=>{
        const [detail,stations]=await Promise.all([
          api.lineHistory(snapshot,entry.id),
          bounds?api.focusStations(snapshot,entry.aliases,[]).catch(()=>[]):Promise.resolve([]),
        ])
        return detail?{id:entry.id,history:detail,stations}:undefined
      }))
      if(!active)return
      const readable=results.flatMap(result=>result.status==='fulfilled'&&result.value?[result.value]:[])
      setRecords(readable)
      const missed=results.filter(result=>result.status==='rejected').length
      if(missed)setActivity(`${missed} 条分期记录读取失败`)
      if(matches)setRecordName(matches.id)
    })
    void Promise.allSettled([geometry.then(value=>{if(active)setAtlas(value)}),history]).then(results=>{
      if(!active)return
      const failed=results.filter(result=>result.status==='rejected')
      if(failed.length)setActivity(failed.map(result=>String(result.reason)).join(' · '))
      setPending(false)
    })
    return ()=>{active=false}
  },[snapshot,bounds,shanghai,initial.lineId])

  useEffect(()=>{
    let active=true
    setImported([])
    const city=shanghai?'上海':scope.startsWith('资料 · ')?scope.slice(5):
      archiveCities.find(name=>scope.startsWith(name))
    setArchivePending(scope===national||!!city)
    if(scope!==national&&!city)return
    void research.history(city).then(value=>{if(active)setImported(value)})
      .catch(cause=>{if(active)setActivity(String(cause))})
      .finally(()=>{if(active)setArchivePending(false)})
    return ()=>{active=false}
  },[scope,shanghai,archiveCities])
  const researchLines=useMemo(()=>{
    const scoped=imported.filter(line=>networkType==='all'||line.mode===networkType)
    const tracks=[...new Set(atlas?.tracks.map(item=>item.name)??[])]
    return archiveHistory(scoped).map((line,index)=>{
      const {city,name,mode}=scoped[index]
      if(shanghai)return {...line,history:{...line.history,name:line.history.name.replace(/^上海 · /,'')}}
      if(mode==='rail')return line
      const trimmed=(value:string)=>value.replace(city,'').replace(/^市/,'').replace(/^(轨道交通|地铁)/,'').replaceAll(' ','')
      const current=tracks.find(track=>track.startsWith(city)&&trimmed(track)===trimmed(name))
      return current?{...line,history:{...line.history,name:current}}:line
    })
  },[imported,networkType,shanghai,atlas])
  const includeNative=networkType==='all'||networkType===(bounds?'metro':'rail')
  const groups=useMemo(()=>historyGroups(networkType==='rail'?undefined:atlas,
    [...(includeNative?records:empty),...researchLines],shanghai,shanghai&&networkType!=='rail'?shanghaiNames:noNames,palette),
    [atlas,records,researchLines,shanghai,includeNative,networkType,palette])
  const requested=initial.archiveId??recordName
  const suggested=requested?groups.find(group=>group.lines.some(item=>item.id===requested))?.name:
    groups.find(group=>group.name===initial.lineName)?.name
  const [useSuggestion,setUseSuggestion]=useState(true)
  const active=(lineKey&&groups.find(group=>group.lines.some(item=>item.id===lineKey))?.name)||
    line||(useSuggestion?suggested:'')
  const busy=pending||archivePending
  const catalog=useMemo(()=>groups.map(group=>{
    const phases=group.lines.flatMap(line=>line.history.events).filter(e=>e.edge_ids.length)
    const dates=phases.map(e=>(e as {display_date?:string}).display_date??e.date).sort()
    const hasContext=!!group.tracks.length||group.lines.some(line=>line.context)
    const hasDate=group.lines.some(line=>line.history.events.length>0)||shanghai&&
      (shanghaiOpenings[group.name]?.some(Boolean)||shanghaiConstructionDates.some(item=>item.line===group.name))
    const kind:Collection=dates.length?'playable':hasDate?'dated':hasContext?'alignment':'missing'
    return {name:group.name,kind,hasContext,color:group.color,count:dates.length,first:dates[0],last:dates.at(-1)}
  }),[groups,shanghai])
  const visibleNames=useMemo(()=>new Set(catalog.filter(group=>collection==='all'||group.kind===collection).map(group=>group.name)),[catalog,collection])
  const selected=useMemo(()=>groups.filter(group=>active?group.name===active:visibleNames.has(group.name)),[active,groups,visibleNames])
  const dated=useMemo(()=>selected.flatMap(group=>group.lines),[selected])
  const filtered=useMemo(()=>{
    const query=search.trim().toLowerCase()
    const number=query.match(/^(\d+)号线$/)?.[1]
    return catalog.filter(g=>(collection==='all'||collection===g.kind)&&
      (number?g.name.match(/(\d+)号线/)?.[1]===number:g.name.toLowerCase().includes(query)))
  },[catalog,collection,search])
  const ready=filtered.filter(g=>g.count).length
  const archiveSelected=active?dated.find(item=>archiveId(item.id))?.id:undefined
  const milestones=useMemo(()=>shanghai?selected.flatMap(group=>{
    const dates=shanghaiOpenings[group.name]??[]
    return [...dates.flatMap((date,i)=>date?[{date,line:group.name,label:i?'公开记录 · 线路延伸':'公开记录 · 首段开通',reference:openingSource}]:[]),
      ...shanghaiConstructionDates.filter(item=>item.line===group.name)]
  }):[],[selected,shanghai])
  const events=useMemo(()=>{
    const listed=dated.flatMap(({history})=>history.events.map(event=>({date:event.date,line:history.name,
      mapped:event.edge_ids.length>0,label:event.name,reference:(event.source??history.source)?.reference,
      raw:(event as {display_date?:string}).display_date??event.date})))
    const represented=new Set(listed.map(item=>projectName(item.line,shanghai)+'/'+item.raw))
    return [...listed,...milestones.filter(item=>!represented.has(item.line+'/'+item.date)).map(item=>({...item,raw:item.date,mapped:false}))]
      .sort((a,b)=>a.date.localeCompare(b.date))
  },[dated,milestones,shanghai])
  const animated=useMemo(()=>events.filter(e=>e.mapped),[events])
  const stages=notes||!animated.length?events:animated
  const timeline=useMemo(()=>[...new Set(stages.map(item=>item.date).filter(date=>{
    const year=Number(date.slice(0,4))
    return (!fromYear||year>=Number(fromYear))&&(!toYear||year<=Number(toYear))
  }))],[stages,fromYear,toYear])
  const playback=useMemo(()=>historyPlayback(timeline,'phases'),[timeline])
  const frame=playback.frame(progress)
  const stationArchive=selected.length===1?selected[0].lines.find(item=>archiveId(item.id))?.id:undefined
  const [datedLine,setDatedLine]=useState<ArchiveLine>()
  const [requestedDay,setRequestedDay]=useState('')
  const effectiveDay=requestedDay||frame.stage
  useEffect(()=>{
    if(!stationArchive)return
    let current=true
    void research.line(stationArchive).then(value=>{if(current)setDatedLine(value??undefined)}).catch(()=>{})
    return ()=>{current=false}
  },[stationArchive])
  useEffect(()=>{onDateChange?.(view==='history'?effectiveDay:'')},[onDateChange,view,effectiveDay])
  const origin: [number,number]=bounds?[(bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2]:[110,33]
  const prepare=useMemo(()=>prepareHistoryMap(dated,origin),[dated,origin[0],origin[1]])
  const contextOnly=!!active&&!animated.length&&!!selected.some(g=>g.tracks.length||g.lines.some(l=>l.context))
  const statusFeatures=useMemo(()=>snapshotFeatures(selected,view==='history'?'all':view,true),[selected,view])
  const rows=stages.filter(item=>item.date===frame.stage)
  const dateLabels=useMemo(()=>{
    const labels=new Map<string,string>()
    for(const event of stages)if(!labels.has(event.date)||event.raw===event.date)labels.set(event.date,event.raw)
    return labels
  },[stages])
  const dateOptions=useMemo(()=>timeline.map(date=><option key={date} value={date}>{dateLabels.get(date)??date}</option>),[timeline,dateLabels])
  const position=timeline.indexOf(frame.stage)
  function stepTo(index:number){setRequestedDay('');setPlaying(false);seek(playback.seek(timeline[index],true))}
  const preview=selected.flatMap(group=>shanghai?(shanghaiProjects[group.name]??[]):[])
  const hasTracks=statusFeatures.features.length>0
  const draw=useMemo(()=>{
    let stage:string|undefined
    let plot:ReturnType<typeof prepare>
    let previousBase:ReturnType<ReturnType<typeof prepare>>['base']|undefined
    let withStations:typeof previousBase
    return (at:ReturnType<typeof playback.frame>)=>{
      if(stage!==at.stage){stage=at.stage;plot=prepare(stage)}
      const result=plot(at)
      if(datedLine?.id!==stationArchive||!datedLine)return result
      if(previousBase!==result.base){
        previousBase=result.base
        const pins=stationsAtDate(datedLine,requestedDay||at.stage).flatMap<Feature<Point>>(station=>
          station.x==null||station.y==null?[]:[{type:'Feature',geometry:{type:'Point',coordinates:[station.x,station.y]},
            properties:{status:'historical-station',label:station.displayName,color:datedLine.color||'#117568'}}])
        withStations=pins.length?{...result.base,features:[...result.base.features,...pins]}:result.base
      }
      return {...result,base:withStations??result.base}
    }
  },[prepare,datedLine,stationArchive,requestedDay])
  const paint=useRef<(value:number)=>void>(()=>{})
  paint.current=(value)=>{
    if(!map||view!=='history'||!timeline.length)return
    if(contextOnly){map.setHistory(statusFeatures);return}
    const {base,progress:tip,center}=draw(playback.frame(value))
    map.setHistory(base,tip)
    if(!follow||!center)return
    const old=map.map.getCenter()
    const next: [number,number]=!playing||!moved.current?center:
      [old.lng+(center[0]-old.lng)*.22,old.lat+(center[1]-old.lat)*.22]
    map.map.jumpTo({center:next})
    moved.current=true
  }

  function seek(value:number){progressRef.current=value;setProgress(value)}
  useEffect(()=>{
    setPlaying(false);seek(timeline.length?1:0);moved.current=false
    if(pendingDate.current&&timeline.length){
      const day=endOfPeriod(pendingDate.current)
      const nearest=timeline.filter(stage=>stage<=day).at(-1)
      setRequestedDay(day)
      seek(nearest?playback.seek(nearest,true):0)
      pendingDate.current=undefined
    }
  },[playback,view,events])
  useEffect(()=>{
    if(!playing)return
    setRequestedDay('')
    const start=performance.now()-progressRef.current*speed*1000
    let last=0,request=0
    function step(now:number){
      const value=Math.min(1,(now-start)/(speed*1000))
      progressRef.current=value
      paint.current(value)
      if(now-last>=100||value>=1){setProgress(value);last=now}
      if(value<1)request=requestAnimationFrame(step)
      else setPlaying(false)
    }
    request=requestAnimationFrame(step)
    return ()=>cancelAnimationFrame(request)
  },[playing,speed])
  useEffect(()=>{
    if(!map)return
    if(view!=='history'){
      const nationalLayers=!bounds&&!active&&networkType==='all'&&collection==='all'
      map.setHistory(nationalLayers?null:statusFeatures)
      map.setNetworkStatus(nationalLayers?(view as 'all'|'operating'|'construction'|'planned'):undefined)
      return
    }
    map.setNetworkStatus()
    if(contextOnly){map.setHistory(statusFeatures);return}
    if(!timeline.length){map.setHistory(null);return}
    if(!playing)paint.current(progress)
  },[map,view,contextOnly,statusFeatures,draw,progress,bounds,follow,playing,active,timeline,networkType,collection])

  function locate(groupsToFit=selected){
    if(!map)return
    const fit=[Infinity,Infinity,-Infinity,-Infinity] as Bounds
    function points(g:MetroAtlas['tracks'][number]['geometry']){
      const paths=g.type==='LineString'?[g.coordinates]:g.type==='MultiLineString'?g.coordinates:[]
      for(const path of paths)for(const [x,y] of path){
        fit[0]=Math.min(fit[0],x);fit[1]=Math.min(fit[1],y);fit[2]=Math.max(fit[2],x);fit[3]=Math.max(fit[3],y)
      }
    }
    for(const group of groupsToFit){
      group.tracks.forEach(track=>points(track.geometry))
      group.lines.forEach(item=>{if(item.context)points(item.context);Object.values(item.history.edges).forEach(points)})
    }
    if(Number.isFinite(fit[0]))map.fit(fit,15)
    else if(bounds)map.fit(bounds,12)
  }
  useEffect(()=>{
    if(busy||!map||scope===area)return
    const key=[scope,active,networkType,collection].join('|')
    if(key===fitted.current)return
    fitted.current=key
    locate()
  },[map,busy,active,scope,networkType,collection,selected])
  function chooseLine(name:string){
    setRequestedDay('')
    setLine(name)
    const options=groups.find(group=>group.name===name)?.lines
    const archive=options?.find(item=>archiveId(item.id))?.id
    setLineKey(archive??options?.[0]?.id??'')
    openLine?.(archive??'')
    setUseSuggestion(false)
  }
  function chooseScope(name:string){
    const city=name.startsWith('资料 · ')?name.slice(5):undefined
    const target=name===local?shanghaiBounds:name===area?mapBounds(map):
      systems.find(item=>city?item.name.startsWith(city):item.name===name)?.bounds
    if(name===area&&target&&(target[2]-target[0]>6||target[3]-target[1]>6)){
      setActivity('请先把主图放大到一个城市，再读取当前范围。')
      return
    }
    setLimit(60);setScope(name);setBounds(target);chooseLine('');setSearch('');setCollection('all');setFollow(false);setView(name===national||name===local||city?'history':'all')
    setFromYear('');setToYear('')

  }

  return <>
    <section className="network-history history-library atlas-card" aria-label="建设线路目录">
    <header><span className="atlas-panel-icon"><Clapperboard size={18}/></span><strong>建设动画</strong>
      <button className="icon framed" aria-label="关闭主图时间轴" onClick={close}><X size={15}/></button></header>
    <div className="network-history-filters">
      <select aria-label="路网范围" value={scope} onChange={event=>chooseScope(event.target.value)}>
        {wholeCountry&&<option>{national}</option>}<option>{local}</option><option>{area}</option>
        {systems.filter(item=>item.name!=='上海地铁').map(item=><option key={item.name} value={item.name}>{item.name}</option>)}
        <optgroup label="城市建设史">{archiveCities.filter(city=>city!=='上海').map(city=>
          <option value={'资料 · '+city} key={city}>{city}</option>)}</optgroup>
      </select>
      <button className="secondary compact" disabled={pending} onClick={()=>locate()}><Crosshair size={13}/>定位</button>
      {scope===area&&<button className="secondary compact" onClick={()=>chooseScope(area)}>读取当前范围</button>}
      <select aria-label="地图显示" value={view} onChange={event=>setView(event.target.value)}>
        <option value="history">历史回放</option><option value="all">现状 · 全部状态</option>
        <option value="operating">现状 · 已开通</option><option value="construction">现状 · 在建</option><option value="planned">现状 · 规划</option>
      </select>
    </div>
    <div className="network-history-filters">
      <input aria-label="筛选线路" placeholder="筛选线路" value={search} onChange={event=>{setSearch(event.target.value);setLimit(60)}}/>
      <select aria-label="分期资料覆盖" value={collection} onChange={event=>{
        setCollection(event.target.value as typeof collection);setLimit(60);chooseLine('')
      }}>
        <option value="all">全部资料</option>
        {Object.entries(collections).map(([key,label])=><option key={key} value={key}>{label} · {catalog.filter(item=>item.kind===key).length}</option>)}
      </select>
      <select aria-label="路网类型" value={networkType} onChange={event=>{
        setNetworkType(event.target.value as typeof networkType);chooseLine('')
      }}><option value="all">国铁与城轨</option><option value="rail">国家铁路</option><option value="metro">城市轨道</option></select>
    </div>
    <div className="history-summary"><b>{filtered.length} 条线路 · {ready} 条可回放</b>
      <button className="secondary compact" onClick={()=>{chooseLine('');setSearch('');setCollection('all')}}>清除筛选</button>
    </div>
    <div className="history-list">
      {filtered.slice(0,limit).map(g=><button key={g.name} aria-pressed={g.name===active}
        onClick={()=>chooseLine(g.name)}>
        <i style={{background:g.color}}/><span><b>{g.name}</b><small>{g.count?g.first+(g.last===g.first?'':' 至 '+g.last):collections[g.kind]}</small></span>
        <small>{g.count?g.count+' 节点':''}</small>
      </button>)}
      {!filtered.length&&!busy&&<p>没有符合条件的线路</p>}
      {filtered.length>limit&&<button onClick={()=>setLimit(limit+60)}>继续显示 · 共 {filtered.length} 条</button>}
    </div>
    <footer>
      {archiveSelected&&openLine&&<button className="secondary compact" onClick={()=>openLine(archiveSelected)}>线路档案</button>}
      <button className="secondary compact" onClick={importData}>导入分期</button>
      <button className="primary compact" disabled={busy||!animated.some(e=>timeline.includes(e.date))} onClick={()=>{
        setPlaying(false)
        exportVideo({lines:dated.flatMap(line=>{
          const events=line.history.events.filter(e=>e.edge_ids.length)
          return events.length?[{...line,history:{...line.history,color:line.color,events}}]:[]
        }),atlas,bounds,title:active||scope,from:timeline[0],to:timeline.at(-1),seconds:speed,follow})
      }}>导出动画</button>
    </footer>
    </section>
    {bottomDock&&createPortal(<section className="network-history history-console" aria-label="建设播放控制">
    {busy?<small role="status">正在读取线路与分期…</small>:view==='history'?<>
      <div className="network-history-filters">
        <button className="primary compact" disabled={!timeline.length} onClick={()=>{
          if(playing){setPlaying(false);return}
          if(progress>=1||position===0&&frame.growth>=.999)seek(0)
          setPlaying(true)
        }}>{playing?<Pause size={14}/>:<Play size={14}/>} {playing?'暂停':'播放'}</button>
        <button className="secondary compact" disabled={position<=0} onClick={()=>stepTo(position-1)}>上一节点</button>
        <strong>{dateLabels.get(frame.stage)||frame.date||'暂无日期'}</strong>
        <button className="secondary compact" disabled={position<0||position>=timeline.length-1} onClick={()=>stepTo(position+1)}>下一节点</button>
        <span>{position+1} / {timeline.length}</span>
        <label><input type="checkbox" checked={notes} onChange={e=>setNotes(e.target.checked)}/>文字节点</label>
        <label><input type="checkbox" checked={follow} onChange={event=>setFollow(event.target.checked)}/>跟随线头</label>
        <select aria-label="播放总时长" value={speed} onChange={event=>setSpeed(Number(event.target.value))}>
          <option value={20}>20 秒</option><option value={40}>40 秒</option><option value={90}>90 秒</option><option value={180}>3 分钟</option><option value={300}>5 分钟</option>
        </select>
      </div>
      <input type="range" min={0} max={1} step="any" aria-label="建设时间轴" disabled={!timeline.length}
        value={progress} onChange={event=>{setRequestedDay('');setPlaying(false);seek(event.target.valueAsNumber)}}/>
      <div className="network-history-filters history-year-range">
        <input type="number" aria-label="起始年份" placeholder="起始年份" value={fromYear} onChange={e=>setFromYear(e.target.value)}/>
        <span>至</span><input type="number" aria-label="终止年份" placeholder="终止年份" value={toYear} onChange={e=>setToYear(e.target.value)}/>
        {(fromYear||toYear)&&<button className="secondary compact" onClick={()=>{setFromYear('');setToYear('')}}>清除</button>}
      {!!timeline.length&&<select aria-label="跳到建设节点" value={frame.stage} onChange={event=>{setRequestedDay('');setPlaying(false);seek(playback.seek(event.target.value,true))}}>
        {dateOptions}
      </select>}
      </div>
      <div className="network-history-events">{rows.map((event,index)=><div key={index}>
        <strong>{event.line}</strong> {event.label} {externalUrl(event.reference)&&<a href={externalUrl(event.reference)} target="_blank" rel="noreferrer">来源</a>}
      </div>)}</div>
      <small>{contextOnly?'仅显示现状走向，历史区段边界缺失。此线路不计入动画统计。':!timeline.length?'所选范围没有节点，请调整年份或查看现状。':!animated.length?'仅文字里程碑，尚无可定位的历史区段。':'按现状轨道示意历史分期 · 年和月按期末排序 · 视频仅含有轨道的节点'}</small>
    </>:<small>{!bounds&&!active?'全国现状使用主图图层。选择城市后可查看各线路。':
      hasTracks?`现状轨道与分期参考 · ${statusFeatures.features.length} 段`:'当前筛选无可绘制的区段。'}</small>}
    {shanghai&&view!=='operating'&&view!=='planned'&&preview.length>0&&
      <details open={!!active&&view==='construction'}><summary>2026 年上海市重大轨交工程 · {preview.length} 项</summary>
        <ul>{preview.map(name=><li key={name}>{name}</li>)}</ul>
        <a href={projectSource} target="_blank" rel="noreferrer">项目清单来源</a>
      </details>}
    {atlas?.truncated&&<small role="status">部分轨道或底图细节超出读取上限。可缩小范围查看。</small>}
    {activity&&<small role="status">{activity}</small>}
    </section>,bottomDock)}
  </>
}
