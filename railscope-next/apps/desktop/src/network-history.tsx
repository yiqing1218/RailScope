import {useEffect,useMemo,useRef,useState} from 'react'
import {Clapperboard,Crosshair,Pause,Play,X} from 'lucide-react'
import {api,type Bounds,type MetroAtlas,type UrbanNetwork} from './api'
import {historyPlayback,type HistoryLine} from './history-model'
import {historyGroups,historyMapStage,snapshotFeatures} from './map-history-model'
import {openingSource,projectSource,shanghaiConstructionDates,shanghaiOpenings,shanghaiProjects} from './shanghai-milestones'
import type {MapController} from './map'
import {archiveHistory,externalUrl,research,type ArchiveLine} from './research-data'

export type HistoryExport={lines:HistoryLine[];atlas?:MetroAtlas;title:string;bounds?:Bounds}
export type HistoryRequest={lineId?:string;lineName?:string;lineBounds?:Bounds;archiveId?:string;archiveCity?:string;milestone?:string}
type Props={snapshot:string;national:boolean;map:MapController|undefined;initial:HistoryRequest;
  close:()=>void;exportVideo:(value:HistoryExport)=>void;importData:()=>void;openLine?:(id:string)=>void}

const national='全国 · 已有分期'
const area='当前地图范围'
const local='上海 · 全部轨道项目'
const shanghaiBounds:Bounds=[120.6,30.5,122.3,31.9]
const empty:HistoryLine[]=[]
const noNames:string[]=[]
const shanghaiNames=[...new Set([...Object.keys(shanghaiProjects),...Object.keys(shanghaiOpenings)])]

function mapBounds(map:MapController|undefined):Bounds|undefined {
  const b=map?.map.getBounds()
  if(b)return [b.getWest(),b.getSouth(),b.getEast(),b.getNorth()]
}

export function NetworkHistory({snapshot,national:wholeCountry,map,initial,close,exportVideo,importData,openLine}:Props){
  const [systems,setSystems]=useState<UrbanNetwork[]>([])
  const [scope,setScope]=useState(()=>{
    if(initial.archiveCity==='上海')return local
    if(initial.archiveCity&&initial.archiveCity!=='全国')return '资料 · '+initial.archiveCity
    if(initial.archiveId)return national
    if(!wholeCountry)return local
    const b=initial.lineBounds
    if(b&&b[0]>=120.9&&b[2]<=122.2&&b[1]>=30.65&&b[3]<=31.9)return local
    return b?area:national
  })
  const [bounds,setBounds]=useState<Bounds|undefined>(()=>scope===local?shanghaiBounds:initial.lineBounds)
  const [view,setView]=useState('history')
  const [line,setLine]=useState('')
  const [lineKey,setLineKey]=useState('')
  const [search,setSearch]=useState('')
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
    if(scope!==national&&!city)return
    void research.history(city).then(value=>{if(active)setImported(value)})
      .catch(cause=>{if(active)setActivity(String(cause))})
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
    [...(includeNative?records:empty),...researchLines],shanghai,shanghai&&networkType!=='rail'?shanghaiNames:noNames),
    [atlas,records,researchLines,shanghai,includeNative,networkType])
  const requested=initial.archiveId??recordName
  const suggested=requested?groups.find(group=>group.lines.some(item=>item.id===requested))?.name:
    groups.find(group=>group.name===initial.lineName)?.name
  const [useSuggestion,setUseSuggestion]=useState(true)
  const active=(lineKey&&groups.find(group=>group.lines.some(item=>item.id===lineKey))?.name)||
    line||(useSuggestion?suggested:'')
  const selected=useMemo(()=>active?groups.filter(group=>group.name===active):groups,[active,groups])
  const dated=useMemo(()=>selected.flatMap(group=>group.lines),[selected])
  const archiveSelected=active?dated.find(item=>item.id.startsWith('rail:')||item.id.startsWith('urban:'))?.id:undefined
  const milestones=useMemo(()=>shanghai?selected.flatMap(group=>{
    const dates=shanghaiOpenings[group.name]??[]
    return [...dates.flatMap((date,i)=>date?[{date,line:group.name,label:i?'公开记录 · 线路延伸':'公开记录 · 首段开通',reference:openingSource}]:[]),
      ...shanghaiConstructionDates.filter(item=>item.line===group.name)]
  }):[],[selected,shanghai])
  const events=useMemo(()=>{
    const listed=dated.flatMap(({history})=>history.events.map(event=>({date:event.date,line:history.name,
      label:event.name,reference:(event.source??history.source)?.reference,
      raw:(event as {display_date?:string}).display_date??event.date})))
    return [...listed,...milestones.map(item=>({...item,raw:item.date}))]
      .sort((a,b)=>a.date.localeCompare(b.date))
  },[dated,milestones])
  const timeline=useMemo(()=>[...new Set(events.map(item=>item.date).filter(date=>{
    const year=Number(date.slice(0,4))
    return (!fromYear||year>=Number(fromYear))&&(!toYear||year<=Number(toYear))
  }))],[events,fromYear,toYear])
  const playback=useMemo(()=>historyPlayback(timeline,'phases'),[timeline])
  const frame=playback.frame(progress)
  const origin: [number,number]=bounds?[(bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2]:[110,33]
  const draw=useMemo(()=>historyMapStage(dated,frame.stage,origin),[dated,frame.stage,origin[0],origin[1]])
  const statusFeatures=useMemo(()=>snapshotFeatures(selected,view==='planned'?'planned':view),[selected,view])
  const rows=events.filter(item=>item.date===frame.stage)
  const dateLabels=useMemo(()=>{
    const labels=new Map<string,string>()
    for(const event of events)if(!labels.has(event.date)||event.raw===event.date)labels.set(event.date,event.raw)
    return labels
  },[events])
  const preview=selected.flatMap(group=>shanghai?(shanghaiProjects[group.name]??[]):[])
  const hasTracks=statusFeatures.features.length>0

  function seek(value:number){progressRef.current=value;setProgress(value)}
  useEffect(()=>{
    setPlaying(false);seek(0);moved.current=false
    const requested=events.find(item=>item.raw===pendingDate.current)
    if(requested){seek(playback.seek(requested.date,true));pendingDate.current=undefined}
  },[playback,view,events])
  useEffect(()=>{
    if(!playing)return
    const start=performance.now()-progressRef.current*speed*1000
    let last=0,request=0
    function step(now:number){
      const value=Math.min(1,(now-start)/(speed*1000))
      if(now-last>=66||value>=1){seek(value);last=now}
      if(value<1)request=requestAnimationFrame(step)
      else setPlaying(false)
    }
    request=requestAnimationFrame(step)
    return ()=>cancelAnimationFrame(request)
  },[playing,speed])
  useEffect(()=>{
    if(!map)return
    if(view!=='history'){
      const nationalLayers=!bounds&&!active
      map.setHistory(nationalLayers?null:statusFeatures)
      map.setNetworkStatus(nationalLayers?(view as 'all'|'operating'|'construction'|'planned'):undefined)
      return
    }
    map.setNetworkStatus()
    const {features,center}=draw(frame)
    map.setHistory(bounds||features.features.length?features:null)
    if(!follow||!center)return
    const old=map.map.getCenter()
    if(!playing||!moved.current){
      map.map.jumpTo({center})
      moved.current=true
    }else{
      map.map.jumpTo({center:[old.lng+(center[0]-old.lng)*.26,old.lat+(center[1]-old.lat)*.26]})
    }
  },[map,view,statusFeatures,draw,frame.stage,frame.growth,bounds,follow,playing,active])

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
      group.lines.forEach(item=>Object.values(item.history.edges).forEach(points))
    }
    if(Number.isFinite(fit[0]))map.fit(fit,15)
    else if(bounds)map.fit(bounds,12)
  }
  function chooseLine(name:string){
    setLine(name)
    const options=groups.find(group=>group.name===name)?.lines
    setLineKey(options?.find(item=>item.id.startsWith('rail:')||item.id.startsWith('urban:'))?.id??options?.[0]?.id??'')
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
    setScope(name);setBounds(target);chooseLine('');setSearch('');setFollow(false);setView(name===national||name===local||city?'history':'all')
    setFromYear('');setToYear('')
    if(target&&name!==area)map?.fit(target,13)
  }

  return <section className="network-history" aria-label="主图时间轴">
    <header><span className="atlas-panel-icon"><Clapperboard size={18}/></span><strong>轨道交通演变</strong>
      <button className="icon framed" aria-label="关闭主图时间轴" onClick={close}><X size={15}/></button></header>
    <div className="network-history-filters">
      <select aria-label="路网范围" value={scope} onChange={event=>chooseScope(event.target.value)}>
        {wholeCountry&&<option>{national}</option>}<option>{local}</option><option>{area}</option>
        {systems.filter(item=>item.name!=='上海地铁').map(item=><option key={item.name} value={item.name}>{item.name}</option>)}
        <optgroup label="移交建设资料">{archiveCities.filter(city=>city!=='上海').map(city=>
          <option value={'资料 · '+city} key={city}>{city}</option>)}</optgroup>
      </select>
      <button className="secondary compact" disabled={pending} onClick={()=>locate()}><Crosshair size={13}/>定位</button>
      {scope===area&&<button className="secondary compact" onClick={()=>chooseScope(area)}>读取当前范围</button>}
      <select aria-label="查看线路状态" value={view} onChange={event=>setView(event.target.value)}>
        <option value="history">历史演变</option><option value="all">现状全部</option>
        <option value="operating">已开通</option><option value="construction">在建</option><option value="planned">规划</option>
      </select>
    </div>
    <div className="network-history-filters">
      <input aria-label="筛选线路" placeholder="筛选线路" value={search} onChange={event=>setSearch(event.target.value)}/>
      <select aria-label="历史线路" value={active??''} onChange={event=>chooseLine(event.target.value)}>
        <option value="">全部线路 · {groups.length}</option>
        {groups.filter(group=>group.name.includes(search.trim())||group.name===active).map(group=>
          <option key={group.name}>{group.name}</option>)}
      </select>
      <select aria-label="历史制式" value={networkType} onChange={event=>{
        setNetworkType(event.target.value as typeof networkType);chooseLine('')
      }}><option value="all">全部制式</option><option value="rail">国铁</option><option value="metro">城轨</option></select>
    </div>
    {pending?<small role="status">正在读取线路与分期…</small>:view==='history'?<>
      <div className="network-history-filters">
        <button className="primary compact" disabled={!timeline.length} onClick={()=>{
          if(playing){setPlaying(false);return}
          if(progress>=1)seek(0)
          setPlaying(true)
        }}>{playing?<Pause size={14}/>:<Play size={14}/>} {playing?'暂停':'播放'}</button>
        <strong>{dateLabels.get(frame.stage)||frame.date||'暂无日期'}</strong>
        <label><input type="checkbox" checked={follow} onChange={event=>setFollow(event.target.checked)}/>跟随线头</label>
        <select aria-label="播放总时长" value={speed} onChange={event=>setSpeed(Number(event.target.value))}>
          <option value={20}>20 秒</option><option value={40}>40 秒</option><option value={90}>90 秒</option>
        </select>
      </div>
      <input type="range" min={0} max={1} step={.001} aria-label="建设时间轴" disabled={!timeline.length}
        value={progress} onChange={event=>{setPlaying(false);seek(event.target.valueAsNumber)}}/>
      <div className="network-history-filters history-year-range">
        <input type="number" aria-label="起始年份" placeholder="起始年份" value={fromYear} onChange={e=>setFromYear(e.target.value)}/>
        <span>至</span><input type="number" aria-label="终止年份" placeholder="终止年份" value={toYear} onChange={e=>setToYear(e.target.value)}/>
        {(fromYear||toYear)&&<button className="secondary compact" onClick={()=>{setFromYear('');setToYear('')}}>清除</button>}
      </div>
      {!!timeline.length&&<select aria-label="跳到建设节点" value={frame.stage} onChange={event=>{setPlaying(false);seek(playback.seek(event.target.value,true))}}>
        {timeline.map(date=><option key={date} value={date}>{dateLabels.get(date)??date}</option>)}
      </select>}
      <div className="network-history-events">{rows.map((event,index)=><div key={index}>
        <strong>{event.line}</strong> {event.label} {externalUrl(event.reference)&&<a href={externalUrl(event.reference)} target="_blank" rel="noreferrer">来源</a>}
      </div>)}</div>
      <small>{timeline.length?'时间轴使用有日期的区段与里程碑。选「现状全部」可看其余轨道。':'当前线路只有现状资料。可切到现状或导入分期。'}</small>
    </>:<small>{!bounds&&!active?'全国现状使用主图图层。选择城市后可查看各线路。':
      hasTracks?`现状轨道与分期参考 · ${statusFeatures.features.length} 段`:'当前筛选无可绘制的区段。'}</small>}
    {shanghai&&view!=='operating'&&view!=='planned'&&preview.length>0&&
      <details open={!!active&&view==='construction'}><summary>2026 年上海市重大轨交工程 · {preview.length} 项</summary>
        <ul>{preview.map(name=><li key={name}>{name}</li>)}</ul>
        <a href={projectSource} target="_blank" rel="noreferrer">项目清单来源</a>
      </details>}
    {atlas?.truncated&&<small role="status">部分轨道或底图细节超出读取上限。可缩小范围查看。</small>}
    {activity&&<small role="status">{activity}</small>}
    <footer>
      {archiveSelected&&openLine&&<button className="secondary compact" onClick={()=>openLine(archiveSelected)}>线路档案</button>}
      <button className="secondary compact" onClick={importData}>导入分期</button>
      <button className="secondary compact" disabled={!dated.length} onClick={()=>exportVideo({
        lines:dated,atlas,bounds,title:active||scope,
      })}>导出动画</button>
    </footer>
  </section>
}
