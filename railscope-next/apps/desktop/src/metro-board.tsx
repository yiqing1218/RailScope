import {useEffect,useMemo,useRef,useState} from 'react'
import {Crosshair,Play} from 'lucide-react'
import type {MetroAtlas,HistoryEvent} from './api'
import type {HistoryLine} from './history-model'
import {historyColor,paintReference,referencePaths} from './history-video'
import {localProjection,type DrawingPoint} from './rail-drawing'
import {t} from './i18n'
import {saveCanvas} from './presentation'
import {urbanLinePaint,type UrbanPalette} from './urban-palette'

type Track=MetroAtlas['tracks'][number]
type Category=Track['status']
type Project={name:string;color:string;tracks:Track[];history?:HistoryLine}
const clean=(name:string)=>name.replace(/^上海(地铁|轨道交通)/,'')
const linesOf=(g:Track['geometry'])=>g.type==='LineString'?[g.coordinates]:g.type==='MultiLineString'?g.coordinates:[]

function projects(atlas:MetroAtlas,lines:HistoryLine[],palette?:UrbanPalette){
  const byName=new Map<string,Project>()
  const byEdge=new Map<string,Project>()
  for(const track of atlas.tracks){
    const name=clean(track.name)
    if(!byName.has(name))byName.set(name,{name,color:urbanLinePaint(palette,name,'上海')?.color??historyColor(track.color,byName.size),tracks:[]})
    const project=byName.get(name)!
    project.tracks.push(track)
    byEdge.set(track.id,project)
  }
  // Titles are display groups only. A dated record must share physical IDs.
  for(const line of lines){
    const counts=new Map<Project,number>()
    for(const edge of Object.values(line.history.drawing_edges??{})){
      const project=byEdge.get(edge.edge_id)
      if(project)counts.set(project,(counts.get(project)??0)+1)
    }
    const project=[...counts].sort((a,b)=>b[1]-a[1])[0]?.[0]
    if(project&&!project.history){
      project.history=line
      if(line.color)project.color=line.color
    }
  }
  return [...byName.values()].sort((a,b)=>a.name.localeCompare(b.name,'zh',{numeric:true}))
}

function projectMap(canvas:HTMLCanvasElement,atlas:MetroAtlas,groups:Project[],project:Project,
  category:Category,focus:boolean,stage?:HistoryEvent){
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error(t("无法创建出图画布"))
  const unit=canvas.width/1080,height=canvas.height/unit
  ctx.setTransform(unit,0,0,unit,0,0)
  ctx.fillStyle='#f7f9fa';ctx.fillRect(0,0,1080,height)
  const projectPoint=localProjection([121.48,31.22])
  const bounds=[Infinity,Infinity,-Infinity,-Infinity]
  const segment=stage&&project.history?stage.edge_ids.map(id=>project.history!.history.edges[id]).filter(Boolean):[]
  const shapes=focus&&segment.length?segment:(focus?project.tracks:atlas.tracks).map(track=>track.geometry)
  for(const shape of shapes)for(const path of linesOf(shape))for(const point of path){
    const [x,y]=projectPoint(point)
    bounds[0]=Math.min(bounds[0],x);bounds[1]=Math.min(bounds[1],y)
    bounds[2]=Math.max(bounds[2],x);bounds[3]=Math.max(bounds[3],y)
  }
  const [w,s,e,n]=bounds
  const scale=Math.min(940/Math.max(e-w,3500),(height-176)/Math.max(n-s,3500))
  const screen=([x,y]:DrawingPoint):DrawingPoint=>[540+(x-(w+e)/2)*scale,height/2+16-(y-(s+n)/2)*scale]
  const [x,y]=screen([0,0])
  ctx.save()
  ctx.beginPath();ctx.rect(0,72,1080,height-112);ctx.clip()
  ctx.translate(x,y);ctx.scale(scale,-scale)
  paintReference(ctx,referencePaths(atlas.base,projectPoint),scale,false,true)
  const line=(geometry:Track['geometry'],color:string,width:number,dash:boolean)=>{
    ctx.beginPath()
    for(const path of linesOf(geometry))path.forEach((p,i)=>i?ctx.lineTo(...projectPoint(p)):ctx.moveTo(...projectPoint(p)))
    ctx.strokeStyle=color;ctx.lineWidth=width/scale;ctx.setLineDash(dash?[7/scale,5/scale]:[]);ctx.stroke()
  }
  ctx.lineCap='round';ctx.lineJoin='round'
  for(const group of groups)if(group!==project)for(const track of group.tracks){
    line(track.geometry,'#bac8cf',1.25,track.status==='construction')
  }
  for(const status of ['operating','construction'] as const)for(const track of project.tracks){
    if(track.status!==status)continue
    line(track.geometry,'#ffffff',7,false)
    line(track.geometry,segment.length?'#a9bac4':project.color,status===category?4.8:3.7,status==='construction')
  }
  for(const g of segment){line(g,'#ffffff',8,false);line(g,project.color,5,stage?.status==='construction')}
  ctx.restore()
  const previous:DrawingPoint[]=[]
  for(const station of project.history?.stations??[]){
    const [sx,sy]=screen(projectPoint(station.point))
    if(sx<8||sx>1068||sy<88||sy>height-47)continue
    ctx.strokeStyle=project.color;ctx.lineWidth=2;ctx.fillStyle='#fff'
    ctx.beginPath();ctx.arc(sx,sy,4,0,Math.PI*2);ctx.fill();ctx.stroke()
    const right=sx+station.name.length*14+9
    if(right>1075||previous.some(([px,py])=>Math.abs(py-sy)<18&&Math.abs(px-sx)<95))continue
    previous.push([sx,sy])
    ctx.font='600 13px Microsoft YaHei UI';ctx.strokeStyle='#fff';ctx.lineWidth=4;ctx.fillStyle='#203747'
    ctx.strokeText(station.name,sx+7,sy-5);ctx.fillText(station.name,sx+7,sy-5)
  }
  ctx.fillStyle='#152e3f';ctx.font='bold 25px Microsoft YaHei UI'
  ctx.fillText(t("上海地铁")+' · '+project.name,24,34)
  ctx.font='15px Microsoft YaHei UI';ctx.fillStyle='#4c6473'
  ctx.fillText(stage?stage.date+'   '+stage.name:t("快照轨道 · 实线已开通，虚线在建"),24,60,1020)
  ctx.fillText(atlas.snapshot+'   ·   © OpenStreetMap contributors   ·   '+t("自动参考"),24,height-14)
}

export function MetroBoard({category,atlas,lines,palette,replay}:{category:Category;atlas:MetroAtlas;lines:HistoryLine[];palette?:UrbanPalette;
  replay:(id:string,date:string)=>void}){
  const groups=useMemo(()=>projects(atlas,lines,palette),[atlas,lines,palette])
  const matches=groups.filter(group=>group.tracks.some(track=>track.status===category))
  const [selected,setSelected]=useState('')
  const [event,setEvent]=useState<HistoryEvent>()
  const [focus,setFocus]=useState(true)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const canvas=useRef<HTMLCanvasElement>(null)
  const active=matches.find(group=>group.name===selected)??matches.find(group=>group.history)??matches[0]
  const history=active?.history
  const stage=history?.history.events.includes(event!)?event:undefined
  useEffect(()=>{
    if(canvas.current&&active)projectMap(canvas.current,atlas,groups,active,category,focus,stage)
  },[atlas,active,groups,category,focus,stage])
  async function render(){
    setBusy(true);setError('')
    try{
      const image=document.createElement('canvas')
      image.width=3840;image.height=2400
      projectMap(image,atlas,groups,active,category,focus,stage)
      await saveCanvas(image,active.name+'-'+(stage?.date??atlas.snapshot))
    }catch(cause){setError(String(cause))}finally{setBusy(false)}
  }
  if(!active)return <p className="research-body">{t("当前快照没有匹配的具名轨道。")}</p>
  return <div className="metro-board">
    <nav aria-label={t("线路目录")}>
      <strong>{t("{0} 组具名轨道",matches.length)}</strong>
      {matches.map(group=><button key={group.name} aria-pressed={active===group} onClick={()=>{
        setSelected(group.name);setEvent(undefined)
      }}>
        <i style={{background:group.color}}/>{group.name}
        <small>{group.history?t("{0} 个事件",group.history.history.events.length):t("快照")}</small>
      </button>)}
    </nav>
    <section>
      <div className="figure-toolbar">
        <strong>{active.name}</strong>
        <span className="board-open">{t("已开通")} · {active.tracks.filter(t=>t.status==='operating').length}</span>
        <span className="board-work">{t("建设中")} · {active.tracks.filter(t=>t.status==='construction').length}</span>
        <small>{t("按物理轨段计数")}</small>
        <button className="secondary compact" onClick={()=>setFocus(!focus)}><Crosshair size={14}/>{t(focus?"查看全网":"聚焦线路")}</button>
        <button className="secondary compact" disabled={busy} onClick={()=>void render()}>{t("渲染 4K 图")}</button>
      </div>
      <canvas width={1728} height={1080} ref={canvas} aria-label={t("分段建设图")}/>
      <small>{t("按快照线名汇总，背景为现状参考。灰线为其他线路，虚线为在建轨段。")}</small>
      {atlas.truncated&&<small>{t("参考图层达到显示上限。")}</small>}
      {error&&<small role="alert">{error}</small>}
    </section>
    <aside>
      <strong>{t("分段里程碑")}</strong>
      <button className="secondary compact" aria-pressed={!stage} onClick={()=>setEvent(undefined)}>{t("整线现状")}</button>
      {history?<>
        <div className="metro-events">
          {history.history.events.map((item,i)=><button key={i} aria-pressed={item===stage}
            data-status={item.status} onClick={()=>{setEvent(item);setFocus(true)}}>
            <time>{item.date}</time><span>{item.name}</span>
          </button>)}
        </div>
        <button className="primary compact" onClick={()=>replay(history.id,(stage??history.history.events[0]).date)}>
          <Play size={13}/>{t(stage?"从此阶段播放":"播放线路历史")}
        </button>
        {(stage?.source??history.history.source)&&<small>{t("来源")} · {(stage?.source??history.history.source)?.reference}</small>}
      </>:<small>{t("暂无关联日期。仅按当前快照着色。")}</small>}
    </aside>
  </div>
}
