import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from 'react'
import { ChevronLeft, ChevronRight, Maximize2, Minus, Plus } from 'lucide-react'
import { t } from './i18n'
import { formatTime, opsApi, trustLabel, type ChartRun, type ChartStop, type Corridor, type CorridorChart, type Run, type RunDetail } from './operations-api'
import { FigureActions } from './presentation'
import { anchoredDistance, lastServiceSecond, plotSegments, retime, type ChartPoint } from './run-chart-model'

const left=151, right=972, top=25, bottom=313, width=1000, height=350
const grid='#dce5ee', ink='#243c53', muted='#48647a', accent='#086c9c'
const minute=(time:number)=>formatTime(time).slice(0,-3)
type Domain=[number,number]
type Props={
  snapshot:string; date:string; selected:string; detail?:RunDetail; editor?:Run; corridor?:Corridor; draftCorridor?:Corridor;
  runRevision:Run[]; time:number; distance:number|null; seek:(time:number)=>void;
  select:(id:string)=>void; edit:(run:Run)=>void; openYard:(stop:ChartStop)=>void;
  focus:()=>void
}

function ticks(start:number,end:number) {
  const step=[60,120,300,600,900,1800,3600,7200,14400,28800,43200,86400].find(s=>(end-start)/s<=7)??86400
  const result=[]
  for(let tick=Math.ceil(start/step)*step;tick<=end;tick+=step)result.push(tick)
  return result
}

export function RunChart({snapshot,date,selected,detail,editor,corridor,draftCorridor,runRevision,time,distance,seek,select,edit,openYard,focus}:Props) {
  const [choice,setChoice]=useState<'single'|'corridor'>()
  const compare=!!corridor&&!editor&&(choice==='corridor'||!selected)
  const [axis,setAxis]=useState<'auto'|'distance'|'stations'>('auto')
  const [windowRange,setWindowRange]=useState<Domain>()
  const [result,setResult]=useState<CorridorChart>()
  const [error,setError]=useState('')
  const [drag,setDrag]=useState<{point:ChartPoint;time:number}>()
  const [hover,setHover]=useState<number>()
  const svg=useRef<SVGSVGElement>(null)
  const clip=useId()
  const zone=detail?.run.time_zone??'Asia/Shanghai'
  const corridorId=corridor?.id
  const version=corridor?.version
  useEffect(()=>{
    setResult(undefined);setError('')
    if(!compare||!corridorId||version==null)return
    let alive=true
    void opsApi.corridorChart(snapshot,corridorId,version,date,zone).then(data=>{if(alive)setResult(data)})
      .catch(cause=>{if(alive)setError(String(cause))})
    return ()=>{alive=false}
  },[compare,corridorId,version,snapshot,date,zone,runRevision])
  const ready=result?.corridor_id===corridorId&&result?.version===version&&result?.service_date===date&&result?.time_zone===zone?result:undefined
  useEffect(()=>{setWindowRange(undefined);setHover(undefined);setDrag(undefined)},[compare,corridorId,version,date,axis,compare?undefined:detail?.run.id,editor?.id])

  const single=useMemo<ChartRun|undefined>(()=>{
    if(editor){
      const names=new Map(detail?.chart.map(stop=>[stop.station_id,stop.station_name]))
      const stops=editor.stops.map(stop=>({...stop,station_name:names.get(stop.station_id),distance_m:anchoredDistance(stop,draftCorridor?.edge_refs??[])}))
      return {run_id:editor.id,train_number:editor.train_number,stops}
    }
    return detail?{run_id:detail.run.id,train_number:detail.run.train_number,stops:detail.chart}:undefined
  },[editor,detail,draftCorridor])
  const anchors=single?.stops.filter(stop=>stop.distance_m!=null).length??0
  const byDistance=compare||!!single&&anchors>=2&&(axis==='distance'||axis==='auto'&&anchors===single.stops.length)
  const staged=useMemo(()=>{
    const source=compare?ready?.runs??[]:single?[single]:[]
    return source.map(run=>({...run,...plotSegments(run.stops,byDistance)}))
  },[compare,ready,single,byDistance])
  const graph=useMemo(()=>{
    const all=staged.flatMap(run=>run.segments.flat())
    const times=all.map(point=>point.time)
    const start=times.length?Math.min(...times):0
    const end=times.length?Math.max(...times):86400
    const pad=Math.max(60,Math.min(900,(end-start)*.035))
    return {all,start:Math.max(0,start-pad),end:Math.min(lastServiceSecond,end+pad)}
  },[staged])
  const [start,end]=windowRange??[graph.start,graph.end]
  const span=end-start
  const maxPosition=Math.max(1,byDistance
    ? (compare?ready?.length_m:draftCorridor?.edge_refs.at(-1)?.end_distance_m??detail?.corridor?.edge_refs.at(-1)?.end_distance_m)
      ??Math.max(0,...graph.all.map(point=>point.position))
    : (single?.stops.length??1)-1)
  const x=(second:number)=>left+(second-start)/span*(right-left)
  const y=(position:number)=>top+position/maxPosition*(bottom-top)
  const chartStops=single?.stops??[]
  const rows:{position:number;stop?:ChartStop}[]=[]
  if(compare){
    const stations=new Map<number,ChartStop>()
    for(const run of staged)for(const stop of run.stops){
      if(stop.distance_m!=null&&!stations.has(Math.round(stop.distance_m)))stations.set(Math.round(stop.distance_m),stop)
    }
    for(const [position,stop] of [...stations].sort((a,b)=>a[0]-b[0]))rows.push({position,stop})
    if(!rows.length)for(const fraction of [0,.25,.5,.75,1])rows.push({position:fraction*maxPosition})
  }else{
    chartStops.forEach((stop,index)=>{
      const position=byDistance?stop.distance_m:index
      if(position!=null)rows.push({position,stop})
    })
  }
  let previousY=-100
  const labeledRows=rows.filter(row=>{
    const at=y(row.position)
    if(at-previousY<17)return false
    previousY=at
    return true
  })
  const label=compare?corridor?.name??'':single?.train_number??''
  const verification=editor?t('草稿'):compare&&corridor?t(trustLabel[corridor.verification_status]):
    detail?.corridor?t(trustLabel[detail.corridor.verification_status]):t('未绑定通道')
  const title=[label,t('时间—距离运行图')].filter(Boolean).join(' · ')
  const subtitle=[date,zone,verification,byDistance?t('通道里程'):t('站序等距'),snapshot].join(' · ')
  const lines=staged.filter(run=>run.segments.length)
  function setDomain(from:number,length:number) {
    const size=Math.min(graph.end-graph.start,Math.max(120,length))
    const begin=Math.max(graph.start,Math.min(graph.end-size,from))
    setWindowRange([begin,begin+size])
  }
  function cursor(event:PointerEvent<SVGSVGElement>){
    const svg=event.currentTarget
    const matrix=svg.getScreenCTM()
    if(!matrix)return
    const point=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse())
    return {time:Math.round(start+(point.x-left)/(right-left)*span),py:point.y,px:point.x}
  }
  function move(event:PointerEvent<SVGSVGElement>){
    const point=cursor(event)
    if(!point)return
    if(drag){setDrag({...drag,time:point.time});return}
    if(point.px<left||point.px>right||point.py<top||point.py>bottom){setHover(undefined);return}
    setHover(point.time)
  }
  return <section className="run-chart" aria-label={t("运行图")}>
    <div className="figure-toolbar">
      <div className="figure-heading"><strong>{label||t("时间—距离运行图")}</strong><small>{subtitle}</small></div>
      {corridor&&!editor&&<div className="ops-actions">
        <button className="secondary compact" disabled={!single} aria-pressed={!compare} onClick={()=>setChoice('single')}>{t("单车")}</button>
        <button className="secondary compact" aria-pressed={compare} onClick={()=>setChoice('corridor')}>{t("同通道对比")}</button>
      </div>}
      {!compare&&single&&<label>{t("纵轴")} <select value={axis} onChange={event=>setAxis(event.target.value as typeof axis)}>
        <option value="auto">{t("自动")}</option><option value="distance" disabled={anchors<2}>{t("通道里程")}</option>
        <option value="stations">{t("站序等距")}</option>
      </select></label>}
      <button className="secondary compact" onClick={focus}><Maximize2 size={13}/>{t("聚焦运行图")}</button>
      <FigureActions svg={svg} title={title} caption={subtitle} disabled={!lines.length}/>
    </div>
    {error&&<p role="alert" className="error-text">{error}</p>}
    {!lines.length&&!error&&<p className="muted">{compare&&!ready?t("正在读取通道车次…"):compare?t("此运营日的通道暂无可绘制的已锚定车次。"):t("选择车次或单向通道查看运行图。")}</p>}
    {!!lines.length&&<>
      <div className="figure-toolbar chart-navigation">
        <button type="button" className="icon framed" aria-label={t("向前移动时窗")} disabled={start<=graph.start} onClick={()=>setDomain(start-.45*span,span)}><ChevronLeft size={15}/></button>
        <button type="button" className="icon framed" aria-label={t("向后移动时窗")} disabled={end>=graph.end} onClick={()=>setDomain(start+.45*span,span)}><ChevronRight size={15}/></button>
        <button type="button" className="icon framed" aria-label={t("缩小时间轴")} disabled={span>=graph.end-graph.start} onClick={()=>setDomain(start-.25*span,span*1.5)}><Minus size={14}/></button>
        <button type="button" className="icon framed" aria-label={t("放大时间轴")} disabled={span<=120} onClick={()=>setDomain(start+.2*span,span*.6)}><Plus size={14}/></button>
        <button type="button" className="secondary compact" onClick={()=>setWindowRange(undefined)}>{t("完整时段")}</button>
        <small>{hover==null?`${minute(start)} – ${minute(end)}`:minute(hover)}</small>
        {compare&&<small>{t("{0} 趟可绘制 · {1} 趟缺锚点",lines.length,staged.length-lines.length)}</small>}
        {compare&&!!ready?.omitted&&<small>{t("{0} 趟超出图面容量",ready.omitted)}</small>}
        {byDistance&&staged.some(run=>run.missing>0)&&<small>{t("缺少里程锚点处留空")}</small>}
        {detail?.run.status==='cancelled'&&!compare&&<small>{t("取消")}</small>}
        {!!chartStops.length&&<label>{t("站场平面图")} <select aria-label={t("打开沿途站场")} value="" onChange={event=>{
          const stop=chartStops[Number(event.target.value)]
          if(stop)openYard(stop)
        }}><option value="">{t("选择车站")}</option>{chartStops.map((stop,index)=><option key={index} value={index}>{stop.station_name??stop.station_id}</option>)}</select></label>}
      </div>
      <div className="figure-scroll"><svg ref={svg} viewBox={`0 0 ${width} ${height}`} aria-label={title} role="group"
        fontFamily="system-ui,Microsoft YaHei,sans-serif" fontSize="12" fill={ink}
        onPointerMove={move} onPointerLeave={()=>setHover(undefined)}
        onPointerCancel={()=>setDrag(undefined)}
        onPointerUp={event=>{
          const point=cursor(event)
          if(drag&&editor){
            const stops=retime(editor.stops,drag.point.index,drag.point.field,point?.time??drag.time)
            if(stops!==editor.stops)edit({...editor,stops})
            setDrag(undefined)
          }else if(point&&point.px>=left&&point.px<=right&&point.py>=top&&point.py<=bottom&&!editor){
            seek(point.time)
          }
        }}>
        <title>{title}</title><desc>{subtitle}</desc>
        <rect width={width} height={height} fill="#fff"/>
        <defs><clipPath id={clip}><rect x={left} y={top-4} width={right-left} height={bottom-top+8}/></clipPath></defs>
        {labeledRows.map(({position,stop},index)=><g key={index}>
          <line x1={left} x2={right} y1={y(position)} y2={y(position)} stroke={grid}/>
          <text x={left-9} y={y(position)+4} textAnchor="end" fill={muted}>
            <title>{stop?.station_name??stop?.station_id}</title>
            {(stop?.station_name??stop?.station_id??'').slice(0,16)}{byDistance&&` ${(position/1000).toFixed(1)}`}
          </text>
        </g>)}
        {ticks(start,end).map(second=><g key={second}>
          <line x1={x(second)} x2={x(second)} y1={top} y2={bottom} stroke={grid}/>
          <text x={x(second)} y={bottom+23} textAnchor="middle" fill={muted}>{minute(second)}</text>
        </g>)}
        <path d={`M${left} ${top}V${bottom}H${right}`} fill="none" stroke="#9eafbd"/>
        <g clipPath={`url(#${clip})`}>
          {lines.map(run=>{
            const active=run.run_id===selected
            const color=compare&&!active?'#486f99':accent
            return <g key={run.run_id} fill={color} stroke={color} opacity={compare&&!active ? .58 : 1}>
              <title>{run.train_number}</title>
              {run.segments.map((segment,i)=>{
                const coordinate=(point:ChartPoint)=>x(drag&&drag.point.index===point.index&&drag.point.field===point.field?drag.time:point.time)
                const points=segment.map(point=>`${coordinate(point)},${y(point.position)}`).join(' ')
                return <g key={i}>
                  {segment.length===1?<circle cx={coordinate(segment[0])} cy={y(segment[0].position)} r={3}/>:
                    <polyline points={points} fill="none" strokeWidth={active||!compare?2:1.35}/>}
                  {compare&&segment.length>1&&<polyline data-interactive points={points} fill="none" stroke="transparent" strokeWidth={10}
                    className="chart-hit" onPointerUp={()=>select(run.run_id)}/>}
                  {editor&&segment.map(point=><circle key={`${point.index}-${point.field}`} cx={coordinate(point)} cy={y(point.position)} r={4.5}
                    stroke="#fff" className="time-handle" onPointerDown={event=>{
                      event.preventDefault()
                      svg.current?.setPointerCapture(event.pointerId)
                      setDrag({point,time:point.time})
                    }}><title>{minute(point.time)}</title></circle>)}
                </g>
              })}
            </g>
          })}
          {time>=start&&time<=end&&<line x1={x(time)} x2={x(time)} y1={top} y2={bottom} stroke="#087c65" strokeDasharray="4 3"/>}
          {time>=start&&time<=end&&distance!=null&&byDistance&&<circle cx={x(time)} cy={y(distance)} r={4} fill="#087c65"/>}
        </g>
      </svg></div>
    </>}
  </section>
}
