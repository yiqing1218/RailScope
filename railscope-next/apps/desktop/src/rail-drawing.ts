import type { Position } from 'geojson'

export type DrawingPoint = [number, number]
export type DrawingEdge = {id:string;from:string|null;to:string|null;points:DrawingPoint[]}
export type DirectedDrawingEdge = DrawingEdge & {reversed:boolean}

export function localProjection(center:Position) {
  const longitudeScale=111195*Math.cos(center[1]*Math.PI/180)
  return ([lon,lat]:Position):DrawingPoint=>[(lon-center[0])*longitudeScale,(lat-center[1])*111195]
}

export function distance(a:DrawingPoint,b:DrawingPoint) {
  return Math.hypot(b[0]-a[0],b[1]-a[1])
}

export function interpolate(a:DrawingPoint,b:DrawingPoint,fraction:number):DrawingPoint {
  return [a[0]+(b[0]-a[0])*fraction,a[1]+(b[1]-a[1])*fraction]
}

function reverseEdge(edge:DirectedDrawingEdge):DirectedDrawingEdge {
  return {...edge,from:edge.to,to:edge.from,points:[...edge.points].reverse(),reversed:!edge.reversed}
}

export function reverseDrawingTrail(trail:DirectedDrawingEdge[]) {
  return [...trail].reverse().map(reverseEdge)
}

function tangent(points:DrawingPoint[],atEnd:boolean):DrawingPoint {
  const end=atEnd?points.at(-1)!:points[0]
  const step=atEnd?-1:1
  for(let i=(atEnd?points.length-2:1);i>=0&&i<points.length;i+=step){
    const point=points[i]
    const magnitude=distance(point,end)
    if(magnitude>1e-6)return [step*(point[0]-end[0])/magnitude,step*(point[1]-end[1])/magnitude]
  }
  return [0,0]
}

/** IDs determine adjacency. Bearings only rank alternatives at an existing junction. */
export function drawingTrails(edges:DrawingEdge[],mutual=false) {
  const unused=new Map<string,DrawingEdge>()
  const adjacency=new Map<string,DrawingEdge[]>()
  for(const edge of edges){
    if(edge.points.length<2||unused.has(edge.id))continue
    unused.set(edge.id,edge)
    for(const endpoint of new Set([edge.from,edge.to])){
      if(!endpoint)continue
      const connected=adjacency.get(endpoint)??[]
      connected.push(edge)
      adjacency.set(endpoint,connected)
    }
  }
  function continuation(current:DirectedDrawingEdge){
    const bearing=tangent(current.points,true)
    let best:DirectedDrawingEdge|undefined
    let bestScore=-Infinity
    for(const candidate of adjacency.get(current.to!)??[]){
      if(candidate.id===current.id||(!mutual&&!unused.has(candidate.id)))continue
      const edge={...candidate,reversed:false}
      const forward=edge.from===current.to?edge:reverseEdge(edge)
      const outgoing=tangent(forward.points,false)
      const score=bearing[0]*outgoing[0]+bearing[1]*outgoing[1]
      if(score>bestScore||(mutual&&score===bestScore&&best&&candidate.id<best.id)){
        best=forward;bestScore=score
      }
    }
    return best
  }
  function extend(seed:DirectedDrawingEdge){
    const directed=[]
    let current=seed
    while(current.to){
      const best=continuation(current)
      if(!best||!unused.has(best.id))break
      // A branch encountered first must not consume a through main.
      if(mutual&&continuation(reverseEdge(best))?.id!==current.id)break
      unused.delete(best.id)
      directed.push(best)
      current=best
    }
    return directed
  }
  const trails:DirectedDrawingEdge[][]=[]
  for(const edge of edges){
    if(!unused.delete(edge.id))continue
    const seed={...edge,reversed:false}
    const forward=extend(seed)
    const back=reverseDrawingTrail(extend(reverseEdge(seed)))
    trails.push([...back,seed,...forward])
  }
  return trails
}

export type MeasuredDrawing = {points:DrawingPoint[];distances:number[];length:number}

export function measureDrawing(points:DrawingPoint[]):MeasuredDrawing {
  const distances=[0]
  for(let i=1;i<points.length;i++)distances.push(distances[i-1]+distance(points[i-1],points[i]))
  return {points,distances,length:distances.at(-1)!}
}

export function upperBound(values:number[],value:number) {
  let low=0, high=values.length
  while(low<high){
    const middle=(low+high)>>>1
    if(values[middle]<=value)low=middle+1
    else high=middle
  }
  return low
}

/** Interpolate inside the current source segment; every earlier bend remains in the prefix. */
export function pointAlong(drawing:MeasuredDrawing,offset:number){
  const {points,distances,length}=drawing
  if(offset<=0)return {point:points[0],index:0}
  if(offset>=length)return {point:points.at(-1)!,index:points.length-1}
  const next=upperBound(distances,offset)
  return {point:interpolate(points[next-1],points[next],(offset-distances[next-1])/(distances[next]-distances[next-1])),index:next-1}
}
