import type { ChartStop, EdgeRef, Stop } from './operations-api'

export type TimeField = 'arrival_time_s'|'departure_time_s'
export type ChartPoint = {time:number;position:number;index:number;field:TimeField}
export const lastServiceSecond=7*86400

export function anchoredDistance(stop:Stop, edges:EdgeRef[]) {
  const edge=edges[stop.stop_edge_sequence??-1]
  const offset=stop.stop_offset_m
  return edge&&edge.edge_id===stop.stop_edge_id&&offset!=null&&offset>=0&&offset<=edge.end_distance_m-edge.start_distance_m+.00001
    ? edge.start_distance_m+offset : null
}

export function plotSegments(stops:ChartStop[], distance:boolean) {
  const segments:ChartPoint[][]=[]
  let segment:ChartPoint[]=[]
  let missing=0
  stops.forEach((stop,index)=>{
    const position=distance?stop.distance_m:index
    const arrival=stop.arrival_time_s
    const departure=stop.departure_time_s
    if(position==null||!Number.isFinite(position)||(arrival==null&&departure==null)){
      if(segment.length)segments.push(segment)
      segment=[]
      missing++
      return
    }
    if(arrival!=null)segment.push({time:arrival,position,index,field:'arrival_time_s'})
    if(departure!=null&&departure!==arrival)segment.push({time:departure,position,index,field:'departure_time_s'})
  })
  if(segment.length)segments.push(segment)
  return {segments,missing}
}

export function retime(stops:Stop[], index:number, field:TimeField, time:number) {
  const stop=stops[index]
  if(!stop||!Number.isFinite(time))return stops
  const previous=stops[index-1]
  const next=stops[index+1]
  const lower=previous?.departure_time_s??previous?.arrival_time_s??0
  const upper=next?.arrival_time_s??next?.departure_time_s??lastServiceSecond
  // Equal times at a single stop are represented by one handle on the chart.
  const together=stop.pass_through||stop.arrival_time_s===stop.departure_time_s
  const min=!together&&field==='departure_time_s'?(stop.arrival_time_s??lower):lower
  const max=!together&&field==='arrival_time_s'?(stop.departure_time_s??upper):upper
  if(min>max)return stops
  const value=Math.min(max,Math.max(min,Math.round(time)))
  if(value===stop[field])return stops
  const changed=together?{...stop,arrival_time_s:value,departure_time_s:value}:{...stop,[field]:value}
  return stops.map((item,i)=>i===index?changed:item)
}
