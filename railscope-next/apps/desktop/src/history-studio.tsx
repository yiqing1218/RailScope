import { useEffect, useMemo, useRef, useState } from 'react'
import { Clapperboard, Download, Pause, Play, RotateCcw, X } from 'lucide-react'
import { api, type Boundary, type FocusStation, type HistoryEntry, type LineHistory,type MetroAtlas } from './api'
import {MetroBoard} from './metro-board'
import { t } from './i18n'
import { historyPlayback, historyScene, historyTimeline, lifecycleKeys, lifecycleNames, type HistoryLine, type Timing } from './history-model'
import { historyColor, picture, recordBuildVideo, videoFormats, type PictureOptions } from './history-video'
import { downloadFile,saveCanvas } from './presentation'
import type {HistoryExport} from './network-history'
import {urbanLinePaint,type UrbanPalette} from './urban-palette'

type Stored=Map<string,{history:LineHistory;stations:FocusStation[];color?:string}|null>

export function HistoryStudio({snapshot,initialLine,exported,palette,close,importData}:{snapshot:string;initialLine?:string;palette?:UrbanPalette;
  exported?:HistoryExport;close:()=>void;importData:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const canvas=useRef<HTMLCanvasElement>(null)
  const recorder=useRef<AbortController|null>(null)
  const current=useRef(0)
  const loaded=useRef<Stored>(new Map())
  const [search,setSearch]=useState('')
  const [entries,setEntries]=useState<HistoryEntry[]>()
  const [page,setPage]=useState<'history'|'construction'|'operating'>('history')
  const [atlas,setAtlas]=useState<MetroAtlas|null|undefined>(()=>exported?exported.atlas??null:undefined)
  const pending=useRef<string|null>(null)
  const [selection,setSelection]=useState<string[]>()
  const [cache,setCache]=useState<Stored>(new Map())
  const [requests,setRequests]=useState(0)
  const [boundary,setBoundary]=useState<Boundary|null>()
  const [showBoundary,setShowBoundary]=useState(true)
  const bounds=exported?.bounds
  const shanghaiBoundary=!exported||!!(bounds&&bounds[0]>=120.55&&bounds[1]>=30.45&&bounds[2]<=122.35&&bounds[3]<=32)
  const [error,setError]=useState('')
  const [sourceError,setSourceError]=useState('')
  const [progress,setProgress]=useState(0)
  const [playing,setPlaying]=useState(false)
  const [exporting,setExporting]=useState(false)
  const [message,setMessage]=useState('')
  const [from,setFrom]=useState(exported?.from??'')
  const [to,setTo]=useState(exported?.to??'')
  const [seconds,setSeconds]=useState(exported?.seconds??40)
  const [timing,setTiming]=useState<Timing>('phases')
  const [size,setSize]=useState<'landscape'|'portrait'>('landscape')
  const [quality,setQuality]=useState(720)
  const [fps,setFps]=useState(60)
  const formats=useMemo(()=>videoFormats(),[])
  const [format,setFormat]=useState(formats[0]?.type??'')
  const [options,setOptions]=useState<PictureOptions>(()=>({
    title:exported?.title??t('上海地铁建设史'),base:exported&&!exported.atlas?'grid':'city',dark:false,showLabels:true,showDate:true,showCredits:true,showLegend:true,
    showFuture:false,highlight:true,count:'open',visible:{operating:true,construction:true,planned:true,disused:false,unknown:false},
    reveal:'grow',followCamera:exported?.follow??true,showStations:true,direction:'connection',
  }))
  const ids=selection??[]
  const allLines=useMemo<HistoryLine[]>(()=>entries?.flatMap(({id},index)=>{
    const line=cache.get(id)
    if(!line)return []
    const paint=exported?undefined:urbanLinePaint(palette,line.history.name,'上海')
    const color=line.color??(paint?.origin==='snapshot'?paint.color:undefined)??line.history.color??paint?.color
    return [{id,...line,color:historyColor(color,index)}]
  })??[],[cache,entries,exported,palette])
  const lines=useMemo(()=>allLines.filter(line=>selection?.includes(line.id)),[allLines,selection])
  const allDates=useMemo(()=>lines.flatMap(line=>line.history.events.map(event=>event.date)).sort(),[lines])
  const start=from||allDates[0]||''
  const end=to||allDates.at(-1)||''
  const byDate=useMemo(()=>{
    const index=new Map<string,{line:HistoryLine;event:LineHistory['events'][number]}[]>()
    for(const line of lines)for(const event of line.history.events){
      const list=index.get(event.date)??[]
      list.push({line,event})
      index.set(event.date,list)
    }
    return index
  },[lines])
  const display=(day:string)=>byDate.get(day)?.map(({event})=>
    (event as {display_date?:string}).display_date??day).sort((a,b)=>b.length-a.length)[0]??day
  const timeline=useMemo(()=>historyTimeline(lines,start,end),[lines,start,end])
  const playback=useMemo(()=>historyPlayback(timeline,timing),[timeline,timing])
  const {date,stage}=playback.frame(progress)
  const scene=useMemo(()=>historyScene(lines,stage,options.visible,options.count),[lines,stage,options.visible,options.count])
  const missing=lines.reduce((count,line)=>count+line.history.missing_edges.length,0)
  const width=Math.round(size==='landscape'?quality*16/9:quality)
  const height=Math.round(size==='landscape'?quality:quality*16/9)
  const drawing=useRef<ReturnType<typeof picture>|undefined>(undefined)
  const [drawingReady,setDrawingReady]=useState(false)
  const chosenFormat=formats.find(value=>value.type===format)
  const ready=!!timeline.length&&!!lines.length&&drawingReady&&requests===0&&atlas!==undefined
  const seek=(value:number)=>{current.current=value;setProgress(value)}

  useEffect(()=>{
    dialog.current?.showModal()
    return ()=>recorder.current?.abort()
  },[])
  useEffect(()=>{
    if(exported)return
    let active=true
    void api.metroAtlas(snapshot).then(result=>{if(active)setAtlas(result)}).catch(()=>{if(active)setAtlas(null)})
    return ()=>{active=false}
  },[snapshot,exported])
  useEffect(()=>{
    if(exported){
      setEntries(exported.lines.map(line=>({id:line.id,name:line.history.name,aliases:[line.id]})))
      setSelection(exported.lines.map(line=>line.id))
      loaded.current=new Map(exported.lines.map(line=>[line.id,{history:line.history,stations:line.stations??[],color:line.color}]))
      setCache(loaded.current)
      return
    }
    let active=true
    void api.metroHistories(snapshot).then(result=>{
      if(!active)return
      setEntries(result)
      const preferred=result.find(entry=>!!initialLine&&entry.aliases.includes(initialLine))
      setSelection(preferred?[preferred.id]:result.map(entry=>entry.id))
    }).catch(cause=>{if(active){setEntries([]);setSourceError(String(cause))}})
    return ()=>{active=false}
  },[snapshot,initialLine,exported])
  useEffect(()=>{
    const missing=entries?.map(entry=>entry.id).filter(id=>!loaded.current.has(id))??[]
    setRequests(missing.length)
    if(!missing.length)return
    let active=true
    void Promise.allSettled(missing.map(async id=>{
      const aliases=entries?.find(entry=>entry.id===id)?.aliases??[id]
      const [history,stations]=await Promise.all([
        api.lineHistory(snapshot,id),
        api.focusStations(snapshot,aliases,[]).catch(()=>[]),
      ])
      return history?{history,stations}:null
    })).then(results=>{
      if(!active)return
      let unread=0
      results.forEach((result,index)=>{
        if(result.status==='fulfilled')loaded.current.set(missing[index],result.value)
        else unread++
      })
      setCache(new Map(loaded.current))
      setSourceError(unread?t("{0} 条线路暂时无法读取",unread):'')
      setRequests(0)
    })
    return ()=>{active=false}
  },[snapshot,entries])
  useEffect(()=>{
    if(!shanghaiBoundary||!showBoundary||boundary!==undefined)return
    let active=true
    void api.boundaryList(snapshot,'上海').then(async items=>{
      const city=items?.find(item=>item.level==='4'&&['上海市','上海'].includes(item.name))
      return city?api.boundary(snapshot,city.id):null
    }).then(shape=>{if(active)setBoundary(shape)})
      .catch(()=>{if(active)setBoundary(null)})
    return ()=>{active=false}
  },[snapshot,showBoundary,boundary,shanghaiBoundary])

  useEffect(()=>{
    if(pending.current&&timeline.includes(pending.current)){
      seek(playback.seek(pending.current));pending.current=null;setPlaying(true)
      return
    }
    setPlaying(false)
    seek(timeline.length?playback.seek(timeline[0],true):0)
  },[timeline,playback,page])
  useEffect(()=>{
    const element=canvas.current
    if(!element)return
    try {
      drawing.current=picture(element,lines,showBoundary?boundary??undefined:undefined,options,playback,atlas?.base)
      drawing.current(current.current)
      setDrawingReady(true)
    } catch(cause){setDrawingReady(false);setError(String(cause))}
  },[lines,options,showBoundary,boundary,width,height,playback,atlas,page])
  useEffect(()=>{if(!recorder.current&&!playing)drawing.current?.(progress)},[progress,playing])
  useEffect(()=>{
    if(!playing)return
    const start=performance.now()-current.current*seconds*1000
    let frame=0,last=0
    const update=(now:number)=>{
      const value=Math.min(1,(now-start)/(seconds*1000))
      current.current=value
      drawing.current?.(value)
      if(now-last>=100||value===1){setProgress(value);last=now}
      if(value<1)frame=requestAnimationFrame(update)
      else setPlaying(false)
    }
    frame=requestAnimationFrame(update)
    return ()=>cancelAnimationFrame(frame)
  },[playing,seconds])

  async function still(){
    setPlaying(false);setError('');setExporting(true)
    try{
      const image=document.createElement('canvas')
      image.width=size==='portrait'?2160:3840
      image.height=size==='portrait'?3840:2160
      picture(image,lines,showBoundary?boundary??undefined:undefined,options,playback,atlas?.base)(current.current)
      await saveCanvas(image,options.title+'-'+date)
    }catch(cause){setError(String(cause))}finally{setExporting(false)}
  }
  function record(){
    const output=canvas.current,draw=drawing.current
    if(!ready||!chosenFormat||recorder.current||!output||!draw)return
    setPlaying(false);setError('');setMessage('');setExporting(true);seek(0)
    const signal=new AbortController()
    recorder.current=signal
    void (async()=>{
      const blob=await recordBuildVideo(output,draw,seconds,chosenFormat.type,signal.signal,seek,fps)
      if(!signal.signal.aborted){
        downloadFile(blob,options.title||t('上海地铁建设史'),chosenFormat.extension)
        setMessage(t("{0} 视频已生成",chosenFormat.extension.toUpperCase()))
      }
    })().catch(cause=>{if(!signal.signal.aborted)setError(String(cause))})
      .finally(()=>{recorder.current=null;setExporting(false)})
  }
  const check=(key:'showLabels'|'showDate'|'showCredits'|'showLegend'|'showFuture'|'highlight'|'followCamera'|'showStations',label:string)=>
    <label key={key}><input type="checkbox" checked={options[key]} onChange={event=>setOptions(old=>({...old,[key]:event.target.checked}))}/>{t(label)}</label>
  return <dialog ref={dialog} className="research-dialog build-studio" aria-label={t("建设动画")}
    onCancel={event=>{event.preventDefault();close()}}>
    <header className="research-head"><Clapperboard size={21}/><div><h2>{exported?'导出建设动画':t("上海地铁建设动画")}</h2>
      <small>{snapshot} · {t("按公开记录回放建设阶段")}</small></div>
      {!exported&&<nav className="board-tabs">
        {(['history','construction','operating'] as const).map(key=><button key={key} disabled={exporting}
          aria-pressed={page===key} className="secondary compact" onClick={()=>{setPlaying(false);setPage(key)}}>
          {t(key==='history'?'历史演变':key==='construction'?'在建线路':'已开通线路')}</button>)}
      </nav>}
      <button className="icon framed" aria-label={t("关闭")} onClick={close}><X size={18}/></button></header>
    {page!=='history'?(atlas?<MetroBoard key={page} category={page} atlas={atlas} lines={allLines} palette={palette}
      replay={(id,date)=>{
        pending.current=date;setSelection([id]);setFrom('');setTo('')
        setOptions(old=>({...old,visible:{...old.visible,operating:true,construction:true}}))
        setPage('history')
      }}/>:<p className="research-body">{t(atlas===null?"当前快照无法加载轨道图层":"正在加载区段几何…")}</p>):
    <div className="research-body studio-body">
      <div className="studio-stage">
        <div className="studio-screen" data-portrait={size==='portrait'}>
          <canvas ref={canvas} width={width} height={height} aria-label={t("建设动画预览")}/>
        </div>
        <div className="studio-timeline">
          <div className="figure-toolbar">
            <button className="primary" disabled={!ready||exporting} onClick={()=>{
              if(playing){setPlaying(false);return}
              if(progress>=1||stage===timeline[0]&&playback.frame(progress).growth>=.999)seek(0)
              setPlaying(true)
            }}>{playing?<Pause size={14}/>:<Play size={14}/>} {t(playing?'暂停':'播放')}</button>
            <button className="icon framed" disabled={!ready||exporting} aria-label={t("回到开头")} onClick={()=>{setPlaying(false);seek(0)}}><RotateCcw size={15}/></button>
            <strong className="studio-date">{display(date)||'—'}</strong>
            {options.count!=='none'&&ready&&<small>{t(options.count==='open'?'已开通分期':'可见分期')} · {t("{0} 条线路 · {1} 个分期",scene.networks,scene.sections)}</small>}
            <button className="secondary compact" disabled={!ready||exporting} onClick={()=>void still()}>{t("渲染当前帧 4K")}</button>
          </div>
          <input type="range" aria-label={t("建设时间轴")} aria-valuetext={date||undefined} min="0" max="1000"
            value={Math.round(progress*1000)} disabled={!ready||exporting}
            onChange={event=>{setPlaying(false);seek(Number(event.target.value)/1000)}}/>
          <div className="studio-range"><span>{start}</span><span>{end}</span></div>
          <div className="phase-strip">{timeline.map(day=>{
            const changes=byDate.get(day)??[]
            if(!changes.length)return null
            return <button key={day} aria-pressed={stage===day} disabled={exporting} onClick={()=>{
              setPlaying(false);seek(playback.seek(day))
            }}><time>{display(day)}</time>{changes.map(({line,event},i)=><span key={i} style={{borderColor:line.color}}>{event.name}</span>)}</button>
          })}</div>
          {timeline.length>0&&<label className="studio-events">{t("跳到阶段")} <select disabled={exporting} value={stage}
            onChange={event=>{setPlaying(false);seek(playback.seek(event.target.value))}}>
            <option value="" disabled>{t("选择日期")}</option>{timeline.map(day=><option key={day} value={day}>{display(day)} · {
              byDate.get(day)?.map(({event})=>event.name).join(' / ').slice(0,110)||t("日期边界")
            }</option>)}
          </select></label>}
          {!!scene.changes.length&&<ul className="studio-sources">{scene.changes.map(({id,line,event,source})=><li key={id}>
            <span>{line} · {event.name}</span>
            {source&&<small title={source.reference}>{t("来源")} · {source.reference} · {source.version} · {
              t(source.verification_status==='automatic_reference'?'自动参考':source.verification_status)
            }</small>}
          </li>)}</ul>}
          {!entries&&!sourceError&&<p className="muted" role="status">{t("正在查询线路历史…")}</p>}
          {!!requests&&<p className="muted" role="status">{t("正在加载区段几何…")}</p>}
          {start&&end&&start>end&&<p className="error-text" role="alert">{t("起始日期须早于或等于结束日期。")}</p>}
          {!!missing&&<p role="status" className="muted">{t("{0} 个区段引用在当前快照中缺失",missing)}</p>}
          {!!sourceError&&<p role="alert" className="error-text">{sourceError}</p>}
          {entries?.length===0&&<p className="muted">{t("当前快照暂无可用的上海地铁区段历史。")}</p>}
          {entries&&entries.length>0&&ids.length===0&&<p className="muted">{t("选择至少一条线路。")}</p>}
          {error&&<p role="alert" className="error-text">{error}</p>}
          {message&&<p role="status" className="success">{message}</p>}
        </div>
      </div>
      <div className="studio-controls">
        <fieldset disabled={exporting}><legend>{t("线路与日期")}</legend>
          {(entries?.length??0)>10&&<input aria-label="筛选导出线路" placeholder="查找城市或线路" value={search} onChange={e=>setSearch(e.target.value)}/>}
          <div className="studio-lines">{entries?.map(({id,name},index)=>name.includes(search.trim())&&<label key={id}>
            <input type="checkbox" checked={ids.includes(id)} onChange={event=>setSelection(list=>event.target.checked?[...(list??[]),id]:(list??[]).filter(item=>item!==id))}/>
            <i style={{background:historyColor(cache.get(id)?.history.color,index)}}/>{name}
          </label>)}</div>
          {!!entries?.length&&<div className="ops-actions">
            {search.trim()&&<button className="secondary compact" onClick={()=>setSelection(entries.filter(e=>e.name.includes(search.trim())).map(e=>e.id))}>仅选匹配</button>}
            <button className="secondary compact" onClick={()=>setSelection(entries.map(entry=>entry.id))}>{t("全选")}</button>
            <button className="secondary compact" onClick={()=>setSelection([])}>{t("清空")}</button>
          </div>}
          <button className="secondary compact" onClick={importData}>{t("导入线路分期")}</button>
          <div className="studio-pair">
            <label>{t("起始日期")}<input type="date" value={from||start} onChange={event=>setFrom(event.target.value)}/></label>
            <label>{t("结束日期")}<input type="date" value={to||end} onChange={event=>setTo(event.target.value)}/></label>
          </div>
          {(from||to)&&<button className="secondary compact" onClick={()=>{setFrom('');setTo('')}}>{t("还原日期范围")}</button>}
        </fieldset>
        <fieldset disabled={exporting}><legend>{t("画面与统计")}</legend>
          <label className="studio-field">{t("动画底图")}<select value={options.base}
            onChange={event=>setOptions(old=>({...old,base:event.target.value as PictureOptions['base']}))}>
            <option value="city">{t("街路与水系")}</option><option value="water">{t("水系留白")}</option>
            <option value="grid">{t("制图网格")}</option><option value="plain">{t("纯色")}</option>
          </select></label>
          {atlas!==undefined&&!atlas?.base.length&&['city','water'].includes(options.base)&&<small>{t("缺少地理参考，使用纯色背景。")}</small>}
          <label className="studio-field">{t("视频标题")}<input maxLength={70} value={options.title}
            onChange={event=>setOptions(old=>({...old,title:event.target.value}))}/></label>
          <div className="studio-pair">
            <label>{t("主题")}<select value={options.dark?'dark':'light'} onChange={event=>setOptions(old=>({...old,dark:event.target.value==='dark'}))}>
              <option value="dark">{t("深色")}</option><option value="light">{t("浅色")}</option></select></label>
            <label>{t("统计口径")}<select value={options.count} onChange={event=>setOptions(old=>({...old,count:event.target.value as PictureOptions['count']}))}>
              <option value="open">{t("已开通分期")}</option><option value="visible">{t("可见分期")}</option><option value="none">{t("隐藏统计")}</option></select></label>
          </div>
          <div className="studio-checks">
            {shanghaiBoundary&&<label><input type="checkbox" checked={showBoundary} onChange={event=>setShowBoundary(event.target.checked)}/>{t("上海市界")}</label>}
            {check('showFuture','后续走向')}{check('highlight','高亮新阶段')}{check('showLabels','线路与阶段文字')}
            {check('showDate','日期')}{check('showLegend','图例')}{check('showCredits','快照与来源说明')}
          </div>
          <div className="studio-checks" aria-label={t("显示阶段")}>{lifecycleKeys.map(status=><label key={status}>
            <input type="checkbox" checked={options.visible[status]} onChange={event=>setOptions(old=>({...old,visible:{...old.visible,[status]:event.target.checked}}))}/>{t(lifecycleNames[status])}
          </label>)}</div>
          <small>{t("统计按线路、分期去重，仅计有区段几何的记录。")}</small>
        </fieldset>
        <fieldset disabled={exporting}><legend>{t("播放与视频")}</legend>
          <div className="studio-pair">
            <label>{t("区段呈现")}<select value={options.reveal} onChange={event=>{
              const reveal=event.target.value as PictureOptions['reveal']
              setOptions(old=>({...old,reveal}))
            }}>
              <option value="grow">{t("沿轨道逐段绘制")}</option><option value="staged">{t("整段出现")}</option>
            </select></label>
            {options.reveal==='grow'&&<label>{t("描画方向")}<select value={options.direction} onChange={event=>{
              const direction=event.target.value as PictureOptions['direction']
              setOptions(old=>({...old,direction}))
            }}>
              <option value="connection">{t("接轨端优先")}</option><option value="reverse">{t("反向")}</option>
            </select></label>}
          </div>
          {options.reveal==='grow'&&<>
            <div className="studio-checks">{check('followCamera','跟随线头')}{check('showStations','沿线参考站点')}</div>
            <small>{t("阶段内的描画进度是动画表现。站名使用现状位置参考。")}</small>
          </>}
          <div className="studio-pair">
            <label>{t("播放节奏")}<select value={timing} onChange={event=>{setPlaying(false);setTiming(event.target.value as Timing);seek(0)}}>
              <option value="phases">{t("各阶段等时")}</option><option value="calendar">{t("按日期间隔")}</option></select></label>
            <label>{t("总时长")}<select value={seconds} onChange={event=>setSeconds(Number(event.target.value))}>
              {[6,12,20,40,60,90,120,180,300].map(sec=><option key={sec} value={sec}>{sec} s</option>)}</select></label>
            <label>{t("画幅")}<select value={size} onChange={event=>setSize(event.target.value as typeof size)}>
              <option value="landscape">{t("横屏 16:9")}</option><option value="portrait">{t("竖屏 9:16")}</option></select></label>
            <label>{t("分辨率")}<select value={quality} onChange={event=>setQuality(Number(event.target.value))}>
              <option value={720}>720p</option><option value={1080}>1080p</option></select></label>
            <label>{t("视频帧率")}<select value={fps} onChange={event=>setFps(Number(event.target.value))}>
              <option value={60}>60 fps</option><option value={30}>30 fps</option></select></label>
          </div>
          <label className="studio-field">{t("视频格式")}<select value={format} onChange={event=>setFormat(event.target.value)} disabled={!formats.length}>
            {!formats.length&&<option value="">{t("当前环境不支持视频编码")}</option>}
            {formats.map(item=><option value={item.type} key={item.type}>{item.extension.toUpperCase()}</option>)}
          </select></label>
          <button className="primary" disabled={!ready||!chosenFormat} onClick={record}><Download size={15}/>{t("导出视频")}</button>
        </fieldset>
        {exporting&&<div className="figure-toolbar">
          <progress aria-label={t("录制进度")} value={progress} max={1}/><button className="secondary compact" onClick={()=>recorder.current?.abort()}>{t("取消导出")}</button>
        </div>}
      </div>
    </div>}
  </dialog>
}
