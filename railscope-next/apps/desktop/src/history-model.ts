import type { FocusStation, HistoryEvent, LineHistory } from './api'

export const lifecycleKeys=['operating','construction','planned','disused','unknown'] as const
export type Lifecycle=typeof lifecycleKeys[number]
export const lifecycleNames:Record<Lifecycle,string>={
  operating:'已开通',construction:'建设中',planned:'规划',disused:'停用',unknown:'未知',
}
export type HistoryLine={id:string;history:LineHistory;color?:string;mode?:'rail'|'metro';stations?:FocusStation[];context?:import('geojson').Geometry}
export type Timing='phases'|'calendar'
export type CountScope='open'|'visible'|'none'
export type PlaybackFrame={date:string;stage:string;growth:number}
const dayMillis=86400000
const dayNumber=(date:string)=>Date.parse(date+'T00:00:00Z')/dayMillis
const dayLabel=(day:number)=>new Date(day*dayMillis).toISOString().slice(0,10)

export function historyTimeline(lines:HistoryLine[],from:string,to:string) {
  if(!from||!to||from>to||!Number.isFinite(dayNumber(from)+dayNumber(to)))return []
  const dates=new Set([from,to])
  for(const {history} of lines)for(const event of history.events){
    if(event.date>=from&&event.date<=to)dates.add(event.date)
  }
  return [...dates].sort()
}

export function historyPlayback(timeline:string[],timing:Timing) {
  const days=timeline.map(dayNumber)
  const span=(days.at(-1)??0)-(days[0]??0)
  const calendar=timing==='calendar'&&span>0
  const growthLength=(calendar ? .46 : .82)/Math.max(1,timeline.length)
  let offset=0
  const shots=timeline.map((stage,index)=>{
    const gap=index+1<days.length?days[index+1]-days[index]:0
    const length=calendar ? .56/timeline.length+.44*gap/span : 1/timeline.length
    const shot={stage,start:offset,end:offset+length,gap,day:days[index]}
    offset=shot.end
    return shot
  })
  return {
    seek:(stage:string,settled=false)=>{
      const shot=shots.find(item=>item.stage===stage)
      return shot?shot.start+(settled?growthLength:0):0
    },
    frame(ratio:number):PlaybackFrame {
      const position=Math.min(1,Math.max(0,ratio))
      const shot=shots.find(item=>position<item.end-1e-9)??shots.at(-1)
      if(!shot)return {date:'',stage:'',growth:1}
      const spent=Math.max(0,position-shot.start)
      const growth=Math.min(1,spent/growthLength)
      const paused=Math.max(0,spent-growthLength)/Math.max(1e-9,shot.end-shot.start-growthLength)
      const elapsedDays=calendar&&shot.gap?Math.min(shot.gap-1,Math.floor(paused*shot.gap)):0
      return {stage:shot.stage,date:elapsedDays?dayLabel(shot.day+elapsedDays):shot.stage,growth}
    },
  }
}

export function eventsByEdge(history:LineHistory,date:string,includeDate=true) {
  const last=new Map<string,HistoryEvent>()
  for(const event of history.events){
    if(event.date>date||(!includeDate&&event.date===date))break
    for(const id of event.edge_ids)if(history.edges[id])last.set(id,event)
  }
  return last
}

export function historyScene(lines:HistoryLine[],date:string,visible:Record<Lifecycle,boolean>,count:CountScope) {
  const sections=new Set<string>()
  const networks=new Set<string>()
  const changes:{id:string;line:string;event:HistoryEvent;source:LineHistory['source']}[]=[]
  const states=lines.map(({id,history})=>{
    const edges=eventsByEdge(history,date)
    for(const event of new Set(edges.values())){
      const status=lifecycleKeys.includes(event.status as Lifecycle)?event.status as Lifecycle:'unknown'
      if((count==='open'&&status==='operating')||(count==='visible'&&visible[status])){
        sections.add(JSON.stringify([id,event.code]))
        networks.add(id)
      }
    }
    history.events.forEach((event,index)=>{
      if(event.date===date)changes.push({id:`${id}:${index}`,line:history.name,event,source:event.source??history.source})
    })
    return {id,edges}
  })
  return {states,changes,sections:sections.size,networks:networks.size}
}
