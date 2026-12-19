import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Crosshair, MapPin, Minus, Plus, Save, SlidersHorizontal, TrainTrack, X } from 'lucide-react'
import type { Position } from 'geojson'
import { api, type DrawingSettings, type LayoutKind, type LayoutObject, type StationLayout, type Workspace, type YardStroke } from './api'
import {platformBox} from './yard-platform'
import { destination, lineIndex, yardNetwork, yardPorts, yardVerticalFrame } from './yard-network'
import {yardTopology} from './yard-topology'
import { t } from './i18n'
import { statusName } from './catalog'
import { FigureActions } from './presentation'
import { defaultDrawing, stationAxis, stationProjection, stationSchematic, stationTrackKinds as trackKinds } from './station-schematic'
import type { DrawingPoint } from './rail-drawing'

export type YardContext = {stationId:string;name?:string;train?:string;platform?:string|null;track?:string|null;edges?:string[]}

const names:Record<LayoutKind,string>={
  main:'正线',track:'未细分轨道',yard:'车场线',siding:'侧线',spur:'岔线',crossover:'渡线',
  platform:'站台轮廓',platform_source:'站台点线记录',building:'站房',boundary:'站区边界',railway_land:'铁路用地',
  switch:'道岔',signal:'信号机',buffer_stop:'车挡',station:'场站点位',
}
const groups={tracks:'轨道',platforms:'站台',areas:'站房与范围',equipment:'道岔与设备',labels:'编号与名称',
  other:'非运营轨道',mixed:'其他制式',route:'车次通道'}
type Group=keyof typeof groups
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
const fullPlot={x:28,y:76,width:1124,height:512}
const insetPlot={x:175,y:76,width:830,height:512}
const styles:Record<YardStroke,string>={natural:'保留走向',straight:'取直',angled:'斜接折线',rounded:'圆角曲线'}
const styleChoices=()=>Object.entries(styles).map(([value,label])=><option key={value} value={value}>{t(label)}</option>)

function plotGeometry(object:LayoutObject,project:(pos:Position)=>DrawingPoint,
  projectPath:(points:Position[],from?:string|null,to?:string|null)=>DrawingPoint[],routed?:DrawingPoint[]) {
  const shape=object.geometry
  const line=(points:DrawingPoint[],closed=false)=>points
    .map(([x,y],i)=>(i?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)).join(' ')+(closed?' Z':'')
  switch(shape.type){
    case 'Point': return {point:project(shape.coordinates),path:'',area:false}
    case 'LineString': {
      const points=routed??projectPath(shape.coordinates,object.from_node,object.to_node)
      return {points,point:points[Math.floor(points.length/2)],path:line(points),area:false}
    }
    case 'MultiLineString': return {path:shape.coordinates.map(part=>line(projectPath(part))).join(' '),area:false}
    case 'Polygon': {
      const rings=shape.coordinates.map(part=>projectPath(part))
      const point=object.kind==='platform'&&rings[0]?.length?platformCenter(rings[0]):rings[0]?.[0]
      return {point,path:rings.map(part=>line(part,true)).join(' '),area:true}
    }
    case 'MultiPolygon': return {path:shape.coordinates.flatMap(part=>part.map(ring=>line(projectPath(ring),true))).join(' '),area:true}
    default: return {path:'',area:false}
  }
}

function platformCenter(points:DrawingPoint[]):DrawingPoint{
  const x=points.map(p=>p[0]),y=points.map(p=>p[1])
  return [(Math.min(...x)+Math.max(...x))/2,(Math.min(...y)+Math.max(...y))/2]
}

type YardDrag={kind:'pan';start:DrawingPoint;pan:DrawingPoint}|
  {kind:'node';id:string;start:DrawingPoint;offset:DrawingPoint}|
  {kind:'boundary';side:0|1;start:number;body:DrawingPoint;scale:number}
type ScaleKey='body_scale'|'left_scale'|'right_scale'|'track_spacing'|'straighten'
const scales:{key:ScaleKey;label:string;min:number;max:number}[]=[
  {key:'body_scale',label:'站身长度',min:.35,max:2},
  {key:'left_scale',label:'左咽喉展开',min:.35,max:3},
  {key:'right_scale',label:'右咽喉展开',min:.35,max:3},
  {key:'track_spacing',label:'股道间距',min:.75,max:3},
  {key:'straighten',label:'共同弯曲校直',min:0,max:1},
]

export function StationLayoutDialog({snapshot,context,close,locate,onSaved}:{snapshot:string;context:YardContext;
  close:()=>void;locate:(id:string)=>void;onSaved:(state:Workspace)=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const svg=useRef<SVGSVGElement>(null)
  const clip=useId()
  const [layout,setLayout]=useState<StationLayout>()
  const [view,setView]=useState<'source'|'schematic'>('schematic')
  const [editing,setEditing]=useState(false)
  const [drawing,setDrawing]=useState(defaultDrawing)
  const [saved,setSaved]=useState<{revision:number;drawing:DrawingSettings}>()
  const [reload,setReload]=useState(0)
  const [saving,setSaving]=useState(false)
  const [message,setMessage]=useState('')
  const [radius,setRadius]=useState(1500)
  const [aligned,setAligned]=useState(true)
  const [zoom,setZoom]=useState(1)
  const [pan,setPan]=useState<[number,number]>([0,0])
  const [selected,setSelected]=useState('')
  const [portLine,setPortLine]=useState('')
  const [limit,setLimit]=useState(220)
  const [curves,setCurves]=useState(true)
  const [showPorts,setShowPorts]=useState(true)
  const [error,setError]=useState('')
  const [visible,setVisible]=useState<Record<Group,boolean>>({tracks:true,platforms:true,areas:false,equipment:true,labels:true,other:false,mixed:false,route:true})
  const drag=useRef<YardDrag|null>(null)
  const initialized=useRef(false)
  useEffect(()=>{dialog.current?.showModal()},[])
  useEffect(()=>{
    let active=true
    setLayout(undefined);setError('');setSelected('');setZoom(1);setPan([0,0])
    void api.stationLayout(snapshot,context.stationId,radius).then(value=>{
      if(!active)return
      setLayout(value)
      if(!initialized.current){
        const settings=value.drawing??defaultDrawing
        setDrawing(settings)
        setSaved({revision:value.revision,drawing:settings})
        initialized.current=true
      }
    })
      .catch(cause=>{if(active)setError(String(cause))})
    return ()=>{active=false}
  },[snapshot,context.stationId,radius,reload])

  const name=context.name||layout?.name||t("铁路场站")
  const title=view==='source'?t("{0} · 站场平面图",name):t("{0} · 站场示意图",name)
  const automaticAxis=useMemo(()=>layout?stationAxis(layout):0,[layout])
  const schematic=useMemo(()=>view==='schematic'&&layout?stationSchematic(layout,drawing,automaticAxis):undefined,[view,layout,drawing,automaticAxis])
  const annotated=!!(schematic&&showPorts&&layout&&Object.keys(layout.lines).length&&visible.tracks)
  const plot=annotated?insetPlot:fullPlot
  const baseScale=plot.width/(radius*2)*(view==='schematic' ? .83 : .82)
  const network=useMemo(()=>layout&&schematic?yardNetwork(layout,drawing,schematic,visible.other,visible.mixed,{
    limit,curves,scale:baseScale,width:plot.width,height:plot.height,protect:[...context.edges??[],context.track??'',selected],
  }):undefined,[layout,schematic,drawing,visible.other,visible.mixed,limit,curves,baseScale,plot,context.edges,context.track,selected])
  const plan=network?.plan
  const memberships=useMemo(()=>layout?lineIndex(layout):undefined,[layout])
  const topology=useMemo(()=>layout?yardTopology(layout):undefined,[layout])
  const currentLine=layout?.lines[portLine]?portLine:memberships?.index.get(selected)?.[0]??''
  const line=layout?.lines[currentLine]
  const editResult=network?.results.get(selected)
  const sourceAngle=aligned?automaticAxis:0
  const angle=sourceAngle*Math.PI/180
  const routes=useMemo(()=>new Set(context.edges),[context.edges])
  const active=layout?.objects.find(object=>object.id===selected)
  const handles=new Set([active?.from_node,active?.to_node,...Object.keys(drawing.pins??{})])
  const vertical=useMemo(()=>plan?yardVerticalFrame(plan.tracks.map(track=>track.points),plot.width/(2*baseScale),baseScale,plot.height):
    {center:0,scale:baseScale},[plan,plot,baseScale])
  const meterScale=baseScale*zoom, verticalScale=vertical.scale*zoom
  const originX=plot.x+plot.width/2+pan[0], originY=plot.y+plot.height/2+pan[1]+vertical.center*verticalScale
  const scaleMeters=[1000,500,200,100,50].find(length=>length*meterScale<115)??50
  const figures=useMemo(()=>{
    if(!layout)return []
    const local=stationProjection(layout,sourceAngle)
    const screen=([x,y]:DrawingPoint):DrawingPoint=>[originX+x*meterScale,originY-y*verticalScale]
    const projectLocal=([x,y]:DrawingPoint)=>screen([x,plan?plan.lateral(y):y])
    const project=(point:Position)=>projectLocal(schematic?schematic.point(point):local(point))
    const projectPath=(points:Position[],from?:string|null,to?:string|null)=>schematic
      ?schematic.path(points,from,to).map(projectLocal):points.map(project)
    const rails=network?[...network.paths.values()].map(path=>path.map(screen)):[]
    return layout.objects.filter(object=>{
      if(!visible.mixed&&object.mode!=null&&layout.mode!==object.mode&&object.id!==context.platform&&object.id!==context.track)return false
      if(trackKinds.has(object.kind))return !network?.pruned.has(object.id)&&visible.tracks&&(visible.other||object.status==='operating')
      if(areaKinds.has(object.kind))return visible.areas
      if(platformKinds.has(object.kind))return visible.platforms
      if(equipmentKinds.has(object.kind))return visible.equipment&&(!plan||!!(object.node_id&&network?.nodes.has(object.node_id)))
      return true
    }).sort((a,b)=>order.indexOf(a.kind)-order.indexOf(b.kind)).map(object=>{
      const anchor=object.node_id&&network?.nodes.get(object.node_id)
      const g=object.geometry
      const rings=schematic&&object.kind==='platform'?
        (g.type==='Polygon'?[g.coordinates[0]]:g.type==='MultiPolygon'?g.coordinates.map(p=>p[0]):[]):[]
      const boxes=rings.flatMap(ring=>{
        const box=ring?.length?platformBox(projectPath(ring),rails,zoom):undefined
        return box?[box]:[]
      }).sort((a,b)=>b.width*b.height-a.width*a.height)
      const figure=plotGeometry(object,anchor?()=>screen(anchor.point):project,projectPath,network?.paths.get(object.id)?.map(screen))
      if(rings.length){figure.path='';figure.point=boxes[0]?.center}
      return {object,boxes,...figure}
    })
  },[layout,sourceAngle,schematic,network,meterScale,verticalScale,originX,originY,visible,context.platform,context.track])
  const ports=useMemo(()=>annotated&&layout?yardPorts(layout,drawing,figures,plot,originX,schematic?.axis):[],
    [layout,drawing,figures,plot,originX,annotated,schematic])
  function choose(id:string){setSelected(id);setPortLine('')}
  function pin(id:string,offset?:DrawingPoint){
    const pins={...drawing.pins}
    if(offset&&plan?.mainNodes.has(id))offset=[offset[0],0]
    if(!offset)delete pins[id]
    else if(!pins[id]&&Object.keys(pins).length>=128){setError(t("本站最多可固定 128 个节点"));return}
    else pins[id]=offset.map(value=>Math.min(2500,Math.max(-2500,Math.round(value*10)/10))) as DrawingPoint
    change({pins})
  }
  const labelCells=new Set<string>()
  const labels=new Set<string>()
  const caption=view==='source'?t("快照 {0} · 场站周边源几何 · © OpenStreetMap contributors",snapshot):
    t("快照 {0} · 非比例示意 · © OpenStreetMap contributors",snapshot)
  const dirty=saved&&JSON.stringify(saved.drawing)!==JSON.stringify(drawing)
  const shownKinds=new Set(figures.map(({object})=>object.kind))
  const hasTrack=layout?.objects.some(object=>trackKinds.has(object.kind))
  const hasPlatform=layout?.objects.some(object=>object.kind==='platform')
  const diagramLegend:LayoutKind[]=['main','track','siding','yard','platform','building','switch','signal']
  const legendName=(kind:LayoutKind)=>t(schematic&&kind==='platform'?'站台示意':names[kind])
  const printedKey=diagramLegend.filter(kind=>shownKinds.has(kind))
  function pointer(event:PointerEvent<SVGSVGElement>) {
    const matrix=event.currentTarget.getScreenCTM()
    if(!matrix)return
    const at=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse())
    return [at.x,at.y] as [number,number]
  }
  function boundary(side:0|1,value:number,[left,right]:DrawingPoint){
    if(!Number.isFinite(value))return
    const next=side===0?Math.max(-5000,Math.min(right-100,value)):Math.min(5000,Math.max(left+100,value))
    setDrawing(old=>({...old,body_start_m:side===0?next:left,body_end_m:side===1?next:right}))
    setMessage('')
  }
  function change(patch:Partial<DrawingSettings>){
    setDrawing(old=>({...old,...patch}))
    setMessage('')
  }
  async function saveDrawing(){
    if(!saved||saving||!layout)return
    setSaving(true);setError('')
    try{
      const result=await api.saveStationDrawing(snapshot,layout.station_id,saved.revision,drawing)
      setSaved({revision:result.revision,drawing})
      setMessage(t("图面参数已保存"))
      onSaved(result)
    }catch(cause){setError(String(cause))}
    finally{setSaving(false)}
  }
  return <dialog ref={dialog} className="research-dialog station-layout" aria-label={t("站场平面图")}
    onCancel={event=>{event.preventDefault();close()}}>
    <header className="research-head"><TrainTrack size={21}/><div><h2>{title}</h2>
      <small>{caption}</small></div><button className="icon framed" aria-label={t("关闭")} onClick={close}><X size={18}/></button></header>
    <div className="research-body">
      <div className="figure-toolbar">
        <div className="ops-actions" role="group" aria-label={t("图面模式")}>
          <button className="secondary compact" aria-pressed={view==='schematic'} onClick={()=>{setView('schematic');setPan([0,0])}}>{t("拓扑示意")}</button>
          <button className="secondary compact" aria-pressed={view==='source'} onClick={()=>{setView('source');setPan([0,0])}}>{t("源几何平面")}</button>
        </div>
        <label>{t("检索半径")} <select value={radius} onChange={event=>setRadius(Number(event.target.value))}>
          {[750,1500,2500,4000].map(m=><option key={m} value={m}>{m/1000} km</option>)}
        </select></label>
        {view==='source'&&<label>{t("图面朝向")} <select value={aligned?'track':'north'} onChange={event=>{setAligned(event.target.value==='track');setPan([0,0])}}>
          <option value="track">{t("轨道横向")}</option><option value="north">{t("北向上")}</option>
        </select></label>}
        {view==='schematic'&&<label><input type="checkbox" checked={!drawing.free_alignment} disabled={saving}
          onChange={event=>change({free_alignment:!event.target.checked})}/>{t("主体正线水平")}</label>}
        {view==='schematic'&&<>
          <label title="仅隐藏站身以外的短尽头支线，保留接通两端的线路及手调对象">剪枝
            <select aria-label="站场剪枝" value={limit} onChange={e=>setLimit(Number(e.target.value))}>
              <option value={0}>全部保留</option><option value={220}>短支线 ≤220 m</option><option value={550}>短支线 ≤550 m</option>
            </select> {network?.pruned.size?'隐藏 '+network.pruned.size+' 段':''}</label>
          {plan&&<label><input type="checkbox" checked={curves} onChange={e=>setCurves(e.target.checked)}/>圆顺联络线</label>}
        </>}
        {view==='schematic'&&<button className="secondary compact" aria-expanded={editing} onClick={()=>setEditing(!editing)}>
          <SlidersHorizontal size={14}/>{t("调整图面")}
        </button>}
        <button className="icon framed" aria-label={t("缩小")} disabled={zoom<=.65} onClick={()=>setZoom(z=>Math.max(.65,z/1.35))}><Minus size={14}/></button>
        <button className="icon framed" aria-label={t("放大")} disabled={zoom>=5} onClick={()=>setZoom(z=>Math.min(5,z*1.35))}><Plus size={14}/></button>
        <button className="secondary compact" onClick={()=>{setZoom(1);setPan([0,0])}}><Crosshair size={14}/>{t("复位图面")}</button>
        <FigureActions svg={svg} title={title} caption={caption} disabled={!layout}/>
      </div>
      {schematic&&editing&&<div className="schematic-controls">
        <div className="figure-toolbar">
          {plan&&<label>{t("岔线斜角")} <select value={drawing.turnout_angle??45} disabled={saving}
            onChange={event=>change({turnout_angle:Number(event.target.value)})}>
            {[30,45,60].map(value=><option key={value} value={value}>{value}°</option>)}
          </select></label>}
          <label>{t(plan?"支线线型":"全站线型")} <select disabled={saving} value={drawing.style??''}
            onChange={event=>change({style:event.target.value as YardStroke||null})}>
            <option value="">{t("按走向与拓扑混排")}</option>{styleChoices()}
          </select></label>
          {!plan&&<label>{t("走向细节")} <input type="range" min="0" max="1" step=".05" disabled={saving} value={drawing.detail??.2}
            onChange={event=>change({detail:Number(event.target.value)})}/> {Math.round((drawing.detail??.2)*100)}%</label>}
          <label><input type="checkbox" checked={!!drawing.learn} disabled={saving}
            onChange={event=>change({learn:event.target.checked})}/>{t("学习节点布局")}</label>
          <small>{t("手调 {0} 点 · 联动 {1} 点",network?.samples??0,network?.factor?network.inferred:0)}</small>
          <button className="secondary compact" disabled={saving||!Object.keys(drawing.pins??{}).length}
            onClick={()=>change({pins:{}})}>{t("清除节点调整")}</button>
          {network&&network.factor<1&&<small role="status">{t("为保留交叉关系，本次节点位移取 {0}%",Math.round(network.factor*100))}</small>}
        </div>
        <div className="schematic-sliders">
          {scales.map(({key,label,min,max})=><label key={key}>
            <span>{t(label)} <output>{key==='straighten'?Math.round(drawing[key]*100)+'%':drawing[key].toFixed(2)+'×'}</output></span>
            <input aria-label={t(label)} type="range" value={drawing[key]} min={min} max={max} step=".05" disabled={saving}
              onChange={event=>change({[key]:Number(event.target.value)})}/>
          </label>)}
        </div>
        <div className="figure-toolbar schematic-actions">
          <label>{t("轴线角度")} <input type="number" aria-label={t("轴线角度")} min={-90} max={90} step={1} disabled={saving}
            value={Math.round(schematic.axis)} onChange={event=>{
              const axis=event.target.valueAsNumber
              if(Number.isFinite(axis))change({axis_deg:Math.max(-90,Math.min(90,axis)),body_start_m:null,body_end_m:null})
            }}/></label>
          <button className="secondary compact" disabled={saving||!active||!trackKinds.has(active.kind)} onClick={()=>{
            if(active&&layout)change({axis_deg:Math.round(stationAxis(layout,active)),body_start_m:null,body_end_m:null})
          }}>{t("以选中股道定向")}</button>
          <button className="secondary compact" disabled={saving||!dirty} onClick={()=>{
            initialized.current=false
            setReload(count=>count+1);setMessage('')
          }}>{t("读回已保存参数")}</button>
          <button className="secondary compact" disabled={saving} onClick={()=>{setDrawing(defaultDrawing);setMessage('')}}>{t("恢复自动图面")}</button>
          <button className="primary compact" disabled={saving||!dirty} onClick={()=>void saveDrawing()}><Save size={13}/>{t("保存图面参数")}</button>
          {message&&<span role="status" className="success">{message}</span>}
          {!message&&dirty&&<small role="status">{t("图面参数未保存")}</small>}
        </div>
        <small>{t("拖动界线调整站身。点轨段后拖动端点，双击端点解除固定。橙色为手调节点，蓝色为可调整节点。")}</small>
      </div>}
      <div className="figure-toolbar figure-options">
        {schematic&&<label><input type="checkbox" checked={showPorts} onChange={event=>setShowPorts(event.target.checked)}/>{t("线路与去向")}</label>}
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
              if(event.target instanceof Element&&event.target.closest('[data-layout-id],[data-handle],[data-node],[data-port]'))return
              const start=pointer(event)
              if(!start)return
              event.currentTarget.setPointerCapture(event.pointerId)
              drag.current={kind:'pan',start,pan}
            }} onPointerMove={event=>{
              const at=pointer(event)
              const motion=drag.current
              if(!motion||!at)return
              if(motion.kind==='pan')setPan([motion.pan[0]+at[0]-motion.start[0],motion.pan[1]+at[1]-motion.start[1]])
              else if(motion.kind==='node')pin(motion.id,[motion.offset[0]+(at[0]-motion.start[0])/meterScale,motion.offset[1]-(at[1]-motion.start[1])/verticalScale])
              else boundary(motion.side,motion.body[motion.side]+(at[0]-motion.start)/motion.scale,motion.body)
            }} onPointerUp={()=>{drag.current=null}} onPointerCancel={()=>{drag.current=null}} onLostPointerCapture={()=>{drag.current=null}}>
            <title>{title}</title><desc>{caption}</desc>
            <rect width={printWidth} height={printHeight} fill="#fff"/>
            <text x="28" y="34" fontWeight="700" fontSize="22">{title}</text>
            <text x="28" y="56" fill="#516879">{[
              t(plan?"主体正线水平 · 引线保留转向 · 矩形站台为非比例符号":schematic?"矩形站台为非比例符号 · 按物理拓扑连接":"源几何平面 · 自动参考"),
              context.train?t("{0} · 车次资料叠加",context.train):'',
            ].filter(Boolean).join(' · ')}</text>
            <defs><clipPath id={clip}><rect x={plot.x} y={plot.y} width={plot.width} height={plot.height}/></clipPath></defs>
            <rect x={plot.x} y={plot.y} width={plot.width} height={plot.height} fill="#f5f8fa" stroke="#d6e2eb"/>
            <g clipPath={`url(#${clip})`}>
              {figures.map(({object,area,path,point,boxes})=>{
                const platform=object.kind==='platform'
                const isAssignment=object.id===context.track||object.id===context.platform
                const isSelected=object.id===selected
                const routed=visible.route&&routes.has(object.id)
                const start=plan?.owners.get(object.from_node??''),end=plan?.owners.get(object.to_node??'')
                const parent=start&&(!end||start.cost<=end.cost)?start:end
                const lineIds=memberships?.index.get(object.id)??memberships?.index.get(parent?.root??'')??[]
                const lineId=lineIds.includes(currentLine)?currentLine:lineIds[0]
                const lineColor=annotated&&lineId?memberships?.colors.get(lineId):undefined
                const color=isSelected?'#bc4f18':isAssignment?'#9a4d13':lineColor??palette[object.kind]
                const strokeWidth=isSelected||isAssignment||lineId&&lineId===currentLine?3:object.kind==='main'?2.3:1.35
                let label=(object.reference??object.name).trim()
                if(!object.reference&&(trackKinds.has(object.kind)||['铁路设施','站台','铁路用地'].includes(label)))label=''
                if(schematic&&!isSelected&&!isAssignment&&(equipmentKinds.has(object.kind)||trackKinds.has(object.kind)||
                    (plan&&(areaKinds.has(object.kind)||object.kind==='station'))))label=''
                if(platform){
                  const stationName=layout.name.replace(/站$/,'')
                  if(label.startsWith(stationName))label=label.slice(stationName.length).replace(/^站/,'')
                  if(/[0-9]/.test(label))label=label.replace(/站台$/,'')
                  label=label.replaceAll(';',' / ')
                }
                if(point&&label&&visible.labels){
                  const cell=platform?'platform'+Math.floor(point[0]/44)+'/'+Math.floor(point[1]/8):`${Math.floor(point[0]/88)}:${Math.floor(point[1]/23)}`
                  const key=object.kind+'/'+label+(platform?cell:'')
                  if((labelCells.has(cell)||labels.has(key))&&!isAssignment)label=''
                  else {labelCells.add(cell);labels.add(key)}
                }
                return <g key={object.id} data-layout-id={object.id} className="yard-object"
                  onClick={()=>choose(object.id)}>
                  <title>{[t(names[object.kind]),object.reference||object.name,object.source_ref].filter(Boolean).join(' · ')}</title>
                  {plan&&path&&trackKinds.has(object.kind)&&<path d={path} fill="none" stroke="#f6f9fb" strokeWidth={strokeWidth+2} pointerEvents="none"/>}
                  {path&&routed&&<path d={path} fill="none" stroke="#54c9af" strokeWidth={7} opacity=".65"/>}
                  {path&&<path d={path} fill={area?color:'none'} fillRule="evenodd" fillOpacity={area?(isSelected||isAssignment ? .32 : .14):undefined}
                    stroke={color} strokeWidth={strokeWidth}
                    strokeDasharray={object.status!=='operating'&&trackKinds.has(object.kind)?'7 5':
                      ['boundary','railway_land','platform_source'].includes(object.kind)?'4 4':undefined}/>}
                  {path&&!area&&<path data-interactive d={path} fill="none" stroke="transparent" strokeWidth="9"/>}
                  {boxes.map(({x,y,width,height},i)=><rect key={i} data-platform="schematic" x={x} y={y}
                    width={width} height={height} stroke={color} strokeWidth={isSelected?2:1.2}
                    fill={color} fillOpacity={isSelected||isAssignment?.3:.12}/>)}
                  {!path&&!boxes.length&&point&&<g transform={`translate(${point.join(' ')}) scale(${schematic&&equipmentKinds.has(object.kind)&&!isSelected?.62:1})`} stroke={color} strokeWidth={strokeWidth} fill="#fff">
                    {object.kind==='switch'?<path d="M0 -4L4 0 0 4 -4 0Z"/>:
                      object.kind==='signal'?<rect x="-3" y="-3" width="6" height="6"/>:
                      object.kind==='buffer_stop'?<path d="M-4 -3H4 M0 -3V4"/>:<circle r={object.kind==='station'?(plan?1.6:5):3}/>}
                  </g>}
                  {!!label&&visible.labels&&point&&<text x={point[0]+(platform?0:6)} y={point[1]+(platform?3:-5)}
                    fontSize={platform?9:12} textAnchor={platform?'middle':'start'} paintOrder="stroke" stroke="#fff" strokeWidth={platform?1.5:3}>{label.slice(0,24)}</text>}
                </g>
              })}
            </g>
            {ports.map(({side,y,point,id,label,name,manual})=>{
              const left=side==='left',color=memberships?.colors.get(id)
              const x=left?plot.x-8:plot.x+plot.width+8
              const end=x+(left?-12:12),anchor=left?'end':'start'
              return <g key={id+side} fill={color} data-port={id} className="yard-object"
                onClick={()=>{setPortLine(id);setEditing(true)}}>
                <title>{name} · {label} · {t(manual?'人工标注':'自动参考')}</title>
                <path d={`M${point.join(' ')} L${x} ${y} H${end}`} stroke={color} strokeWidth="1.2" fill="none" strokeDasharray="3 2"/>
                <path d={`M${end} ${y} l${left?6:-6} -3 v6 Z`}/>
                <circle cx={point[0]} cy={point[1]} r="2.8"/>
                <text x={end+(left?-4:4)} y={y-3} fontWeight="650" fontSize="12" textAnchor={anchor}
                  textLength={name.length>11?138:undefined} lengthAdjust="spacingAndGlyphs">{name}</text>
                <text x={end+(left?-4:4)} y={y+12} fontSize="11" textAnchor={anchor}
                  textLength={label.length>10?138:undefined} lengthAdjust="spacingAndGlyphs">{t("往 {0}",label)}</text>
              </g>
            })}
            <g transform="translate(1105 37)" stroke="#123850" fill="#123850">
              <line x1="0" y1="0" x2={20*Math.sin(schematic?schematic.axis*Math.PI/180:angle)} y2={-20*Math.cos(schematic?schematic.axis*Math.PI/180:angle)} strokeWidth="2"/>
              <text x={27*Math.sin(schematic?schematic.axis*Math.PI/180:angle)} y={-27*Math.cos(schematic?schematic.axis*Math.PI/180:angle)+4} textAnchor="middle" stroke="none">N</text>
            </g>
            {!schematic&&<>
            <path d={`M39 570v-6h${scaleMeters*meterScale}v6`} fill="none" stroke="#123850" strokeWidth="2"/>
            <text x="39" y="582" fontSize="11">{scaleMeters} m</text></>}
            {schematic&&editing&&<g clipPath={`url(#${clip})`} data-interactive>
              {([0,1] as const).map(side=>{
                const x=originX+schematic.x(schematic.body[side])*meterScale
                const label=t(side===0?'左站身界线':'右站身界线')
                return <g key={side} data-handle={side} className="yard-handle" role="slider" tabIndex={0} aria-label={label}
                  aria-valuemin={-5000} aria-valuemax={5000} aria-valuenow={Math.round(schematic.body[side])}
                  onKeyDown={event=>{
                    const sign=event.key==='ArrowLeft'?-1:event.key==='ArrowRight'?1:0
                    if(sign&&!saving){event.preventDefault();boundary(side,schematic.body[side]+sign*(event.shiftKey?100:25),schematic.body)}
                  }}
                  onPointerDown={event=>{
                    if(saving||!svg.current)return
                    event.preventDefault();event.stopPropagation()
                    const matrix=svg.current.getScreenCTM()
                    if(!matrix)return
                    const start=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse()).x
                    svg.current.setPointerCapture(event.pointerId)
                    drag.current={kind:'boundary',side,start,body:schematic.body,scale:meterScale*drawing.body_scale}
                  }}>
                  <title>{label}</title>
                  <line x1={x} x2={x} y1={plot.y+21} y2={plot.y+plot.height} stroke="#277d80" strokeWidth="1.4" strokeDasharray="6 4" pointerEvents="none"/>
                  <rect x={x-8} y={plot.y+4} width="16" height="22" rx="4" fill="#fff" stroke="#277d80" strokeWidth="2"/>
                  <path d={`M${x-2} ${plot.y+9}v12m4-12v12`} stroke="#277d80" pointerEvents="none"/>
                  <text x={x+12} y={plot.y+19} fill="#277d80" fontSize="11" pointerEvents="none">{label}</text>
                </g>
              })}
            </g>}
            {editing&&network&&visible.tracks&&<g clipPath={`url(#${clip})`} data-interactive>
              {[...handles].map(id=>{
                if(!id)return
                const node=network.nodes.get(id)
                if(!node)return
                const [x,y]=node.point
                return <circle key={id} data-node={id} cx={originX+x*meterScale} cy={originY-y*verticalScale}
                  r="6" stroke="#fff" strokeWidth="2" fill={drawing.pins?.[id]?'#da611a':'#2273bb'} style={{cursor:'move'}}
                  onDoubleClick={()=>{if(!saving)pin(id)}}
                  onPointerDown={event=>{
                    if(!svg.current||saving)return
                    event.stopPropagation()
                    const matrix=svg.current.getScreenCTM()
                    if(!matrix)return
                    const pos=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse())
                    event.currentTarget.setPointerCapture(event.pointerId)
                    drag.current={kind:'node',id,start:[pos.x,pos.y],offset:[x-node.base[0],y-node.base[1]]}
                  }}><title>{t("拖动节点，双击解除固定")} · {id}</title></circle>
              })}
            </g>}
            {printedKey.map((kind,index)=><g key={kind} transform={`translate(${28+index*138} 607)`}>
              <line x1="0" x2="15" stroke={palette[kind]} strokeWidth="3"/>
              <text x="21" y="4" fontSize="11">{legendName(kind)}</text>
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
              <i style={{background:palette[kind]}}/>{legendName(kind)}</span>)}</div>
            {topology&&<details className="dossier-subsection">
              <summary>站场拓扑</summary>
              {topology.groups.map(group=><div className="yard-topology-row" key={group.id}>
                <button className="station-link" onClick={()=>{setPortLine(group.id);choose(group.main[0]??group.related[0]??group.branches[0])}}>{group.name}</button>
                <small title={group.source}>{group.main.length} 段正线 · {group.related.length} 段其他已归属轨道</small>
                {!!group.branches.length&&<small>{group.branches.length} 段仅接入此线路 · 拓扑参考</small>}
                {!!group.junctions.size&&<small>{group.junctions.size} 个接轨节点</small>}
              </div>)}
              <small>{topology.junctions.length} 个同制式共节点分岔 · {topology.crossovers.length} 段渡线</small>
              <small>{topology.platforms.length} 处站台轮廓 · 站台与股道分配需独立资料</small>
              {!!topology.unassigned.length&&<small>{topology.unassigned.length} 段支线缺少唯一归属</small>}
            </details>}
            <label>{t("图上对象")}<select value={selected} onChange={event=>choose(event.target.value)}>
              <option value="">{t("点选图上对象")}</option>
              {figures.map(({object})=><option key={object.id} value={object.id}>{legendName(object.kind)} · {object.reference||object.name||object.id}</option>)}
            </select></label>
            {schematic&&editing&&<div className="yard-editor">
              {plan?.mainRows.has(selected)&&<small>{t("正线固定水平，可沿轴移动节点。")}</small>}
              <label>{t("选中轨段线型")}<select disabled={!editResult||saving||plan?.mainRows.has(selected)} value={drawing.strokes?.[selected]??''}
                onChange={event=>{
                  const strokes={...drawing.strokes}
                  if(event.target.value)strokes[selected]=event.target.value as YardStroke
                  else delete strokes[selected]
                  change({strokes})
                }}><option value="">{t("自动")}</option>{styleChoices()}</select></label>
              {editResult&&<small role="status">{editResult.blocked?t("交叉关系可能变化，已保留原走向。"):
                t("当前线型 · {0}",t(styles[editResult.style]))}</small>}
              <label>{t("出站线路")}<select value={currentLine} disabled={saving} onChange={event=>setPortLine(event.target.value)}>
                <option value="">{t("选择线路或点图边标注")}</option>
                {Object.entries(layout.lines).map(([id,member])=><option key={id} value={id}>{ports.find(p=>p.id===id)?.name??member.name}</option>)}
              </select></label>
              {line&&<>
                <small>{line.name} · {[line.origin,line.destination].filter(Boolean).join(' ↔ ')} · {line.source_ref} v{line.source_version}</small>
                {(['left','right'] as const).map(side=><label key={side}>{t(side==='left'?'图左去向':'图右去向')}
                  <input disabled={saving} maxLength={32} value={drawing.directions?.[currentLine]?.[side]??''}
                    placeholder={destination(line,layout.name,side,layout.center,schematic.axis)||t("自动方位")}
                    onChange={event=>change({directions:{...drawing.directions,[currentLine]:{
                      ...drawing.directions?.[currentLine],[side]:event.target.value,
                    }}})}/>
                </label>)}
              </>}
            </div>}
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
        <p className="muted figure-note">{t(schematic?
          "示意图保留原有连接和设施相对位置。图面尺寸按编辑参数调整。":
          "图面显示场站周边源数据。连通关系以拓扑端点为准。股道有效长度以实测或正式资料为准。")}</p>
        {(!hasTrack||!hasPlatform||layout.truncated)&&<p className="muted figure-note" role="status">
          {!hasTrack&&t("范围内缺少物理轨道。")} {!hasPlatform&&t("范围内缺少源站台轮廓。")} {layout.truncated&&t("对象较多，缩小检索范围可查看更多局部细节。")}
        </p>}
      </>}
    </div>
  </dialog>
}
