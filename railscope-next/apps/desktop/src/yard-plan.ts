import {distance,drawingTrails,interpolate,measureDrawing,type DrawingPoint as P} from './rail-drawing.ts'
import type {Track} from './yard-nodes.ts'

const clamp=(x:number)=>Math.max(0,Math.min(1,x))

// Rank rows at a section through the station instead of at the remote ends
// of curved approaches. Split geometry never generates a new physical node.
function section(points:P[]){
  let nearest=points[0]
  for(let i=1;i<points.length;i++){
    const a=points[i-1],b=points[i]
    if(Math.abs(b[0])<Math.abs(nearest[0]))nearest=b
    if(a[0]!==b[0]&&a[0]*b[0]<=0)return interpolate(a,b,-a[0]/(b[0]-a[0]))
  }
  return nearest
}

// Meet a main on the diagonal, never overlap its straight continuation.
// A short turnout uses all available run between its fixed endpoints.
export function turnout(a:P,b:P,angle:number,atStart=false,atEnd=false):P[]{
  const dx=b[0]-a[0],dy=b[1]-a[1]
  const run=Math.abs(dy)/Math.tan(angle*Math.PI/180)
  if(run<.01||run>=Math.abs(dx)-.01)return [a,b]
  const lead=Math.sign(dx)*run
  if(atStart&&atEnd){
    const mid=(a[1]+b[1])/2
    return [a,[a[0]+lead/2,mid],[b[0]-lead/2,mid],b]
  }
  if(atStart)return [a,[a[0]+lead,b[1]],b]
  if(atEnd)return [a,[b[0]-lead,a[1]],b]
  const margin=(dx-lead)/2
  return [a,[a[0]+margin,a[1]],[b[0]-margin,b[1]],b]
}

type Attachment={lane:number;position:number;offset:number;cost:number;root:string}

export function horizontalPlan(tracks:Track[],body:P,spacing:number,angle:number){
  const main=tracks.filter(track=>track.kind==='main'&&!track.independent)
  const through=drawingTrails(main,true).map(edges=>{
    const at=section(edges.flatMap(e=>e.points))
    const span=Math.abs(edges[0].points[0][0]-edges.at(-1)!.points.at(-1)![0])
    return {edges,at,span}
  }).sort((a,b)=>Math.abs(a.at[0])-Math.abs(b.at[0])||b.span-a.span)
  const mainNodes=new Map<string,Attachment>()
  const mainRows=new Map<string,number>()
  const rows:number[]=[]
  const approach=(x:number)=>clamp(Math.max(body[0]-x,x-body[1])/Math.max(160,(body[1]-body[0])*.55))
  // Through mains take precedence over lines beginning on a turnout.
  for(const {edges,at} of through){
    let row=at[1]
    const parent=mainNodes.get(edges[0].from??'')??mainNodes.get(edges.at(-1)!.to??'')
    if(parent){
      const far=mainNodes.has(edges[0].from??'')?edges.at(-1)!.points.at(-1)!:edges[0].points[0]
      const near=mainNodes.has(edges[0].from??'')?edges[0].points[0]:edges.at(-1)!.points.at(-1)!
      row=parent.lane+(far[1]>=near[1]?1:-1)*spacing*11
    }
    const sign=parent&&row<parent.lane?-1:1
    while(rows.some(y=>Math.abs(row-y)<spacing*3.5))row+=sign*spacing*4
    rows.push(row)
    for(const edge of edges){
      mainRows.set(edge.id,row)
      for(const [id,point] of [[edge.from,edge.points[0]],[edge.to,edge.points.at(-1)!]] as const){
        const position=row+(point[1]-at[1])*approach(point[0])*.62
        if(id&&!mainNodes.has(id))mainNodes.set(id,{lane:row,position,offset:position-point[1],cost:0,root:edge.id})
      }
    }
  }

  // Compact the empty space between independent yards. Preserve the order
  // and relative track/platform clearances in every occupied band.
  const bands=[...rows,0]
  for(const track of tracks){
    const [x,y]=section(track.points)
    if(x>=body[0]&&x<=body[1])bands.push(y)
  }
  bands.sort((a,b)=>a-b)
  const mapped=[0]
  for(let i=1;i<bands.length;i++)mapped.push(mapped[i-1]+Math.min(34*spacing,bands[i]-bands[i-1]))
  const middle=mapped.at(-1)!/2
  const spread=Math.min(1.72,1880/Math.max(1,mapped.at(-1)!)*spacing/2.7)
  const outer=spacing*16
  function lateral(y:number){
    let i=0
    while(i<bands.length-1&&bands[i+1]<=y)i++
    // Compress excursions beyond the occupied platform bands monotonically.
    const edge=y<bands[0]?0:y>bands.at(-1)!?bands.length-1:-1
    if(edge!==-1){
      const offset=y-bands[edge]
      return (mapped[edge]-middle+Math.sign(offset)*outer*Math.log1p(Math.abs(offset)/outer))*spread
    }
    const fraction=i+1===bands.length?1:(mapped[i+1]-mapped[i])/(bands[i+1]-bands[i]||1)
    return (mapped[i]-middle+(y-bands[i])*fraction)*spread
  }

  // Multi-source shortest paths run only over explicit side-track endpoints.
  // A track linking two mains inherits a different owner at each end.
  const links=new Map<string,{node:string;cost:number}[]>()
  for(const {id,from,to,points} of tracks){
    if(!from||!to||mainRows.has(id))continue
    const cost=Math.max(1,distance(points[0],points.at(-1)!))
    for(const [a,b] of [[from,to],[to,from]]){
      if(!links.has(a))links.set(a,[])
      links.get(a)!.push({node:b,cost})
    }
  }
  const owners=new Map(mainNodes),queue=[...owners.keys()]
  for(let i=0;i<queue.length;i++){
    const node=queue[i],owner=owners.get(node)!
    for(const link of links.get(node)??[]){
      const cost=owner.cost+link.cost
      if(cost>=(owners.get(link.node)?.cost??Infinity))continue
      owners.set(link.node,{...owner,cost});queue.push(link.node)
    }
  }

  function anchor(id:string|null,p:P):P{
    const parent=id&&owners.get(id)
    if(!parent)return [p[0],lateral(p[1])]
    if(!parent.cost)return [p[0],lateral(parent.position)]
    const outside=clamp(Math.max(body[0]-p[0],p[0]-body[1])/300)
    const weight=outside*Math.exp(-parent.cost/900)
    const y=lateral(p[1]+parent.offset*weight)
    // Keep short branches beside their root main. Preserve the measured
    // clearances in the platform band and let longer branches fan out.
    const origin=lateral(parent.lane)
    const limit=spacing*spread*9+parent.cost*.12
    const delta=y-origin
    const close=Math.max(-limit,Math.min(limit,delta))
    return [p[0],y+weight*(close-delta)]
  }
  const bodyRows=new Map(tracks.map(t=>[t.id,lateral(section(t.points)[1])]))
  const original=new Map(tracks.map(t=>[t.id,t.points]))
  function natural(id:string,a:P,b:P){
    const points=original.get(id)!.map<P>(([x,y])=>[x,lateral(y)])
    const path=measureDrawing(points)
    const end=points.at(-1)!
    const startOffset:P=[a[0]-points[0][0],a[1]-points[0][1]]
    const endOffset:P=[b[0]-end[0],b[1]-end[1]]
    return points.map<P>((p,i)=>{
      if(!i)return a
      if(i===points.length-1)return b
      const delta=interpolate(startOffset,endOffset,path.distances[i]/(path.length||1))
      return [p[0]+delta[0],p[1]+delta[1]]
    })
  }
  const diverge=new Map<string,Set<string>>()
  const scissors=new Set<string>()
  function route(track:Track,a:P,b:P){
    const {from,to}=track
    if(track.independent)return natural(track.id,a,b)
    if(scissors.has(track.id))return [a,b]
    if(mainRows.has(track.id)){
      const row=mainRows.get(track.id)!
      const flat=turnout(a,b,angle,mainNodes.get(from??'')?.lane!==row,mainNodes.get(to??'')?.lane!==row)
      if(a[0]>=body[0]&&a[0]<=body[1]&&b[0]>=body[0]&&b[0]<=body[1])return flat
      const reverse=a[0]>b[0],left=reverse?b:a,right=reverse?a:b
      const projected=natural(track.id,a,b)
      if(reverse)projected.reverse()
      const inside:[number,number]=[Math.max(left[0],body[0]),Math.min(right[0],body[1])]
      if(inside[1]-inside[0]<1)return reverse?projected.reverse():projected
      const y=lateral(row)
      if(projected.every(p=>Math.abs(p[1]-y)<.01))return flat
      const low:P=left[0]>=inside[0]?left:[inside[0],y]
      const high:P=right[0]<=inside[1]?right:[inside[1],y]
      const adjust=(p:P,entry:P,tip:P)=>{
        const amount=clamp(Math.abs(entry[0]-p[0])/Math.max(1,Math.abs(entry[0]-tip[0])))
        return [p[0],entry[1]+(p[1]-entry[1])*amount] as P
      }
      const path=[...projected.filter(p=>p[0]<inside[0]).map(p=>adjust(p,low,left)),
        ...turnout(low,high,angle,Math.abs(low[1]-y)>.01,Math.abs(high[1]-y)>.01),
        ...projected.filter(p=>p[0]>inside[1]).map(p=>adjust(p,high,right))]
      path[0]=left;path[path.length-1]=right
      return reverse?path.reverse():path
    }
    const reverse=a[0]>b[0],left=reverse?b:a,right=reverse?a:b
    const diagonal=(node:string|null)=>!!node&&(mainNodes.has(node)||diverge.get(node)?.has(track.id))
    const enter=diagonal(reverse?to:from),exit=diagonal(reverse?from:to)
    const startsInBody=left[0]>=body[0],endsInBody=right[0]<=body[1]
    // A switch at just one platform end also fixes the straight platform
    // tangent. Centering a diagonal across this whole edge cuts the platform.
    if(left[0]<0&&right[0]>0&&!(startsInBody&&endsInBody)){
      const row=startsInBody?left[1]:endsInBody?right[1]:bodyRows.get(track.id)!
      const slope=Math.tan(angle*Math.PI/180)
      const margin=.08*(body[1]-body[0])
      const start=body[0]+Math.min(margin,Math.max(0,left[0]+Math.abs(left[1]-row)/slope-body[0]))
      const end=body[1]-Math.min(margin,Math.max(0,body[1]+Math.abs(right[1]-row)/slope-right[0]))
      if(start<right[0]&&end>left[0]){
        const path=[
          ...(startsInBody?[left]:turnout(left,[start,row],angle,enter,false)),
          ...(endsInBody?[right]:turnout([end,row],right,angle,false,exit)),
        ]
        return reverse?path.reverse():path
      }
    }
    const path=turnout(left,right,angle,enter,exit)
    return reverse?path.reverse():path
  }
  // At a secondary turnout, reserve a single straight departure on each
  // side. Start the other leg diagonally at the actual junction instead of
  // superimposing two leads until an arbitrary bend further down the line.
  const departures=new Map<string,{node:string;id:string;rise:number}[]>()
  const crossovers=new Map<string,{id:string;low:number;high:number;rise:number}[]>()
  const ends=tracks.map(track=>{
    const a=anchor(track.from,track.points[0]),b=anchor(track.to,track.points.at(-1)!)
    // Opposing crossovers between the same two mains form a single X.
    // Routing both via the centre row would imply a shared track.
    if(track.kind==='crossover'&&mainNodes.has(track.from??'')&&mainNodes.has(track.to??'')){
      const key=[Math.min(a[1],b[1]),Math.max(a[1],b[1])].join('/')
      const low=Math.min(a[0],b[0]),high=Math.max(a[0],b[0])
      const rise=(a[0]-b[0])*(a[1]-b[1])
      const bucket=crossovers.get(key)??[]
      for(const other of bucket){
        if(other.rise*rise<0&&low<other.high&&high>other.low){
          scissors.add(track.id);scissors.add(other.id)
        }
      }
      bucket.push({id:track.id,low,high,rise})
      crossovers.set(key,bucket)
    }
    const path=route(track,a,b)
    function register(node:string|null,points:P[]){
      if(!node||mainNodes.has(node)||mainRows.has(track.id))return
      const [x,y]=points[0]
      const turn=points.find(p=>Math.abs(p[1]-y)>.01)
      const key=node+(points.at(-1)![0]>x?'+':'-')
      if(!departures.has(key))departures.set(key,[])
      departures.get(key)!.push({node,id:track.id,rise:turn?Math.abs(turn[1]-y):0})
    }
    register(track.from,path)
    register(track.to,path.slice().reverse())
    return {track,a,b}
  })
  for(const group of departures.values()){
    if(group.length<2)continue
    group.sort((a,b)=>a.rise-b.rise||a.id.localeCompare(b.id))
    for(const {node,id} of group.slice(1)){
      if(!diverge.has(node))diverge.set(node,new Set())
      diverge.get(node)!.add(id)
    }
  }
  const planned=ends.map(({track,a,b})=>({...track,points:route(track,a,b)}))
  return {tracks:planned,lateral,mainNodes,owners,mainRows,route,natural}
}
