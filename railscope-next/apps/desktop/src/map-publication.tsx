import type { FeatureCollection, MultiPolygon, Polygon, Position } from 'geojson'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type AdminBoundary, type Bounds, type LineHistory, type MapStationLabel, type Pack } from './api'
import { t } from './i18n'
import type { MapController } from './map'
import type { Visibility } from './layers'
import { eventsByEdge } from './history-model'
import { downloadFile,saveCanvas } from './presentation'

type Polygons = Position[][][]

function boundaryPolygons(value: unknown): Polygons {
  if (!value || typeof value !== 'object' || !('type' in value)) return []
  if (value.type === 'Feature' && 'geometry' in value) return boundaryPolygons(value.geometry)
  if (value.type === 'FeatureCollection' && 'features' in value && Array.isArray(value.features)) {
    return value.features.flatMap(boundaryPolygons)
  }
  if (!['Polygon','MultiPolygon'].includes(String(value.type)) || !('coordinates' in value)) return []
  const rings = value.type === 'Polygon' ? [(value as Polygon).coordinates] : (value as MultiPolygon).coordinates
  if (!Array.isArray(rings) || !rings.length || !rings.every(polygon =>
    Array.isArray(polygon) && polygon.length > 0 && polygon.every(ring =>
      Array.isArray(ring) && ring.length >= 4 && ring.every(point =>
        Array.isArray(point) && Number.isFinite(point[0]) && Math.abs(point[0]) <= 180 &&
        Number.isFinite(point[1]) && Math.abs(point[1]) <= 85) &&
      ring[0][0] === ring.at(-1)?.[0] && ring[0][1] === ring.at(-1)?.[1]))) {
    throw new Error(t("边界须使用闭合的 WGS84 GeoJSON 多边形"))
  }
  return rings
}

function geographicBounds(points: Iterable<Position>): Bounds {
  const box: Bounds = [180,85,-180,-85]
  for (const [x,y] of points) {
    box[0]=Math.min(box[0],x)
    box[1]=Math.min(box[1],y)
    box[2]=Math.max(box[2],x)
    box[3]=Math.max(box[3],y)
  }
  if(box[0]>=box[2]||box[1]>=box[3])throw new Error(t("可用的地图范围为空"))
  return box
}

function frame(map: MapController, draw: (source: HTMLCanvasElement) => void, signal?: AbortSignal) {
  return new Promise<void>((resolve,reject)=>{
    if(signal?.aborted){reject(signal.reason);return}
    const target=map.map
    function cleanup(){
      window.clearTimeout(timer)
      target.off('idle',render)
      signal?.removeEventListener('abort',cancel)
    }
    function render(){
      cleanup()
      try {draw(target.getCanvas());resolve()} catch(error){reject(error)}
    }
    function cancel(){cleanup();reject(signal?.reason)}
    const timer=window.setTimeout(()=>{
      cleanup();reject(new Error(t("地图渲染超时，请检查底图连接或缩小范围")))
    },15000)
    signal?.addEventListener('abort',cancel,{once:true})
    target.once('idle',render)
    target.triggerRepaint()
  })
}

function canvas2d(width:number,height:number) {
  const canvas=document.createElement('canvas')
  canvas.width=width
  canvas.height=height
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error(t("无法创建出图画布"))
  return {canvas,ctx}
}

function drawScale(ctx:CanvasRenderingContext2D, map: MapController, x:number,y:number,scale:number) {
  const bounds=map.map.getCanvas()
  const width=Math.min(100,bounds.clientWidth/4)
  const start=map.map.unproject([0,bounds.clientHeight/2])
  const end=map.map.unproject([width,bounds.clientHeight/2])
  const meters=start.distanceTo(end)
  if(!Number.isFinite(meters)||meters<=0)return
  const base=10**Math.floor(Math.log10(meters))
  const length=([5,2,1].find(n=>base*n<=meters)??1)*base
  const bar=length/meters*width*scale
  ctx.fillRect(x,y,bar,2)
  ctx.fillRect(x,y-5,2,7)
  ctx.fillRect(x+bar-2,y-5,2,7)
  ctx.font='12px Microsoft YaHei UI'
  ctx.fillText(length>=1000?`${length/1000} km`:`${length} m`,x,y-9)
}

async function exportBoundary(map:MapController, polygons:Polygons,title:string,pack:Pack,visibility:Visibility) {
  const camera={center:map.map.getCenter(),zoom:map.map.getZoom(),bearing:map.map.getBearing(),pitch:map.map.getPitch()}
  const [w,s,e,n]=geographicBounds(polygons.flat(2))
  const box=map.map.cameraForBounds([[w,s],[e,n]],{padding:24})
  if(!box)throw new Error(t("边界无法放入当前地图"))
  const eligible=(key:keyof Visibility)=>visibility[key]&&map.allowsLayer(key)
  const wantsStations=eligible('railStationNames')||eligible('metroStationNames')
  const stationLabels:MapStationLabel[]=wantsStations&&(box.zoom??map.map.getZoom())<9?await api.exportStationLabels(pack.snapshot,[w,s,e,n]):[]
  map.map.jumpTo({...box,bearing:0,pitch:0,padding:{top:0,bottom:0,left:0,right:0}})
  try {
    let output:HTMLCanvasElement|undefined
    await frame(map,source=>{
      const ratio=source.width/source.clientWidth
      const projected=polygons.map(polygon=>polygon.map(ring=>ring.map(([lng,lat])=>map.map.project([lng,lat]))))
      const pts=projected.flat(2)
      const crop=pts.reduce((box,{x,y})=>[Math.min(box[0],x),Math.min(box[1],y),Math.max(box[2],x),Math.max(box[3],y)],
        [Infinity,Infinity,-Infinity,-Infinity])
      const x0=Math.max(0,Math.floor(crop[0]*ratio)-4),y0=Math.max(0,Math.floor(crop[1]*ratio)-4)
      const width=Math.min(source.width-x0,Math.ceil(crop[2]*ratio)-x0+4)
      const height=Math.min(source.height-y0,Math.ceil(crop[3]*ratio)-y0+4)
      if(width<=0||height<=0)throw new Error(t("边界未进入地图范围"))
      const credit=map.basemapCredit()
      const pad=30, top=70
      const {canvas,ctx}=canvas2d(Math.max(460,width+pad*2),height+top+(credit?88:72))
      const {canvas:layer,ctx:mapContext}=canvas2d(width,height)
      const {canvas:mask,ctx:maskContext}=canvas2d(width,height)
      const paths=projected.map(rings=>{
        const path=new Path2D()
        for(const ring of rings){
          ring.forEach(({x,y},i)=>i?path.lineTo(x*ratio-x0,y*ratio-y0):path.moveTo(x*ratio-x0,y*ratio-y0))
          path.closePath()
        }
        return path
      })
      for(const path of paths)maskContext.fill(path,'evenodd')
      mapContext.drawImage(source,x0,y0,width,height,0,0,width,height)
      const occupied:[number,number,number,number][]=[]
      mapContext.font='12px Microsoft YaHei UI'
      mapContext.textBaseline='middle'
      for(const {name,mode,point} of stationLabels){
        if(mode==='rail'?!eligible('railStationNames'):!eligible('metroStationNames'))continue
        const anchor=map.map.project(point)
        const x=anchor.x*ratio-x0,y=anchor.y*ratio-y0
        if(x<2||y<8||x>=width-2||y>=height-8||!paths.some(path=>maskContext.isPointInPath(path,x,y,'evenodd')))continue
        const length=mapContext.measureText(name).width
        const label=[x+5,y-7,x+8+length,y+7] as [number,number,number,number]
        if(label[2]>width||occupied.some(([a,b,c,d])=>a<label[2]&&b<label[3]&&c>label[0]&&d>label[1]))continue
        occupied.push(label)
        mapContext.fillStyle=mode==='rail'?'#314c65':'#007e7b'
        mapContext.beginPath();mapContext.arc(x,y,2.6,0,2*Math.PI);mapContext.fill()
        mapContext.strokeStyle='#fff';mapContext.lineWidth=2.5
        mapContext.strokeText(name,x+5,y);mapContext.fillText(name,x+5,y)
      }
      mapContext.globalCompositeOperation='destination-in'
      mapContext.drawImage(mask,0,0)
      mapContext.globalCompositeOperation='source-over'
      mapContext.strokeStyle='#34445d'
      mapContext.lineWidth=1.7
      for(const path of paths)mapContext.stroke(path)
      ctx.fillStyle='#f7f6f1';ctx.fillRect(0,0,canvas.width,canvas.height)
      ctx.drawImage(layer,(canvas.width-width)/2,top)
      ctx.fillStyle='#192c43';ctx.font='bold 27px Microsoft YaHei UI';ctx.fillText(title,pad,42,canvas.width-75)
      ctx.font='bold 16px Microsoft YaHei UI';ctx.fillText('↑ N',canvas.width-56,43)
      drawScale(ctx,map,pad,canvas.height-40,ratio)
      const legend = [
        {name:t("运营"),color:'#b95843',on:eligible('rail')||eligible('metro')||eligible('localRail')},
        {name:t("在建"),color:'#b77822',on:eligible('railConstruction')||eligible('metroConstruction')||eligible('localConstruction')||eligible('roadConstruction')},
        {name:t("规划"),color:'#8a68b3',on:eligible('railPlanned')||eligible('metroPlanned')||eligible('localPlanned')||eligible('roadPlanned')},
      ].filter(item=>item.on)
      ctx.font='13px Microsoft YaHei UI'
      let legendX=canvas.width-pad
      for(const item of legend.reverse()){
        legendX-=ctx.measureText(item.name).width+29
        ctx.fillStyle=item.color;ctx.fillText(item.name,legendX+19,canvas.height-36)
        ctx.fillRect(legendX,canvas.height-42,13,2)
      }
      ctx.fillStyle='#192c43'
      ctx.font='12px Microsoft YaHei UI'
      ctx.fillText(`${pack.snapshot} · © OpenStreetMap contributors · ODbL${pack.basemap?' · Natural Earth':''}`,pad,canvas.height-(credit?30:15),canvas.width-pad*2)
      if(credit)ctx.fillText(credit,pad,canvas.height-13,canvas.width-pad*2)
      output=canvas
    })
    if(!output)throw new Error(t("未生成导出图"))
    const image:Blob|null=await new Promise(resolve=>output!.toBlob(resolve,'image/png'))
    if(!image)throw new Error(t("PNG 导出失败"))
    downloadFile(image,title,'png')
  } finally {
    map.map.jumpTo(camera)
  }
}

async function renderMap(map:MapController,pack:Pack,side:number){
  const view=map.map,previous=view.getPixelRatio()
  const canvas=view.getCanvas()
  const scale=side/Math.max(canvas.clientWidth,canvas.clientHeight)
  let image:HTMLCanvasElement|undefined
  try{
    view.setPixelRatio(scale)
    await frame(map,source=>{
      if(Math.max(source.width,source.height)<side-2)throw new Error(t("设备画布尺寸不足，请降低出图分辨率。"))
      const size=side/192
      const credit=map.basemapCredit()
      const output=canvas2d(source.width,source.height+Math.ceil(size*(credit?3.8:2.4)))
      const ctx=output.ctx
      ctx.drawImage(source,0,0)
      ctx.fillStyle='#f5f7fa';ctx.fillRect(0,source.height,source.width,output.canvas.height-source.height)
      ctx.font=size+'px Microsoft YaHei UI';ctx.fillStyle='#20394a'
      ctx.fillText(pack.snapshot+' · © OpenStreetMap contributors · ODbL'+(pack.basemap?' · Natural Earth':''),size,source.height+1.55*size,source.width-2*size)
      if(credit)ctx.fillText(credit,size,source.height+2.95*size,source.width-2*size)
      image=output.canvas
    })
  }finally{view.setPixelRatio(previous)}
  if(image)await saveCanvas(image,t("铁路交通图")+'-'+side)
}

export function BoundaryExport({map,pack,visibility}:{map?:MapController;pack:Pack;visibility:Visibility}) {
  const [side,setSide]=useState(3840)
  const [open,setOpen]=useState(false)
  const [query,setQuery]=useState('')
  const [matches,setMatches]=useState<AdminBoundary[]|null>(null)
  const [selected,setSelected]=useState('')
  const [polygons,setPolygons]=useState<Polygons>([])
  const [title,setTitle]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!open)return
    let cancelled=false
    const timer=window.setTimeout(()=>void api.boundaryList(pack.snapshot,query).then(items=>{
      if(!cancelled)setMatches(items)
    }).catch(error=>{if(!cancelled)setError(String(error))}),180)
    return ()=>{cancelled=true;window.clearTimeout(timer)}
  },[open,query,pack.snapshot])
  async function choose(item:AdminBoundary){
    setSelected(String(item.id));setBusy(true);setError('');setPolygons([])
    try{
      const shape=boundaryPolygons(await api.boundary(pack.snapshot,item.id))
      if(!shape.length)throw new Error(t("没有可用的边界多边形"))
      setPolygons(shape);setTitle(t("{0}铁路交通图",item.name))
    }catch(error){setError(String(error))}
    finally{setBusy(false)}
  }
  async function upload(file:File){
    setSelected('');setBusy(true);setError('');setPolygons([])
    try{
      if(file.size>16*1024*1024)throw new Error(t("边界文件超过 16 MiB"))
      const shape=boundaryPolygons(JSON.parse(await file.text()))
      if(!shape.length)throw new Error(t("没有可用的边界多边形"))
      setPolygons(shape);setTitle(file.name.replace(/\.(geo)?json$/i,''))
    }catch(error){setError(String(error))}
    finally{setBusy(false)}
  }
  return <details className="view-settings" onToggle={event=>setOpen(event.currentTarget.open)}><summary>{t("渲染出图")}</summary>
    <div className="publication-panel">
      <label>{t("地图长边")}<select value={side} onChange={event=>setSide(+event.target.value)}>
        {[2560,3840,5760].map(px=><option key={px} value={px}>{px} px</option>)}
      </select></label>
      <button className="primary compact" disabled={!map||busy} onClick={()=>{
        if(!map)return
        setBusy(true);setError('')
        void renderMap(map,pack,side).catch(error=>setError(String(error))).finally(()=>setBusy(false))
      }}>{t("渲染当前地图 PNG")}</button>
      <strong>{t("边界出图")}</strong>
      <label>{t("行政区")}<input value={query} maxLength={80} onChange={event=>setQuery(event.target.value)} placeholder={t("输入省、市或区县名称")}/></label>
      {matches&&<select aria-label={t("行政区边界")} disabled={busy} value={selected} onChange={event=>{
        const item=matches.find(item=>String(item.id)===event.target.value);if(item)void choose(item)
      }}><option value="">{t("选择边界")}</option>{matches.map(item=><option value={item.id} key={item.id}>{item.name}</option>)}</select>}
      <label>{t("加载边界 GeoJSON")}<input disabled={busy} type="file" accept=".geojson,.json" onChange={event=>{
        const file=event.target.files?.[0];event.target.value='';if(file)void upload(file)
      }}/></label>
      <label>{t("图名")}<input maxLength={80} value={title} onChange={event=>setTitle(event.target.value)}/></label>
      <button className="secondary compact" disabled={!map||!polygons.length||!title.trim()||busy} onClick={()=>{
        if(!map)return
        setBusy(true);setError('')
        void exportBoundary(map,polygons,title.trim(),pack,visibility).catch(error=>setError(String(error))).finally(()=>setBusy(false))
      }}>{busy?t("正在准备出图…"):t("导出边界内 PNG")}</button>
      {error&&<small role="alert" className="error-text">{error}</small>}
    </div>
  </details>
}

export function historyFrame(history:LineHistory, date:string):FeatureCollection {
  return {type:'FeatureCollection',features:[...eventsByEdge(history,date)].map(([id,event])=>({
    type:'Feature',id,geometry:history.edges[id],properties:{status:event.status},
  }))}
}

function historyBounds(history:LineHistory) {
  return geographicBounds(Object.values(history.edges).flatMap(shape=>
    shape.type==='LineString'?shape.coordinates:shape.type==='MultiLineString'?shape.coordinates.flat():[]))
}

async function recordHistory(map:MapController,history:LineHistory,signal:AbortSignal,setStep:(index:number)=>void) {
  const mime=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(type=>MediaRecorder.isTypeSupported(type))
  if(!mime)throw new Error(t("当前环境不支持 WebM 录制"))
  const source=map.map.getCanvas()
  const width=Math.max(480,Math.min(1280,source.width))
  const height=Math.ceil(Math.max(240,width*source.height/source.width)/2)*2
  const {canvas,ctx}=canvas2d(width+width%2,height)
  const stream=canvas.captureStream(0)
  const track=stream.getVideoTracks()[0] as CanvasCaptureMediaStreamTrack
  let recorder:MediaRecorder|undefined
  try {
    recorder=new MediaRecorder(stream,{mimeType:mime})
    const chunks:Blob[]=[]
    const result=new Promise<Blob>((resolve,reject)=>{
      recorder!.ondataavailable=event=>{if(event.data.size)chunks.push(event.data)}
      recorder!.onerror=reject
      recorder!.onstop=()=>resolve(new Blob(chunks,{type:mime}))
    })
    void result.catch(()=>{})
    recorder.start()
    for(const [index,event] of history.events.entries()){
      signal.throwIfAborted()
      setStep(index)
      map.setHistory(historyFrame(history,event.date))
      await frame(map, image=>{
        ctx.drawImage(image,0,0,canvas.width,canvas.height)
        ctx.fillStyle='#172b40'
        ctx.fillRect(0,0,canvas.width,76)
        ctx.fillStyle='#fff'
        ctx.font='bold 24px Microsoft YaHei UI'
        ctx.fillText(history.name,18,32,canvas.width-36)
        ctx.font='16px Microsoft YaHei UI'
        ctx.fillText(`${event.date} · ${event.name}`,18,59,canvas.width-36)
        const providerCredit=map.basemapCredit()
        const footerHeight=providerCredit?42:26
        ctx.fillStyle='#172b40';ctx.fillRect(0,canvas.height-footerHeight,canvas.width,footerHeight)
        ctx.fillStyle='#fff';ctx.font='11px Microsoft YaHei UI'
        const provenance=event.source??history.source
        const credit=provenance?`${provenance.reference} · ${provenance.version} · `:''
        ctx.fillText(`${credit}${history.snapshot} · © OpenStreetMap contributors`,12,canvas.height-(providerCredit?25:9),canvas.width-24)
        if(providerCredit)ctx.fillText(providerCredit,12,canvas.height-9,canvas.width-24)
        track.requestFrame()
      },signal)
      await new Promise<void>((resolve,reject)=>{
        const cancel=()=>{window.clearTimeout(timer);reject(signal.reason)}
        const timer=window.setTimeout(()=>{
          signal.removeEventListener('abort',cancel)
          track.requestFrame()
          resolve()
        },900)
        if(signal.aborted)cancel()
        else signal.addEventListener('abort',cancel,{once:true})
      })
    }
    recorder.stop()
    const blob=await result
    if(!blob.size)throw new Error(t("录制结果为空"))
    return blob
  } finally {
    if(recorder?.state==='recording')recorder.stop()
    stream.getTracks().forEach(track=>track.stop())
  }
}

export function HistoryPanel({map,snapshot,lineId}:{map?:MapController;snapshot:string;lineId:string}) {
  const [history,setHistory]=useState<LineHistory|null>()
  const [step,setStep]=useState(0)
  const [opened,setOpened]=useState(false)
  const [playing,setPlaying]=useState(false)
  const [recording,setRecording]=useState(false)
  const [error,setError]=useState('')
  const recorder=useRef<AbortController|null>(null)
  const max=(history?.events.length??1)-1
  const event=history?.events[step]
  const provenance=event?.source??history?.source
  const data=useMemo(()=>history&&event?historyFrame(history,event.date):null,[history,event])
  useEffect(()=>{
    let disposed=false
    if(opened)void api.lineHistory(snapshot,lineId).then(result=>{if(!disposed)setHistory(result)})
      .catch(error=>{if(!disposed)setError(String(error))})
    return ()=>{disposed=true}
  },[snapshot,lineId,opened])
  useEffect(()=>()=>{recorder.current?.abort();map?.setHistory(null)},[map])
  useEffect(()=>{
    if(!recording)map?.setHistory(opened?data:null)
  },[map,data,opened,recording])
  useEffect(()=>{
    if(!opened||!history||!map)return
    try{map.fit(historyBounds(history),13)}catch(error){setError(String(error))}
  },[opened,history,map])
  useEffect(()=>{
    if(!playing||!opened)return
    if(step>=max){setPlaying(false);return}
    const timer=window.setTimeout(()=>setStep(value=>value+1),950)
    return ()=>window.clearTimeout(timer)
  },[playing,opened,step,max])
  function record(){
    if(!map||!history)return
    setPlaying(false);setRecording(true);setError('')
    const controller=new AbortController()
    recorder.current=controller
    void recordHistory(map,history,controller.signal,setStep).then(blob=>{
      if(!controller.signal.aborted)downloadFile(blob,history.name+'建设历史','webm')
    }).catch(error=>{if(!controller.signal.aborted)setError(String(error))}).finally(()=>{
      if(!controller.signal.aborted)setRecording(false)
    })
  }
  return <details className="view-settings" onToggle={event=>{
    setOpened(event.currentTarget.open)
    if(!event.currentTarget.open){setPlaying(false);recorder.current?.abort();setRecording(false)}
  }}><summary>{t("建设历史")}</summary>
    <div className="publication-panel">
      {history===null&&<small>{t("该线路暂无带日期和物理区段的建设记录")}</small>}
      {history===undefined&&!error&&<small>{t("正在查询线路历史…")}</small>}
      {history&&event&&<>
        <strong>{history.name}</strong>
        <input aria-label={t("历史时间轴")} type="range" min="0" max={max} value={step} disabled={recording}
          onChange={e=>{setPlaying(false);setStep(Number(e.target.value))}}/>
        <label>{t("建设阶段")}<select value={step} disabled={recording} onChange={e=>{setPlaying(false);setStep(Number(e.target.value))}}>
          {history.events.map((item,index)=><option key={index} value={index}>{item.date} · {item.name}</option>)}
        </select></label>
        <div className="ops-actions">
          <button className="secondary compact" disabled={recording||max<1} onClick={()=>{if(!playing&&step===max)setStep(0);setPlaying(!playing)}}>
            {playing?t("暂停"):t("播放")}
          </button>
          <button className="secondary compact" disabled={recording||!map||!data?.features.length} onClick={record}>{recording?t("正在录制…"):t("导出 WebM")}</button>
        </div>
        {provenance&&<small>{t("来源")} · {provenance.reference} · {provenance.version} · {t(provenance.verification_status==='automatic_reference'?'自动参考':provenance.verification_status)}</small>}
        {!!history.missing_edges.length&&<small role="status">{t("{0} 个区段引用在当前快照中缺失",history.missing_edges.length)}</small>}
      </>}
      {error&&<small role="alert" className="error-text">{error}</small>}
    </div>
  </details>
}
