import type { DrawingSettings, LayoutLine, LayoutObject, StationLayout, YardStroke } from './api'
import { distance, interpolate, localProjection, type DrawingPoint as P } from './rail-drawing.ts'
import { horizontalPlan } from './yard-plan.ts'
import { closestDistance, stationProjection, type stationSchematic } from './station-schematic'

import {blendPaths,displace,nodeLayout,type Track} from './yard-nodes.ts'

const bounded=(v:number)=>Math.max(0,Math.min(1,v))

function deviation(point:P,a:P,b:P){
  const dx=b[0]-a[0],dy=b[1]-a[1]
  const t=bounded(((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy||1))
  return distance(point,interpolate(a,b,t))
}

function simplify(points:P[],tolerance:number):P[]{
  const keep=new Set([0,points.length-1])
  const pending=[[0,points.length-1]]
  while(pending.length){
    const [a,b]=pending.pop()!
    let worst=tolerance,at=0
    for(let i=a+1;i<b;i++){
      const error=deviation(points[i],points[a],points[b])
      if(error>worst){worst=error;at=i}
    }
    if(at){keep.add(at);pending.push([a,at],[at,b])}
  }
  return points.filter((_,i)=>keep.has(i))
}

export function routeStroke(points:P[],style:YardStroke){
  if(style==='natural'||points.length<2)return points
  const first=points[0],last=points.at(-1)!
  if(distance(first,last)<.01)return points
  if(style==='straight')return [first,last]
  const anchors=simplify(points,Math.min(15,Math.max(2,distance(first,last)*.05)))
  const path=[first]
  for(let i=1;i<anchors.length;i++){
    const a=anchors[i-1],b=anchors[i]
    const dx=b[0]-a[0],dy=b[1]-a[1]
    // Straight tangents either side of a diagonal at a turnout.
    const margin=(Math.abs(dx)-Math.abs(dy))/2
    if(margin>2&&Math.abs(dy)>1){
      path.push([a[0]+Math.sign(dx)*margin,a[1]],[b[0]-Math.sign(dx)*margin,b[1]])
    }
    path.push(b)
  }
  if(style==='angled')return path
  return rounded(path)
}

function rounded(path:P[]){
  const first=path[0],last=path.at(-1)!
  const curve=[first]
  for(let i=1;i<path.length-1;i++){
    const a=path[i-1],b=path[i],c=path[i+1]
    const radius=Math.min(42,.44*distance(a,b),.44*distance(b,c))
    if(!radius)continue
    const start=interpolate(b,a,radius/distance(a,b)),end=interpolate(b,c,radius/distance(b,c))
    for(let j=0;j<=6;j++){
      const t=j/6
      curve.push(interpolate(interpolate(start,b,t),interpolate(b,end,t),t))
    }
  }
  curve.push(last)
  return curve
}

function box(p:P[]){
  const bounds=[Infinity,Infinity,-Infinity,-Infinity]
  for(const [x,y] of p){
    bounds[0]=Math.min(bounds[0],x);bounds[1]=Math.min(bounds[1],y)
    bounds[2]=Math.max(bounds[2],x);bounds[3]=Math.max(bounds[3],y)
  }
  return bounds
}
const overlap=(a:number[],b:number[])=>a[0]<=b[2]&&a[2]>=b[0]&&a[1]<=b[3]&&a[3]>=b[1]
function cross(a:P,b:P,c:P){return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])}

// Count interior intersections, reject collinear overlaps and new T contacts.
// Common endpoints have already been fixed to the source node coordinates.
function intersections(p:P[],q:P[]){
  let hits=0
  for(let i=1;i<p.length;i++)for(let j=1;j<q.length;j++){
    const a=p[i-1],b=p[i],c=q[j-1],d=q[j]
    if(Math.max(a[0],b[0])<Math.min(c[0],d[0])||Math.max(c[0],d[0])<Math.min(a[0],b[0])||
       Math.max(a[1],b[1])<Math.min(c[1],d[1])||Math.max(c[1],d[1])<Math.min(a[1],b[1]))continue
    const ab=cross(a,b,c),ad=cross(a,b,d),ca=cross(c,d,a),cb=cross(c,d,b)
    if(ab*ad>0||ca*cb>0)continue
    if(ab===0&&ad===0){
      const k=Math.abs(b[0]-a[0])>Math.abs(b[1]-a[1])?0:1
      if(Math.min(Math.max(a[k],b[k]),Math.max(c[k],d[k]))>Math.max(Math.min(a[k],b[k]),Math.min(c[k],d[k])))return Infinity
    }
    if((i===1&&((j===1&&!distance(a,c))||(j===q.length-1&&!distance(a,d))))||
        (i===p.length-1&&((j===1&&!distance(b,c))||(j===q.length-1&&!distance(b,d)))))continue
    hits++
  }
  return hits
}

function moveGraph(tracks:Track[],offsets:Map<string,P>,plan?:ReturnType<typeof horizontalPlan>){
  if(!offsets.size)return {moved:tracks,factor:1}
  const original=tracks.map(t=>box(t.points))
  for(let factor=1;factor>=1/64;factor/=2){
    const moved=tracks.map(t=>{
      const points=displace(t,offsets,factor)
      if(points===t.points)return t
      return {...t,points:plan?plan.route(t,points[0],points.at(-1)!):points}
    })
    const bounds=moved.map(t=>box(t.points))
    const unsafe=moved.some(({points},i)=>{
      if(points===tracks[i].points)return false
      const a=points[0],b=points.at(-1)!,p=tracks[i].points
      if(distance(a,b)<.1*distance(p[0],p.at(-1)!))return true
      return moved.some((other,j)=>{
        if(i===j||(!overlap(original[i],original[j])&&!overlap(bounds[i],bounds[j])))return false
        const after=intersections(points,other.points)
        return after!==intersections(p,tracks[j].points)
      })
    })
    if(!unsafe)return {moved,factor}
  }
  return {moved:tracks,factor:0}
}

// A chain may only be hidden from its free end up to the first switch.
// Use original incidence and source lengths, independent of drawing scales.
export type YardBranch=Track&{meters:number}
export function terminalBranches(tracks:YardBranch[],body:P,limit:number,protect:Set<string>){
  const hidden=new Set<string>()
  if(!limit)return hidden
  const byNode=new Map<string,YardBranch[]>()
  for(const edge of tracks)for(const id of [edge.from,edge.to]){
    if(id)byNode.set(id,[...byNode.get(id)??[],edge])
  }
  for(const [start,incident] of byNode){
    if(incident.length!==1)continue
    let node=start,total=0
    const chain=new Set<string>()
    while(true){
      const edges=byNode.get(node)??[]
      if(edges.length>=3){
        for(const id of chain)hidden.add(id)
        break
      }
      const edge=edges.find(t=>!chain.has(t.id))
      if(!edge||!['yard','spur','siding','track'].includes(edge.kind)||protect.has(edge.id))break
      total+=edge.meters
      if(total>limit||!(edge.points.every(p=>p[0]<body[0])||edge.points.every(p=>p[0]>body[1])))break
      chain.add(edge.id)
      const next=node===edge.from?edge.to:edge.from
      if(!next)break
      node=next
    }
  }
  return hidden
}

export function arrangeTracks(source:Track[],settings:DrawingSettings,body:P,plan?:ReturnType<typeof horizontalPlan>,curves=true){
  const model=nodeLayout(source,settings.pins??{},!!settings.learn)
  if(plan)for(const node of plan.mainNodes.keys()){
    const offset=model.offsets.get(node)
    if(!offset)continue
    if(!settings.pins?.[node]&&Math.abs(offset[0])<.05){
      model.offsets.delete(node);model.inferred--
    }else model.offsets.set(node,[offset[0],0])
  }
  const {moved:tracks,factor}=moveGraph(source,model.offsets,plan)
  const nodes=new Map<string,{point:P;base:P}>()
  for(const [id,node] of model.graph){
    const d=model.offsets.get(id)??[0,0]
    nodes.set(id,{point:[node.point[0]+d[0]*factor,node.point[1]+d[1]*factor],base:node.point})
  }
  const labels=tracks.map(track=>settings.strokes?.[track.id])
  const paths=new Map(tracks.map(track=>[track.id,track.points]))
  const bounds=tracks.map(track=>box(track.points))
  const results=new Map<string,{style:YardStroke;blocked:boolean}>()
  const priority=tracks.map((_,i)=>i).sort((a,b)=>Number(!!labels[b])-Number(!!labels[a]))
  for(const index of priority){
    const track=tracks[index],p=track.points,a=p[0],b=p.at(-1)!
    const inBody=Math.max(a[0],b[0])>=body[0]&&Math.min(a[0],b[0])<=body[1]
    const straight=inBody&&Math.abs(a[1]-b[1])<.035*distance(a,b)&&p.every(v=>deviation(v,a,b)<9)
    const locked=!!plan?.mainRows.has(track.id)
    const link=plan&&curves&&!inBody&&track.kind==='connector'&&distance(a,b)>75
    const style=locked?'straight':labels[index]||settings.style||(track.independent?'natural':link?'rounded':plan?'angled':straight?'straight':track.kind==='main'?'rounded':'angled')
    const candidate=locked||track.independent&&!labels[index]&&!settings.style||plan&&style==='angled'?p:
      plan&&style==='natural'?plan.natural(track.id,a,b):
      plan&&style==='rounded'&&link?rounded(simplify(plan.natural(track.id,a,b),Math.max(4,distance(a,b)*.018))):
      plan&&style==='rounded'?rounded(p):routeStroke(p,style)
    const next=plan||labels[index]?candidate:blendPaths(candidate,p,settings.detail??.2)
    const rect=box(next)
    const blocked=next!==p&&tracks.some((other,i)=>{
      if(i===index||(!overlap(bounds[index],bounds[i])&&!overlap(rect,bounds[i])))return false
      const neighbor=paths.get(other.id)!
      const after=intersections(next,neighbor)
      return !Number.isFinite(after)||after!==intersections(p,neighbor)
    })
    if(!blocked){paths.set(track.id,next);bounds[index]=rect}
    results.set(track.id,{style,blocked})
  }
  return {paths,results,nodes,factor,samples:model.samples,inferred:model.inferred}
}

export function yardNetwork(layout:StationLayout,settings:DrawingSettings,schematic:ReturnType<typeof stationSchematic>,
  other=false,mixed=false,options:{limit?:number;protect?:string[];curves?:boolean;scale?:number;width?:number;height?:number}={}){
  const protect=new Set(options.protect)
  const links=new Set<string>()
  const connector=/联络|疏解|接轨|出入段|走行线/
  for(const line of Object.values(layout.lines)){
    for(const id of line.edges){
      protect.add(id)
      if(connector.test(line.name))links.add(id)
    }
  }
  for(const object of layout.objects){
    if(connector.test(object.name))links.add(object.id)
    if(settings.strokes?.[object.id]||settings.pins?.[object.from_node??'']||
      settings.pins?.[object.to_node??'']||object.reference)protect.add(object.id)
  }
  const body:P=[schematic.x(schematic.body[0]),schematic.x(schematic.body[1])]
  const projection=stationProjection(layout,schematic.axis)
  const source=layout.objects.flatMap(object=>object.meters!=null&&object.geometry.type==='LineString'&&
    (mixed||object.mode===layout.mode)&&(other||object.status==='operating')?
    [{id:object.id,from:object.from_node,to:object.to_node,kind:String(object.kind),meters:object.meters,
      positions:object.geometry.coordinates,points:schematic.path(object.geometry.coordinates,object.from_node,object.to_node),independent:false}]:[])
    .filter(track=>track.points.length>1)
  if(!settings.free_alignment){
    const byNode=new Map<string,typeof source>()
    for(const track of source)for(const node of [track.from,track.to]){
      if(node)byNode.set(node,[...byNode.get(node)??[],track])
    }
    const seen=new Set<string>()
    const throat=Math.max(130,Math.min(440,(schematic.body[1]-schematic.body[0])*.52))
    for(const track of source){
      if(seen.has(track.id))continue
      const group=[track]
      seen.add(track.id)
      let nearest=Infinity,across=0,along=0
      for(const edge of group){
        for(const node of [edge.from,edge.to])for(const neighbor of byNode.get(node??'')??[]){
          if(!seen.has(neighbor.id)){seen.add(neighbor.id);group.push(neighbor)}
        }
        const raw=edge.positions.map(projection)
        for(let i=1;i<raw.length;i++){
          const a=raw[i-1],b=raw[i]
          nearest=Math.min(nearest,closestDistance(a,b))
          if(edge.kind==='main'){along+=Math.abs(a[0]-b[0]);across+=Math.abs(a[1]-b[1])}
        }
      }
      // A separate main running across the site has its own bearing. It
      // does not inherit the station throat's straightening or lane order.
      if(nearest>throat&&across>along*.85&&across>180)for(const edge of group){
        edge.independent=true
        edge.points=schematic.path(edge.positions,edge.from,edge.to,true)
      }
    }
  }
  const platformBands=layout.objects.flatMap(object=>{
    if(object.kind!=='platform'||object.mode&&object.mode!==layout.mode)return []
    const rings=object.geometry.type==='Polygon'?[object.geometry.coordinates[0]]:
      object.geometry.type==='MultiPolygon'?object.geometry.coordinates.map(polygon=>polygon[0]):[]
    return rings.map(ring=>box(schematic.path(ring))).map(([x0,y0,x1,y1])=>[x0-22,y0-38,x1+22,y1+38])
  })
  for(const track of source){
    if(platformBands.some(platform=>overlap(platform,box(track.points))))protect.add(track.id)
    if(links.has(track.id)&&track.kind!=='crossover'&&
      (track.points.every(p=>p[0]<body[0])||track.points.every(p=>p[0]>body[1])))track.kind='connector'
  }
  const pruned=terminalBranches(source,body,options.limit??0,protect)
  const tracks=source.filter(track=>!pruned.has(track.id))
  const angle=settings.turnout_angle??45
  let plan=settings.free_alignment?undefined:horizontalPlan(tracks,body,settings.track_spacing,angle)
  if(plan&&options.scale&&options.width&&options.height){
    const vertical=yardVerticalFrame(plan.tracks.map(t=>t.points),options.width/(2*options.scale),options.scale,options.height)
    const adjusted=Math.atan(Math.tan(angle*Math.PI/180)*options.scale/vertical.scale)*180/Math.PI
    plan=horizontalPlan(tracks,body,settings.track_spacing,adjusted)
  }
  return {...arrangeTracks(plan?.tracks??tracks,settings,body,plan,options.curves),plan,pruned}
}

export const lineColors=['#225899','#007973','#ad5131','#7b55a2','#ae416a','#296d8e','#647733','#9a6924']
export function lineIndex(layout:StationLayout){
  const index=new Map<string,string[]>()
  const colors=new Map<string,string>()
  Object.entries(layout.lines).forEach(([id,line],i)=>{
    colors.set(id,lineColors[i%lineColors.length])
    for(const edge of line.edges)index.set(edge,[...index.get(edge)??[],id])
  })
  return {index,colors}
}

const norm=(name:string)=>name.trim().replace(/站$/,'')
export function destination(line:LayoutLine,station:string,side?:Side,center?:P,axis=0){
  const a=line.origin,b=line.destination
  if(a&&b&&norm(a)!==norm(b)){
    if(norm(a)===norm(station))return b
    if(norm(b)===norm(station))return a
    if(side&&center){
      const project=localProjection(center)
      const start=line.origin_point&&project(line.origin_point)
      const end=line.destination_point&&project(line.destination_point)
      if(start&&Math.hypot(...start)<600&&(!end||Math.hypot(...end)>900))return b
      if(end&&Math.hypot(...end)<600&&(!start||Math.hypot(...start)>900))return a
      const along=([x,y]:P)=>(x*Math.cos(axis*Math.PI/180)+y*Math.sin(axis*Math.PI/180))*(side==='left'?-1:1)
      if(start&&end&&along(start)*along(end)<0)return along(start)>0?a:b
      // A regional pack can omit the far terminus of a through line.
      if(start&&!end&&Math.abs(along(start))>900)return along(start)>0?a:b
      if(end&&!start&&Math.abs(along(end))>900)return along(end)>0?b:a
    }
  }
  return ''
}

function compass(side:Side,axis:number){
  const angle=axis+(side==='left'?180:0)
  return ['东','东北','北','西北','西','西南','南','东南'][(Math.round(angle/45)+8)%8]
}

type Side='left'|'right'
type Place={id:string;side:Side;name:string;point:P;label:string;manual:boolean}
export function yardPorts(layout:StationLayout,settings:DrawingSettings,figures:{object:LayoutObject;points?:P[]}[],
  plot:{x:number;y:number;width:number;height:number},center:number,axis=0){
  const lookup=new Map(figures.map(f=>[f.object.id,f.points]))
  const trackNames=new Map(figures.map(f=>[f.object.id,f.object.name]))
  const ports:Place[]=[]
  for(const [id,line] of Object.entries(layout.lines)){
    const points=line.edges.flatMap(edge=>lookup.get(edge)??[])
    const names=new Set(line.edges.map(key=>trackNames.get(key)).filter(Boolean))
    const name=/^[（(]原[)）]/.test(line.name)&&names.size===1?[...names][0]!:line.name
    if(!line.origin&&!line.destination&&/(桥|隧道)$/.test(name))continue
    for(const side of ['left','right'] as const){
      const sign=side==='left'?-1:1
      const edge=side==='left'?plot.x:plot.x+plot.width
      const manual=settings.directions?.[id]?.[side]?.trim()
      const terminal=destination(line,layout.name,side,layout.center,axis)
      const candidates:P[]=[]
      for(const key of line.edges){
        const path=lookup.get(key)
        if(!path)continue
        for(let i=1;i<path.length;i++){
          const a=path[i-1],b=path[i]
          if((a[0]-edge)*(b[0]-edge)<=0&&a[0]!==b[0])candidates.push(interpolate(a,b,(edge-a[0])/(b[0]-a[0])))
        }
      }
      const reach=manual?0:plot.width*(terminal?.12:.22)
      const point=[...candidates,...points].filter(([x,y])=>(x-center)*sign>reach&&
        (x-edge)*sign<.01&&y>plot.y+1&&y<plot.y+plot.height-1)
        .sort((a,b)=>(b[0]-a[0])*sign)[0]
      if(point){
        const label=manual||terminal||compass(side,axis)
        const duplicate=ports.findIndex(item=>item.side===side&&item.name===name&&item.label===label)
        const port={id,side,name,point,label,manual:!!manual}
        if(duplicate===-1)ports.push(port)
        else if(manual||(!ports[duplicate].manual&&point[0]*sign>ports[duplicate].point[0]*sign))ports[duplicate]=port
      }
    }
  }
  // A terminal line may appear to extend to both sides because the relation
  // includes turnback or station tracks. Only its outgoing end gets a label.
  const terminals=new Map<string,Place>()
  for(const port of ports){
    if(port.manual)continue
    const line=layout.lines[port.id]
    const a=norm(line.origin??''),b=norm(line.destination??'')
    if(!a||!b||(a!==norm(layout.name)&&b!==norm(layout.name)))continue
    const existing=terminals.get(port.id)
    if(!existing){terminals.set(port.id,port);continue}
    const far=a===norm(layout.name)?line.destination_point:line.origin_point
    const offset=far&&layout.center?localProjection(layout.center)(far):undefined
    const directed=offset?offset[0]*Math.cos(axis*Math.PI/180)+offset[1]*Math.sin(axis*Math.PI/180):0
    if(Math.abs(directed)>900?(port.side==='right')===(directed>0):
      Math.abs(port.point[0]-center)>Math.abs(existing.point[0]-center))terminals.set(port.id,port)
  }
  return (['left','right'] as const).flatMap(side=>{
    const group=ports.filter(p=>p.side===side&&(p.manual||!terminals.has(p.id)||terminals.get(p.id)===p))
      .sort((a,b)=>a.point[1]-b.point[1])
    const gap=Math.min(40,(plot.height-42)/Math.max(1,group.length-1))
    let previous=plot.y+20-gap
    return group.map((port,index)=>{
      const y=Math.min(plot.y+plot.height-22-(group.length-1-index)*gap,Math.max(previous+gap,port.point[1]))
      previous=y
      return {...port,y}
    })
  })
}

export function yardVerticalFrame(paths:Iterable<P[]>,xLimit:number,baseScale:number,plotHeight:number){
  let low=Infinity,high=-Infinity
  const add=(y:number)=>{low=Math.min(low,y);high=Math.max(high,y)}
  for(const path of paths){
    for(let i=1;i<path.length;i++){
      const [a,b]=[path[i-1],path[i]]
      for(const p of [a,b])if(Math.abs(p[0])<=xLimit)add(p[1])
      if(a[0]!==b[0])for(const x of [-xLimit,xLimit]){
        const f=(x-a[0])/(b[0]-a[0])
        if(f>0&&f<1)add(interpolate(a,b,f)[1])
      }
    }
  }
  if(!Number.isFinite(low+high))return {center:0,scale:baseScale}
  const span=high-low
  // Sparse through stations get a taller track fan. Dense yards keep a
  // margin around the visible throat, including tracks entering near a corner.
  return {center:(low+high)/2,scale:Math.min(baseScale*3.4,plotHeight*.84/Math.max(1,span))}
}
