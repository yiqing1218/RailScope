import type { Position } from 'geojson'
import type { DrawingSettings, LayoutKind, LayoutObject, StationLayout } from './api'
import { drawingTrails, interpolate, localProjection, upperBound, type DrawingPoint } from './rail-drawing.ts'

export const stationTrackKinds=new Set<LayoutKind>(['main','track','yard','siding','spur','crossover'])

export const defaultDrawing:DrawingSettings={
  learn:true,pins:{},detail:.2,free_alignment:false,turnout_angle:45,
  axis_deg:null,body_start_m:null,body_end_m:null,body_scale:.72,left_scale:1.35,right_scale:1.35,track_spacing:2.7,straighten:.9,
}
const radians=Math.PI/180

export function normalizeAxis(angle:number){
  return angle>90?angle-180:angle< -90?angle+180:angle
}

export function closestDistance(a:DrawingPoint,b:DrawingPoint) {
  const dx=b[0]-a[0], dy=b[1]-a[1]
  const length2=dx*dx+dy*dy
  const fraction=length2?Math.min(1,Math.max(0,-(a[0]*dx+a[1]*dy)/length2)):0
  return Math.hypot(a[0]+dx*fraction,a[1]+dy*fraction)
}

export function stationAxis(layout:StationLayout,selected?:LayoutObject) {
  const projection=localProjection(layout.center)
  let best=Infinity
  let axis=0
  const candidates=selected?[selected]:layout.objects
  for(const object of candidates){
    if(!stationTrackKinds.has(object.kind)||object.geometry.type!=='LineString')continue
    if(!selected&&(object.mode!==layout.mode||object.status!=='operating'))continue
    const points=object.geometry.coordinates.map(projection)
    for(let i=1;i<points.length;i++){
      const a=points[i-1], b=points[i]
      const dx=b[0]-a[0], dy=b[1]-a[1]
      if(Math.hypot(dx,dy)<20)continue
      const score=closestDistance(a,b)+(object.kind==='main'?0:275)
      if(score>=best)continue
      best=score
      axis=normalizeAxis(Math.atan2(dy,dx)/radians)
    }
  }
  if(selected)return axis
  // Average long platform edges as undirected bearings. A nearby
  // crossover or a curved approach should not rotate the whole yard.
  let sumX=0,sumY=0,total=0
  for(const object of candidates){
    if(object.kind!=='platform'||(object.mode&&object.mode!==layout.mode))continue
    const shape=object.geometry
    const rings=shape.type==='Polygon'?[shape.coordinates[0]]:shape.type==='MultiPolygon'?shape.coordinates.map(p=>p[0]):[]
    for(const ring of rings){
      const points=ring.map(projection)
      for(let i=1;i<points.length;i++){
        const a=points[i-1],b=points[i],dx=b[0]-a[0],dy=b[1]-a[1]
        const length=Math.hypot(dx,dy)
        if(length<30||closestDistance(a,b)>340)continue
        const angle=2*Math.atan2(dy,dx)
        sumX+=length*Math.cos(angle);sumY+=length*Math.sin(angle);total+=length
      }
    }
  }
  if(total>120&&Math.hypot(sumX,sumY)>.85*total)return Math.atan2(sumY,sumX)/(2*radians)
  return axis
}

export function stationProjection(layout:StationLayout,axis:number) {
  const local=localProjection(layout.center)
  const cos=Math.cos(axis*radians), sin=Math.sin(axis*radians)
  return (point:Position):DrawingPoint=>{
    const [x,y]=local(point)
    return [x*cos+y*sin,y*cos-x*sin]
  }
}

function monotonicPieces(points:DrawingPoint[]) {
  const ordered=points[0][0]<=points.at(-1)![0]?points:[...points].reverse()
  const pieces:DrawingPoint[][]=[[ordered[0]]]
  for(const point of ordered.slice(1)){
    const piece=pieces.at(-1)!
    const delta=point[0]-piece.at(-1)![0]
    if(delta>0.25)piece.push(point)
    else if(delta< -8)pieces.push([point])
  }
  return pieces.filter(piece=>piece.length>=2)
}

function referenceBend(layout:StationLayout,project:(point:Position)=>DrawingPoint) {
  const candidates=layout.objects.flatMap(object=>{
    if(object.mode!==layout.mode||object.status!=='operating'||(object.kind!=='main'&&object.kind!=='track')||
      object.geometry.type!=='LineString')return []
    const points=object.geometry.coordinates.map(project)
    const from=object.from_node&&layout.nodes[object.from_node]
    const to=object.to_node&&layout.nodes[object.to_node]
    if(from)points[0]=project(from)
    if(to)points[points.length-1]=project(to)
    return [{id:object.id,from:object.from_node,to:object.to_node,points,main:object.kind==='main'}]
  })
  const mainEdges=new Set(candidates.filter(edge=>edge.main).map(edge=>edge.id))
  let best:DrawingPoint[]=[]
  let bestScore=Infinity
  for(const trail of drawingTrails(candidates)){
    const penalty=trail.some(edge=>mainEdges.has(edge.id))?0:220
    for(const points of monotonicPieces(trail.flatMap(edge=>edge.points))){
      const width=points.at(-1)![0]-points[0][0]
      if(width<100)continue
      let near=Infinity
      for(let i=1;i<points.length;i++)near=Math.min(near,closestDistance(points[i-1],points[i]))
      const score=near+penalty-.06*Math.min(width,2500)
      if(score<bestScore){best=points;bestScore=score}
    }
  }
  if(!best.length||bestScore>layout.radius_m*.8)return []

  const min=Math.max(best[0][0],-layout.radius_m*3)
  const max=Math.min(best.at(-1)![0],layout.radius_m*3)
  if(max<=min)return []
  const sampleCount=Math.min(48,Math.max(3,Math.ceil((max-min)/180)))
  const positions=best.map(point=>point[0])
  return Array.from({length:sampleCount+1},(_,i)=>{
    const x=min+i*(max-min)/sampleCount
    const index=Math.min(best.length-1,Math.max(1,upperBound(positions,x)))
    return interpolate(best[index-1],best[index],(x-positions[index-1])/(positions[index]-positions[index-1]))
  })
}

function bendAt(samples:DrawingPoint[]) {
  const xs=samples.map(point=>point[0])
  return (x:number)=>{
    if(!samples.length)return 0
    if(x<=xs[0])return samples[0][1]
    if(x>=xs.at(-1)!)return samples.at(-1)![1]
    const next=upperBound(xs,x)
    const fraction=(x-xs[next-1])/(xs[next]-xs[next-1])
    const y=samples[next-1][1]
    return y+(samples[next][1]-y)*fraction
  }
}

function stationBody(layout:StationLayout,project:(point:Position)=>DrawingPoint,bend:(x:number)=>number):DrawingPoint {
  const platforms=layout.objects.flatMap(object=>{
    const shape=object.geometry
    if(object.kind!=='platform'||(object.mode!=null&&object.mode!==layout.mode))return []
    if(shape.type==='Polygon')return shape.coordinates[0]?.map(project)??[]
    if(shape.type==='MultiPolygon')return shape.coordinates.flatMap(rings=>rings[0]?.map(project)??[])
    return []
  }).filter(([x,y])=>Math.abs(x)<layout.radius_m*.8&&Math.abs(y-bend(x))<240)
  if(platforms.length){
    let low=Infinity, high=-Infinity
    for(const [x] of platforms){low=Math.min(low,x);high=Math.max(high,x)}
    return [Math.max(-4900,Math.min(-70,low-55)),Math.min(4900,Math.max(70,high+55))]
  }
  const half=Math.max(150,Math.min(650,layout.radius_m*.32))
  return [-half,half]
}

export function stationWarp(settings:DrawingSettings,body:DrawingPoint,samples:DrawingPoint[]) {
  const [left,right]=body
  const bend=bendAt(samples)
  const shifted=(x:number)=>{
    if(x<left)return (x-left)*settings.left_scale
    if(x>right)return (right-left)*settings.body_scale+(x-right)*settings.right_scale
    return (x-left)*settings.body_scale
  }
  const origin=shifted(0), bendOrigin=bend(0)
  const knots=[...new Set([left,right,...(settings.straighten?samples.map(point=>point[0]):[])])].sort((a,b)=>a-b)
  const point=([x,y]:DrawingPoint):DrawingPoint=>[shifted(x)-origin,(y-settings.straighten*(bend(x)-bendOrigin))*settings.track_spacing]
  function path(points:DrawingPoint[]){
    if(!points.length)return []
    const result=[point(points[0])]
    for(let i=1;i<points.length;i++){
      const a=points[i-1], b=points[i]
      const roots=knots.slice(upperBound(knots,Math.min(a[0],b[0])),upperBound(knots,Math.max(a[0],b[0])))
      if(a[0]>b[0])roots.reverse()
      for(const x of roots){
        if(x===a[0]||x===b[0])continue
        result.push(point(interpolate(a,b,(x-a[0])/(b[0]-a[0]))))
      }
      result.push(point(b))
    }
    return result
  }
  return {point,path}
}

export function stationSchematic(layout:StationLayout,settings:DrawingSettings,automaticAxis:number){
  const axis=settings.axis_deg??automaticAxis
  const reference=stationProjection(layout,axis)
  const samples=referenceBend(layout,reference)
  const body:DrawingPoint=settings.body_start_m!=null&&settings.body_end_m!=null
    ?[settings.body_start_m,settings.body_end_m]:stationBody(layout,reference,bendAt(samples))
  const warp=stationWarp(settings,body,samples)
  const unbent=stationWarp({...settings,straighten:0},body,[])
  return {
    axis, body,
    point:(position:Position)=>warp.point(reference(position)),
    path:(positions:Position[],from?:string|null,to?:string|null,independent=false)=>{
      const anchored=positions.map(reference)
      if(anchored.length>=2){
        if(from&&layout.nodes[from])anchored[0]=reference(layout.nodes[from])
        if(to&&layout.nodes[to])anchored[anchored.length-1]=reference(layout.nodes[to])
      }
      return (independent?unbent:warp).path(anchored)
    },
    x:(value:number)=>warp.point([value,0])[0],
  }
}
