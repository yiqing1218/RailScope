import {distance,interpolate,measureDrawing,pointAlong,type DrawingPoint as P} from './rail-drawing.ts'

export type Track={id:string;from:string|null;to:string|null;points:P[];kind:string;independent?:boolean}
type Node={point:P;neighbors:Map<string,number>;slope:number;curvature:number}

function stationGraph(tracks:Track[]){
  const graph=new Map<string,Node>()
  for(const {from,to,points} of tracks){
    if(!from||!to||from===to)continue
    const a=points[0],b=points.at(-1)!,length=measureDrawing(points).length
    if(!length)continue
    for(const [id,other,point] of [[from,to,a],[to,from,b]] as const){
      const node=graph.get(id)??{point,neighbors:new Map<string,number>(),slope:0,curvature:0}
      node.neighbors.set(other,Math.min(length,node.neighbors.get(other)??Infinity))
      node.slope=Math.max(node.slope,Math.abs(a[1]-b[1])/length)
      node.curvature=Math.max(node.curvature,1-distance(a,b)/length)
      graph.set(id,node)
    }
  }
  return graph
}

// A radial unit centered on a hand-placed node. Graph distance gates influence:
// parallel unconnected lines, even at identical coordinates, receive no message.
function receptiveField(graph:Map<string,Node>,seed:string){
  const cost=new Map([[seed,0]])
  const queue=[seed]
  for(let i=0;i<queue.length;i++){
    const id=queue[i]
    for(const [other,length] of graph.get(id)!.neighbors){
      const next=cost.get(id)!+length+25
      if(next<1600&&next<(cost.get(other)??Infinity)){cost.set(other,next);queue.push(other)}
    }
  }
  const center=graph.get(seed)!
  return (id:string)=>{
    const d=cost.get(id)
    if(d===undefined)return 0
    const node=graph.get(id)!
    const metric=(d/520)**2+(distance(center.point,node.point)/850)**2+
      .08*(center.neighbors.size-node.neighbors.size)**2+.25*(center.slope-node.slope)**2+
      (center.curvature-node.curvature)**2
    return Math.exp(-metric)
  }
}

// Solve (HᵀH + λI) W = Hᵀ Δ for the two outputs of a graph RBF network.
// Pivoted elimination keeps duplicate or nearly coincident samples stable.
function fitDisplacements(h:number[][],targets:P[]){
  const n=h.length
  const matrix=h.map((_,i)=>Array.from({length:n+2},(_,j)=>h.reduce((sum,row,k)=>
    sum+row[i]*(j<n?row[j]:targets[k][j-n]),i===j?.012:0)))
  for(let i=0;i<n;i++){
    let pivot=i
    for(let j=i+1;j<n;j++)if(Math.abs(matrix[j][i])>Math.abs(matrix[pivot][i]))pivot=j
    const row=matrix[pivot]
    matrix[pivot]=matrix[i];matrix[i]=row
    const diag=row[i]
    for(let j=i;j<n+2;j++)row[j]/=diag
    for(let k=0;k<n;k++){
      if(k===i)continue
      const ratio=matrix[k][i]
      for(let j=i;j<n+2;j++)matrix[k][j]-=ratio*row[j]
    }
  }
  return matrix.map(row=>row.slice(n) as P)
}

export function nodeLayout(tracks:Track[],pins:Record<string,P>,learn:boolean){
  const graph=stationGraph(tracks)
  const seeds=Object.keys(pins).filter(id=>graph.has(id)).sort()
  const units=learn?seeds.map(id=>receptiveField(graph,id)):[]
  const activation=(id:string)=>units.map(unit=>unit(id))
  const weights=units.length?fitDisplacements(seeds.map(activation),seeds.map(id=>pins[id])):[]
  const offsets=new Map<string,P>()
  let inferred=0
  for(const id of graph.keys()){
    if(pins[id]){offsets.set(id,pins[id]);continue}
    if(!units.length)continue
    const value=activation(id).reduce<P>((v,h,i)=>[v[0]+weights[i][0]*h,v[1]+weights[i][1]*h],[0,0])
    if(Math.hypot(...value)<.05)continue
    offsets.set(id,value);inferred++
  }
  return {graph,offsets,inferred,samples:seeds.length}
}

export function displace(track:Track,offsets:Map<string,P>,factor:number){
  const a=track.from?offsets.get(track.from):undefined,b=track.to?offsets.get(track.to):undefined
  if(!a&&!b)return track.points
  const path=measureDrawing(track.points)
  return track.points.map<P>((point,i)=>{
    const ratio=path.distances[i]/(path.length||1)
    const d=i===0?a:i===track.points.length-1?b:interpolate(a??[0,0],b??[0,0],ratio)
    return d?[point[0]+d[0]*factor,point[1]+d[1]*factor]:point
  })
}

// Match the two paths by normalized arclength, keeping the knots of both.
export function blendPaths(stylized:P[],source:P[],detail:number):P[]{
  if(detail<=0||source===stylized)return stylized
  if(detail>=1)return source
  const a=measureDrawing(stylized),b=measureDrawing(source)
  if(!a.length||!b.length)return source
  const positions=new Set([...a.distances.map(s=>s/a.length),...b.distances.map(s=>s/b.length)])
  return [...positions].sort((u,v)=>u-v).map((t,i)=>{
    if(i===0)return source[0]
    if(i===positions.size-1)return source.at(-1)!
    return interpolate(pointAlong(a,t*a.length).point,pointAlong(b,t*b.length).point,detail)
  })
}
