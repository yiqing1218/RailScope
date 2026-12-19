import type { HistoryDrawingEdge, HistoryEvent, LineHistory } from './api'
import { eventsByEdge, lifecycleKeys, type Lifecycle } from './history-model.ts'
import { drawingTrails, interpolate, measureDrawing, pointAlong, reverseDrawingTrail, upperBound, type DrawingEdge, type DrawingPoint, type MeasuredDrawing } from './rail-drawing.ts'

export type DrawingDirection='connection'|'reverse'
type StationMark={name:string;point:DrawingPoint}
type TraceEdge={id:string;reverse:boolean;start:number;path:MeasuredDrawing}
type TraceTrail={edges:TraceEdge[];starts:number[];stations:LocatedStation[];start:number;length:number;color:string;name:string}
type LocatedStation={name:string;point:DrawingPoint;offset:number;error:number}
export type MotionLayer={
  history:LineHistory;color:string;edges:Map<string,DrawingEdge>;stations:StationMark[]
}
const clamp=(value:number)=>Math.max(0,Math.min(1,value))

export function lifecycle(event:HistoryEvent):Lifecycle {
  return lifecycleKeys.includes(event.status as Lifecycle)?event.status as Lifecycle:'unknown'
}

export function drawingEndpoints(edge:HistoryDrawingEdge|undefined):[string|null,string|null] {
  if(!edge)return [null,null]
  const [begin,end]=edge.interval??[0,1]
  const cut=(offset:number)=>`clip:${edge.edge_id}:${offset.toFixed(8)}`
  return [begin===0?edge.from_node:cut(begin),end===1?edge.to_node:cut(end)]
}

function projectStation(station:StationMark,edge:TraceEdge):LocatedStation|undefined {
  let best:LocatedStation|undefined
  const {points,distances}=edge.path
  for(let i=1;i<points.length;i++){
    const a=points[i-1], b=points[i]
    const x=b[0]-a[0], y=b[1]-a[1]
    const length=distances[i]-distances[i-1]
    if(!length)continue
    const fraction=clamp(((station.point[0]-a[0])*x+(station.point[1]-a[1])*y)/(length*length))
    const point=interpolate(a,b,fraction)
    const error=Math.hypot(point[0]-station.point[0],point[1]-station.point[1])
    if(error>180||best&&error>=best.error)continue
    best={name:station.name,point,offset:edge.start+distances[i-1]+fraction*length,error}
  }
  return best
}

export function stationOffsets(edges:Map<string,DrawingEdge>,stations:StationMark[]){
  const measured=[...edges.values()].map(edge=>({id:edge.id,path:measureDrawing(edge.points),start:0,reverse:false}))
  return stations.flatMap(station=>{
    let best:(LocatedStation&{id:string})|undefined
    for(const edge of measured){
      const candidate=projectStation(station,edge)
      if(candidate&&(!best||best.error>candidate.error))best={...candidate,id:edge.id}
    }
    return best?[best]:[]
  })
}

function locateStations(trails:TraceTrail[],stations:StationMark[]){
  for(const station of stations){
    let best:{trail:TraceTrail;match:LocatedStation}|undefined
    for(const trail of trails)for(const edge of trail.edges){
      const match=projectStation(station,edge)
      if(match&&(!best||match.error<best.match.error))best={trail,match}
    }
    if(best)best.trail.stations.push(best.match)
  }
  for(const trail of trails)trail.stations.sort((a,b)=>a.offset-b.offset)
}

export function planHistoryMotion(layers:MotionLayer[],stage:string,visible:Record<Lifecycle,boolean>,direction:DrawingDirection) {
  const tracks=new Map<string,{edge:TraceEdge;trail:TraceTrail}>()
  const trails:TraceTrail[]=[]
  let length=0
  const states=layers.map(({history})=>({now:eventsByEdge(history,stage),before:eventsByEdge(history,stage,false)}))
  for(const [index,layer] of layers.entries()){
    const {now,before}=states[index]
    const changed=new Map<HistoryEvent,DrawingEdge[]>()
    const connections=new Set<string>()
    for(const [id,event] of now){
      const edge=layer.edges.get(id)
      if(!edge)continue
      const changedStatus=event.date===stage&&before.get(id)?.status!==event.status
      if(changedStatus&&visible[lifecycle(event)]){
        const list=changed.get(event)??[]
        list.push(edge)
        changed.set(event,list)
      }else if(before.has(id)){
        if(edge.from)connections.add(edge.from)
        if(edge.to)connections.add(edge.to)
      }
    }
    const local:TraceTrail[]=[]
    for(const edges of changed.values()){
      const routes=drawingTrails(edges).map(trail=>{
        const a=trail[0].from, b=trail.at(-1)!.to
        return b&&connections.has(b)&&(!a||!connections.has(a))?reverseDrawingTrail(trail):trail
      })
      if(direction==='reverse')routes.reverse()
      for(const route of routes){
        const directed=direction==='reverse'?reverseDrawingTrail(route):route
        let offset=0
        const trace=directed.flatMap(edge=>{
          const path=measureDrawing(edge.points)
          if(!path.length)return []
          const result={id:edge.id,reverse:edge.reversed,start:offset,path}
          offset+=path.length
          return [result]
        })
        if(!trace.length)continue
        const trail:TraceTrail={edges:trace,starts:trace.map(edge=>edge.start),stations:[],start:length,
          length:offset,color:layer.color,name:layer.history.name}
        length+=offset
        for(const edge of trace)tracks.set(index+':'+edge.id,{edge,trail})
        trails.push(trail)
        local.push(trail)
      }
    }
    locateStations(local,layer.stations)
  }
  const starts=trails.map(trail=>trail.start)
  const onTrail=(trail:TraceTrail,offset:number)=>{
    const edge=trail.edges[Math.max(0,upperBound(trail.starts,offset)-1)]
    return pointAlong(edge.path,offset-edge.start).point
  }
  return {
    states,
    sample(progress:number){
      const traveled=clamp(progress)*length
      const trail=trails[Math.max(0,upperBound(starts,traveled)-1)]
      if(!trail||progress>=1)return undefined
      const offset=traveled-trail.start
      const point=onTrail(trail,offset)
      const ahead=onTrail(trail,Math.min(trail.length,offset+Math.min(1300,trail.length*.08)))
      const behind=onTrail(trail,Math.max(0,offset-Math.min(900,trail.length*.05)))
      const center=interpolate(interpolate(behind,ahead,.66),point,.7)
      const fraction=offset/trail.length
      const ease=(x:number)=>{const n=clamp(x);return n*n*(3-2*n)}
      const follow=trail.length>=350?Math.min(ease(fraction/.16),ease((1-fraction)/.18)):0
      const nextIndex=trail.stations.findIndex(station=>station.offset>=offset)
      const next=nextIndex<0?undefined:trail.stations[nextIndex]
      const last=nextIndex<0?trail.stations.at(-1):trail.stations[nextIndex-1]
      const previous=trails[Math.max(0,upperBound(starts,traveled)-1)-1]
      const camera=previous?interpolate(onTrail(previous,previous.length),center,ease(fraction/.18)):center
      return {point,center,camera,follow,name:trail.name,color:trail.color,last,next}
    },
    drawn(index:number,id:string,progress:number){
      const track=tracks.get(index+':'+id)
      if(!track)return undefined
      const {trail,edge}=track
      const offset=clamp(progress)*length-trail.start-edge.start
      return {offset,path:edge.path,reverse:edge.reverse}
    },
  }
}
