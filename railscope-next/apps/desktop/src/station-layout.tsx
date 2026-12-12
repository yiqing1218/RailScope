import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Crosshair, MapPin, Minus, Plus, TrainTrack, X } from 'lucide-react'
import type { Position } from 'geojson'
import { api, type LayoutKind, type LayoutObject, type StationLayout } from './api'
import { t } from './i18n'
import { statusName } from './catalog'
import { FigureActions } from './presentation'

export type YardContext = {stationId:string;name?:string;train?:string;platform?:string|null;track?:string|null;edges?:string[]}

const names:Record<LayoutKind,string>={
  main:'正线',track:'未细分轨道',yard:'车场线',siding:'侧线',spur:'岔线',crossover:'渡线',
  platform:'站台轮廓',platform_source:'站台点线记录',building:'站房',boundary:'站区边界',railway_land:'铁路用地',
  switch:'道岔',signal:'信号机',buffer_stop:'车挡',station:'场站点位',
}
const groups={tracks:'轨道',platforms:'站台',areas:'站房与范围',equipment:'道岔与设备',labels:'编号与名称',
  other:'非运营轨道',mixed:'其他制式',route:'车次通道'}
type Group=keyof typeof groups
const trackKinds=new Set<LayoutKind>(['main','track','yard','siding','spur','crossover'])
const areaKinds=new Set<LayoutKind>(['building','boundary','railway_land'])
const platformKinds=new Set<LayoutKind>(['platform','platform_source'])
const equipmentKinds=new Set<LayoutKind>(['switch','signal','buffer_stop'])
const palette:Record<LayoutKind,string>={
  main:'#184971',track:'#547388',yard:'#875d36',siding:'#6c568d',spur:'#906239',crossover:'#126f71',
  platform:'#49988b',platform_source:'#227868',building:'#a68556',boundary:'#7b9aa8',railway_land:'#90a46c',
  switch:'#117879',signal:'#925161',buffer_stop:'#3e5367',station:'#243c53',
}
const order:LayoutKind[]=['boundary','railway_land','building','platform','platform_source',
  'track','yard','siding','spur','crossover','main','switch','signal','buffer_stop','station']
const printWidth=1180, printHeight=640
const plot={x:28,y:76,width:1124,height:512}

function localPoint(center:Position, point:Position):[number,number] {
  return [(point[0]-center[0])*111195*Math.cos(center[1]*Math.PI/180),(point[1]-center[1])*111195]
}

function trackAngle(layout:StationLayout) {
  let best=Infinity, angle=0
  for(const object of layout.objects){
    if(object.mode!==layout.mode||!trackKinds.has(object.kind)||object.geometry.type!=='LineString'||object.status!=='operating')continue
    const points=object.geometry.coordinates.map(point=>localPoint(layout.center,point))
    for(let i=1;i<points.length;i++){
      const [ax,ay]=points[i-1], [bx,by]=points[i]
      const length=Math.hypot(bx-ax,by-ay)
      if(length<20)continue
      const score=Math.hypot((ax+bx)/2,(ay+by)/2)+(object.kind==='main'?0:350)
      if(score>=best)continue
      best=score
      angle=Math.atan2(by-ay,bx-ax)
    }
  }
  return angle>Math.PI/2?angle-Math.PI:angle< -Math.PI/2?angle+Math.PI:angle
}

function plotGeometry(object:LayoutObject, project:(pos:Position)=>[number,number]) {
  const shape=object.geometry
  const line=(points:Position[],closed=false)=>points.map((point,i)=>{
    const [x,y]=project(point)
    return (i?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)
  }).join(' ')+(closed?' Z':'')
  switch(shape.type){
    case 'Point': return {point:project(shape.coordinates),path:'',area:false}
    case 'LineString': return {point:project(shape.coordinates[Math.floor(shape.coordinates.length/2)]),path:line(shape.coordinates),area:false}
    case 'MultiLineString': return {path:shape.coordinates.map(part=>line(part)).join(' '),area:false}
    case 'Polygon': return {point:project(shape.coordinates[0][0]),path:shape.coordinates.map(part=>line(part,true)).join(' '),area:true}
    case 'MultiPolygon': return {path:shape.coordinates.flatMap(part=>part.map(ring=>line(ring,true))).join(' '),area:true}
    default: return {path:'',area:false}
  }
}

export function StationLayoutDialog({snapshot,context,close,locate}:{snapshot:string;context:YardContext;close:()=>void;locate:(id:string)=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const svg=useRef<SVGSVGElement>(null)
  const clip=useId()
  const [layout,setLayout]=useState<StationLayout>()
  const [radius,setRadius]=useState(1500)
  const [aligned,setAligned]=useState(true)
  const [zoom,setZoom]=useState(1)
  const [pan,setPan]=useState<[number,number]>([0,0])
  const [selected,setSelected]=useState('')
  const [error,setError]=useState('')
  const [visible,setVisible]=useState<Record<Group,boolean>>({tracks:true,platforms:true,areas:true,equipment:true,labels:true,other:false,mixed:false,route:true})
  const drag=useRef<{start:[number,number];pan:[number,number]}|null>(null)
  useEffect(()=>{dialog.current?.showModal()},[])
  useEffect(()=>{
    let active=true
    setLayout(undefined);setError('');setSelected('');setZoom(1);setPan([0,0])
    void api.stationLayout(snapshot,context.stationId,radius).then(value=>{if(active)setLayout(value)})
      .catch(cause=>{if(active)setError(String(cause))})
    return ()=>{active=false}
  },[snapshot,context.stationId,radius])

  const title=t("{0} · 站场平面图",context.name||layout?.name||t("铁路场站"))
  const angle=useMemo(()=>aligned&&layout?trackAngle(layout):0,[aligned,layout])
  const routes=useMemo(()=>new Set(context.edges),[context.edges])
  const active=layout?.objects.find(object=>object.id===selected)
  const meterScale=plot.width/(radius*2)*.82*zoom
  const scaleMeters=[1000,500,200,100,50].find(length=>length*meterScale<115)??50
  const figures=useMemo(()=>{
    if(!layout)return []
    const project=(point:Position):[number,number]=>{
      const [x,y]=localPoint(layout.center,point)
      return [plot.x+plot.width/2+pan[0]+(x*Math.cos(angle)+y*Math.sin(angle))*meterScale,
        plot.y+plot.height/2+pan[1]+(x*Math.sin(angle)-y*Math.cos(angle))*meterScale]
    }
    return layout.objects.filter(object=>{
      if(!visible.mixed&&object.mode!=null&&layout.mode!==object.mode&&object.id!==context.platform&&object.id!==context.track)return false
      if(trackKinds.has(object.kind))return visible.tracks&&(visible.other||object.status==='operating')
      if(areaKinds.has(object.kind))return visible.areas
      if(platformKinds.has(object.kind))return visible.platforms
      if(equipmentKinds.has(object.kind))return visible.equipment
      return true
    }).sort((a,b)=>order.indexOf(a.kind)-order.indexOf(b.kind)).map(object=>({object,...plotGeometry(object,project)}))
  },[layout,angle,meterScale,pan,visible,context.platform,context.track])
  const labelCells=new Set<string>()
  const labels=new Set<string>()
  const caption=t("快照 {0} · 场站周边源几何 · © OpenStreetMap contributors",snapshot)
  const shownKinds=new Set(figures.map(({object})=>object.kind))
  const hasTrack=layout?.objects.some(object=>trackKinds.has(object.kind))
  const hasPlatform=layout?.objects.some(object=>object.kind==='platform')
  const diagramLegend:LayoutKind[]=['main','track','siding','yard','platform','building','switch','signal']
  const printedKey=diagramLegend.filter(kind=>shownKinds.has(kind))
  function pointer(event:PointerEvent<SVGSVGElement>) {
    const matrix=event.currentTarget.getScreenCTM()
    if(!matrix)return
    const at=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse())
    return [at.x,at.y] as [number,number]
  }
  return <dialog ref={dialog} className="research-dialog station-layout" aria-label={t("站场平面图")}
    onCancel={event=>{event.preventDefault();close()}}>
    <header className="research-head"><TrainTrack size={21}/><div><h2>{title}</h2>
      <small>{caption}</small></div><button className="icon framed" aria-label={t("关闭")} onClick={close}><X size={18}/></button></header>
    <div className="research-body">
      <div className="figure-toolbar">
        <label>{t("检索半径")} <select value={radius} onChange={event=>setRadius(Number(event.target.value))}>
          {[750,1500,2500,4000].map(m=><option key={m} value={m}>{m/1000} km</option>)}
        </select></label>
        <label>{t("图面朝向")} <select value={aligned?'track':'north'} onChange={event=>{setAligned(event.target.value==='track');setPan([0,0])}}>
          <option value="track">{t("轨道横向")}</option><option value="north">{t("北向上")}</option>
        </select></label>
        <button className="icon framed" aria-label={t("缩小")} disabled={zoom<=.65} onClick={()=>setZoom(z=>Math.max(.65,z/1.35))}><Minus size={14}/></button>
        <button className="icon framed" aria-label={t("放大")} disabled={zoom>=5} onClick={()=>setZoom(z=>Math.min(5,z*1.35))}><Plus size={14}/></button>
        <button className="secondary compact" onClick={()=>{setZoom(1);setPan([0,0])}}><Crosshair size={14}/>{t("复位图面")}</button>
        <FigureActions svg={svg} title={title} caption={caption} disabled={!layout}/>
      </div>
      <div className="figure-toolbar figure-options">
        {Object.entries(groups).filter(([id])=>id!=='route'||routes.size>0).map(([id,label])=><label key={id}>
          <input type="checkbox" checked={visible[id as Group]} onChange={event=>setVisible(old=>({...old,[id]:event.target.checked}))}/>{t(label)}
        </label>)}
      </div>
      {error&&<p role="alert" className="error-text">{error}</p>}
      {!layout&&!error&&<p role="status" className="muted">{t("正在读取站场源几何…")}</p>}
      {layout&&<>
        <div className="yard-body">
          <div className="figure-scroll"><svg ref={svg} viewBox={`0 0 ${printWidth} ${printHeight}`}
            fontFamily="system-ui,Microsoft YaHei,sans-serif" fill="#20364c" fontSize="13" role="group" aria-label={title}
            onPointerDown={event=>{
              if(event.target instanceof Element&&event.target.closest('[data-layout-id]'))return
              const start=pointer(event)
              if(!start)return
              event.currentTarget.setPointerCapture(event.pointerId)
              drag.current={start,pan}
            }} onPointerMove={event=>{
              const at=pointer(event)
              if(drag.current&&at)setPan([drag.current.pan[0]+at[0]-drag.current.start[0],drag.current.pan[1]+at[1]-drag.current.start[1]])
            }} onPointerUp={()=>{drag.current=null}} onPointerCancel={()=>{drag.current=null}} onLostPointerCapture={()=>{drag.current=null}}>
            <title>{title}</title><desc>{caption}</desc>
            <rect width={printWidth} height={printHeight} fill="#fff"/>
            <text x="28" y="34" fontWeight="700" fontSize="22">{title}</text>
            <text x="28" y="56" fill="#516879">{context.train?t("{0} · 车次资料叠加",context.train):t("源几何平面 · 自动参考")}</text>
            <defs><clipPath id={clip}><rect x={plot.x} y={plot.y} width={plot.width} height={plot.height}/></clipPath></defs>
            <rect x={plot.x} y={plot.y} width={plot.width} height={plot.height} fill="#f5f8fa" stroke="#d6e2eb"/>
            <g clipPath={`url(#${clip})`}>
              {figures.map(({object,area,path,point})=>{
                const isAssignment=object.id===context.track||object.id===context.platform
                const isSelected=object.id===selected
                const routed=visible.route&&routes.has(object.id)
                const color=isSelected?'#bc4f18':isAssignment?'#9a4d13':palette[object.kind]
                const strokeWidth=isSelected||isAssignment?3:object.kind==='main'?2.65:1.4
                let label=(object.reference??object.name).trim()
                if(!object.reference&&(trackKinds.has(object.kind)||['铁路设施','站台','铁路用地'].includes(label)))label=''
                if(point&&label&&visible.labels){
                  const cell=`${Math.floor(point[0]/88)}:${Math.floor(point[1]/23)}`
                  const key=object.kind+'/'+label
                  if((labelCells.has(cell)||labels.has(key))&&!isAssignment)label=''
                  else {labelCells.add(cell);labels.add(key)}
                }
                return <g key={object.id} data-layout-id={object.id} className="yard-object"
                  onClick={()=>setSelected(object.id)}>
                  <title>{[t(names[object.kind]),object.reference||object.name,object.source_ref].filter(Boolean).join(' · ')}</title>
                  {path&&routed&&<path d={path} fill="none" stroke="#54c9af" strokeWidth={7} opacity=".65"/>}
                  {path&&<path d={path} fill={area?color:'none'} fillRule="evenodd" fillOpacity={area?(isSelected||isAssignment ? .32 : .14):undefined}
                    stroke={color} strokeWidth={strokeWidth}
                    strokeDasharray={object.status!=='operating'&&trackKinds.has(object.kind)?'7 5':
                      ['boundary','railway_land','platform_source'].includes(object.kind)?'4 4':undefined}/>}
                  {path&&!area&&<path data-interactive d={path} fill="none" stroke="transparent" strokeWidth="9"/>}
                  {!path&&point&&<g transform={`translate(${point.join(' ')})`} stroke={color} strokeWidth={strokeWidth} fill="#fff">
                    {object.kind==='switch'?<path d="M0 -4L4 0 0 4 -4 0Z"/>:
                      object.kind==='signal'?<rect x="-3" y="-3" width="6" height="6"/>:
                      object.kind==='buffer_stop'?<path d="M-4 -3H4 M0 -3V4"/>:<circle r={object.kind==='station'?5:3}/>}
                  </g>}
                  {!!label&&visible.labels&&point&&<text x={point[0]+6} y={point[1]-5} fontSize="12" paintOrder="stroke" stroke="#fff" strokeWidth="3">{label.slice(0,24)}</text>}
                </g>
              })}
            </g>
            <g transform="translate(1111 117)" stroke="#123850" fill="#123850">
              <line x1="0" y1="0" x2={23*Math.sin(angle)} y2={-23*Math.cos(angle)} strokeWidth="2"/>
              <text x={31*Math.sin(angle)} y={-31*Math.cos(angle)+4} textAnchor="middle" stroke="none">N</text>
            </g>
            <path d={`M39 570v-6h${scaleMeters*meterScale}v6`} fill="none" stroke="#123850" strokeWidth="2"/>
            <text x="39" y="582" fontSize="11">{scaleMeters} m</text>
            {printedKey.map((kind,index)=><g key={kind} transform={`translate(${28+index*138} 607)`}>
              <line x1="0" x2="15" stroke={palette[kind]} strokeWidth="3"/>
              <text x="21" y="4" fontSize="11">{t(names[kind])}</text>
            </g>)}
            <text x="28" y="629" fill="#516879" fontSize="11">{caption}</text>
          </svg></div>
          <aside className="yard-inspection">
            {context.train&&<div className="yard-assignment">
              <strong>{context.train}</strong>
              <small>{t("已分配站台")} · {context.platform??t("未提供")}</small>
              <small>{t("已分配股道")} · {context.track??t("未提供")}</small>
            </div>}
            <strong>{t("图例")}</strong>
            <div className="yard-key">{order.filter(kind=>shownKinds.has(kind)).map(kind=><span key={kind}>
              <i style={{background:palette[kind]}}/>{t(names[kind])}</span>)}</div>
            <label>{t("图上对象")}<select value={selected} onChange={event=>setSelected(event.target.value)}>
              <option value="">{t("点选图上对象")}</option>
              {figures.map(({object})=><option key={object.id} value={object.id}>{t(names[object.kind])} · {object.reference||object.name||object.id}</option>)}
            </select></label>
            {active&&<dl className="yard-evidence">
              <dt>{t("对象编号")}</dt><dd>{active.id}</dd><dt>{t("原始来源")}</dt><dd>{active.source_ref} · v{active.source_version}</dd>
              <dt>{t("状态")}</dt><dd>{statusName(active.status)} · {t(active.verification)} / {t(active.confidence)}</dd>
              {active.station_evidence&&<><dt>{t("关联依据")}</dt><dd>{t(active.station_evidence)}</dd></>}
              {active.meters!=null&&<><dt>{t("物理区段长度")}</dt><dd>{Math.round(active.meters)} m</dd>
                <dt>{t("拓扑端点")}</dt><dd>{active.from_node} → {active.to_node}</dd></>}
            </dl>}
            <button className="secondary compact" onClick={()=>locate(active?.id??context.stationId)}><MapPin size={14}/>{t("在地图定位")}</button>
          </aside>
        </div>
        <p className="muted figure-note">{t("图面显示场站周边源数据。连通关系以拓扑端点为准。股道有效长度以实测或正式资料为准。")}</p>
        {(!hasTrack||!hasPlatform||layout.truncated)&&<p className="muted figure-note" role="status">
          {!hasTrack&&t("范围内缺少物理轨道。")} {!hasPlatform&&t("范围内缺少源站台轮廓。")} {layout.truncated&&t("对象较多，缩小检索范围可查看更多局部细节。")}
        </p>}
      </>}
    </div>
  </dialog>
}
