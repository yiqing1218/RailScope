import type { HistoryEvent, LineHistory } from './api'

export const lifecycleKeys=['operating','construction','planned','disused','unknown'] as const
export type Lifecycle=typeof lifecycleKeys[number]
export const lifecycleNames:Record<Lifecycle,string>={
  operating:'已开通',construction:'建设中',planned:'规划',disused:'停用',unknown:'未知',
}
export type HistoryLine={id:string;history:LineHistory;color?:string}
export type Timing='phases'|'calendar'
export type CountScope='open'|'visible'|'none'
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

export function dateAt(timeline:string[],ratio:number,timing:Timing):string {
  if(!timeline.length)return ''
  const position=Math.min(1,Math.max(0,ratio))
  if(timing==='phases')return timeline[Math.min(timeline.length-1,Math.floor(position*timeline.length+1e-8))]
  const begin=dayNumber(timeline[0])
  const end=dayNumber(timeline[timeline.length-1])
  return dayLabel(Math.floor(begin+(end-begin)*position+1e-8))
}

export function ratioAt(timeline:string[],date:string,timing:Timing) {
  const index=timeline.indexOf(date)
  if(index<0||timeline.length<2)return 0
  if(timing==='phases')return index/timeline.length
  return (dayNumber(date)-dayNumber(timeline[0]))/(dayNumber(timeline.at(-1)!)-dayNumber(timeline[0]))
}

export function eventsByEdge(history:LineHistory,date:string) {
  const last=new Map<string,HistoryEvent>()
  for(const event of history.events){
    if(event.date>date)break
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
