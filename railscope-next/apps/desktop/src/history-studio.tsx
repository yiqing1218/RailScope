import { useEffect, useMemo, useRef, useState } from 'react'
import { Clapperboard, Download, Pause, Play, RotateCcw, X } from 'lucide-react'
import { api, type Boundary, type HistoryEntry, type LineHistory } from './api'
import { t } from './i18n'
import { dateAt, historyScene, historyTimeline, lifecycleKeys, lifecycleNames, ratioAt, type HistoryLine, type Timing } from './history-model'
import { historyColor, picture, recordBuildVideo, videoFormats, type PictureOptions } from './history-video'
import { downloadFile } from './presentation'

type Stored=Map<string,LineHistory|null>

export function HistoryStudio({snapshot,initialLine,close,importData}:{snapshot:string;initialLine?:string;close:()=>void;importData:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const canvas=useRef<HTMLCanvasElement>(null)
  const recorder=useRef<AbortController|null>(null)
  const current=useRef(0)
  const loaded=useRef<Stored>(new Map())
  const [entries,setEntries]=useState<HistoryEntry[]>()
  const [selection,setSelection]=useState<string[]>()
  const [cache,setCache]=useState<Stored>(new Map())
  const [requests,setRequests]=useState(0)
  const [boundary,setBoundary]=useState<Boundary|null>()
  const [showBoundary,setShowBoundary]=useState(true)
  const [error,setError]=useState('')
  const [sourceError,setSourceError]=useState('')
  const [progress,setProgress]=useState(0)
  const [playing,setPlaying]=useState(false)
  const [exporting,setExporting]=useState(false)
  const [message,setMessage]=useState('')
  const [from,setFrom]=useState('')
  const [to,setTo]=useState('')
  const [seconds,setSeconds]=useState(12)
  const [timing,setTiming]=useState<Timing>('phases')
  const [size,setSize]=useState<'landscape'|'portrait'>('landscape')
  const [quality,setQuality]=useState(720)
  const formats=useMemo(()=>videoFormats(),[])
  const [format,setFormat]=useState(formats[0]?.type??'')
  const [options,setOptions]=useState<PictureOptions>(()=>({
    title:t('上海地铁建设史'),dark:true,showLabels:true,showDate:true,showCredits:true,showLegend:true,
    showFuture:false,highlight:true,count:'open',visible:{operating:true,construction:true,planned:true,disused:false,unknown:false},
  }))
  const ids=selection??[]
  const lines=useMemo<HistoryLine[]>(()=>selection?.flatMap(id=>{
    const history=cache.get(id)
    return history?[{id,history,color:historyColor(history.color,Math.max(0,entries?.findIndex(entry=>entry.id===id)??0))}]:[]
  })??[],[cache,entries,selection])
  const allDates=useMemo(()=>lines.flatMap(line=>line.history.events.map(event=>event.date)).sort(),[lines])
  const start=from||allDates[0]||''
  const end=to||allDates.at(-1)||''
  const timeline=useMemo(()=>historyTimeline(lines,start,end),[lines,start,end])
  const date=dateAt(timeline,progress,timing)
  const scene=useMemo(()=>historyScene(lines,date,options.visible,options.count),[lines,date,options.visible,options.count])
  const missing=lines.reduce((count,line)=>count+line.history.missing_edges.length,0)
  const width=Math.round(size==='landscape'?quality*16/9:quality)
  const height=Math.round(size==='landscape'?quality:quality*16/9)
  const drawing=useRef<ReturnType<typeof picture>|undefined>(undefined)
  const rendering=useRef({date,progress})
  rendering.current={date,progress}
  const [drawingReady,setDrawingReady]=useState(false)
  const chosenFormat=formats.find(value=>value.type===format)
  const ready=!!timeline.length&&!!lines.length&&drawingReady&&requests===0
  const seek=(value:number)=>{current.current=value;setProgress(value)}

  useEffect(()=>{
    dialog.current?.showModal()
    return ()=>recorder.current?.abort()
  },[])
  useEffect(()=>{
    let active=true
    void api.metroHistories(snapshot).then(result=>{
      if(!active)return
      setEntries(result)
      const preferred=result.find(entry=>!!initialLine&&entry.aliases.includes(initialLine))
      setSelection(preferred?[preferred.id]:result.map(entry=>entry.id))
    }).catch(cause=>{if(active){setEntries([]);setSourceError(String(cause))}})
    return ()=>{active=false}
  },[snapshot,initialLine])
  useEffect(()=>{
    const missing=selection?.filter(id=>!loaded.current.has(id))??[]
    setRequests(missing.length)
    if(!missing.length)return
    let active=true
    void Promise.allSettled(missing.map(id=>api.lineHistory(snapshot,id))).then(results=>{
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
  },[snapshot,selection])
  useEffect(()=>{
    if(!showBoundary||boundary!==undefined)return
    let active=true
    void api.boundaryList(snapshot,'上海').then(async items=>{
      const city=items?.find(item=>item.level==='4'&&['上海市','上海'].includes(item.name))
      return city?api.boundary(snapshot,city.id):null
    }).then(shape=>{if(active)setBoundary(shape)})
      .catch(()=>{if(active)setBoundary(null)})
    return ()=>{active=false}
  },[snapshot,showBoundary,boundary])

  useEffect(()=>{
    setPlaying(false)
    seek(0)
  },[timeline])
  useEffect(()=>{
    const element=canvas.current
    if(!element)return
    try {
      drawing.current=picture(element,lines,showBoundary?boundary??undefined:undefined,options)
      drawing.current(rendering.current.date,rendering.current.progress)
      setDrawingReady(true)
    } catch(cause){setDrawingReady(false);setError(String(cause))}
  },[lines,options,showBoundary,boundary,width,height])
  useEffect(()=>drawing.current?.(date,progress),[date,progress])
  useEffect(()=>{
    if(!playing)return
    const start=performance.now()-current.current*seconds*1000
    let frame=0
    const update=(now:number)=>{
      const value=Math.min(1,(now-start)/(seconds*1000))
      seek(value)
      if(value<1)frame=requestAnimationFrame(update)
      else setPlaying(false)
    }
    frame=requestAnimationFrame(update)
    return ()=>cancelAnimationFrame(frame)
  },[playing,seconds])

  function record(){
    if(!ready||!chosenFormat||recorder.current)return
    setPlaying(false);setError('');setMessage('');setExporting(true);seek(0)
    const signal=new AbortController()
    recorder.current=signal
    void (async()=>{
      const output=document.createElement('canvas')
      output.width=width;output.height=height
      const draw=picture(output,lines,showBoundary?boundary??undefined:undefined,options)
      const blob=await recordBuildVideo(output,draw,timeline,timing,seconds,chosenFormat.type,signal.signal,seek)
      if(!signal.signal.aborted){
        downloadFile(blob,options.title||t('上海地铁建设史'),chosenFormat.extension)
        setMessage(t("{0} 视频已生成",chosenFormat.extension.toUpperCase()))
      }
    })().catch(cause=>{if(!signal.signal.aborted)setError(String(cause))})
      .finally(()=>{recorder.current=null;setExporting(false)})
  }
  const check=(key:'showLabels'|'showDate'|'showCredits'|'showLegend'|'showFuture'|'highlight',label:string)=>
    <label key={key}><input type="checkbox" checked={options[key]} onChange={event=>setOptions(old=>({...old,[key]:event.target.checked}))}/>{t(label)}</label>
  return <dialog ref={dialog} className="research-dialog build-studio" aria-label={t("建设动画")}
    onCancel={event=>{event.preventDefault();close()}}>
    <header className="research-head"><Clapperboard size={21}/><div><h2>{t("上海地铁建设动画")}</h2>
      <small>{snapshot} · {t("按公开记录回放建设阶段")}</small></div>
      <button className="icon framed" aria-label={t("关闭")} onClick={close}><X size={18}/></button></header>
    <div className="research-body studio-body">
      <div className="studio-stage">
        <div className="studio-screen" data-portrait={size==='portrait'}>
          <canvas ref={canvas} width={width} height={height} aria-label={t("建设动画预览")}/>
        </div>
        <div className="studio-timeline">
          <div className="figure-toolbar">
            <button className="primary" disabled={!ready||exporting} onClick={()=>{
              if(playing){setPlaying(false);return}
              if(progress>=1)seek(0)
              setPlaying(true)
            }}>{playing?<Pause size={14}/>:<Play size={14}/>} {t(playing?'暂停':'播放')}</button>
            <button className="icon framed" disabled={!ready||exporting} aria-label={t("回到开头")} onClick={()=>{setPlaying(false);seek(0)}}><RotateCcw size={15}/></button>
            <strong className="studio-date">{date||'—'}</strong>
            {options.count!=='none'&&ready&&<small>{t("{0} 条线路 · {1} 个分期",scene.networks,scene.sections)}</small>}
          </div>
          <input type="range" aria-label={t("建设时间轴")} aria-valuetext={date||undefined} min="0" max="1000"
            value={Math.round(progress*1000)} disabled={!ready||exporting}
            onChange={event=>{setPlaying(false);seek(Number(event.target.value)/1000)}}/>
          <div className="studio-range"><span>{start}</span><span>{end}</span></div>
          {timeline.length>0&&<label className="studio-events">{t("跳到阶段")} <select disabled={exporting} value={timeline.includes(date)?date:''}
            onChange={event=>{setPlaying(false);seek(ratioAt(timeline,event.target.value,timing))}}>
            <option value="" disabled>{t("选择日期")}</option>{timeline.map(day=><option key={day} value={day}>{day} · {
              lines.flatMap(line=>line.history.events.filter(event=>event.date===day).map(event=>event.name)).join(' / ').slice(0,110)||t("日期边界")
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
          <div className="studio-lines">{entries?.map(({id,name},index)=><label key={id}>
            <input type="checkbox" checked={ids.includes(id)} onChange={event=>setSelection(list=>event.target.checked?[...(list??[]),id]:(list??[]).filter(item=>item!==id))}/>
            <i style={{background:historyColor(cache.get(id)?.color,index)}}/>{name}
          </label>)}</div>
          {!!entries?.length&&<div className="ops-actions">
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
          <label className="studio-field">{t("视频标题")}<input maxLength={70} value={options.title}
            onChange={event=>setOptions(old=>({...old,title:event.target.value}))}/></label>
          <div className="studio-pair">
            <label>{t("主题")}<select value={options.dark?'dark':'light'} onChange={event=>setOptions(old=>({...old,dark:event.target.value==='dark'}))}>
              <option value="dark">{t("深色")}</option><option value="light">{t("浅色")}</option></select></label>
            <label>{t("统计口径")}<select value={options.count} onChange={event=>setOptions(old=>({...old,count:event.target.value as PictureOptions['count']}))}>
              <option value="open">{t("已开通分期")}</option><option value="visible">{t("可见分期")}</option><option value="none">{t("隐藏统计")}</option></select></label>
          </div>
          <div className="studio-checks">
            <label><input type="checkbox" checked={showBoundary} onChange={event=>setShowBoundary(event.target.checked)}/>{t("上海市界")}</label>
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
            <label>{t("播放节奏")}<select value={timing} onChange={event=>{setPlaying(false);setTiming(event.target.value as Timing);seek(0)}}>
              <option value="phases">{t("各阶段等时")}</option><option value="calendar">{t("按日历比例")}</option></select></label>
            <label>{t("总时长")}<select value={seconds} onChange={event=>setSeconds(Number(event.target.value))}>
              {[6,12,20,40,60].map(sec=><option key={sec} value={sec}>{sec} s</option>)}</select></label>
            <label>{t("画幅")}<select value={size} onChange={event=>setSize(event.target.value as typeof size)}>
              <option value="landscape">{t("横屏 16:9")}</option><option value="portrait">{t("竖屏 9:16")}</option></select></label>
            <label>{t("分辨率")}<select value={quality} onChange={event=>setQuality(Number(event.target.value))}>
              <option value={720}>720p</option><option value={1080}>1080p</option></select></label>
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
    </div>
  </dialog>
}
