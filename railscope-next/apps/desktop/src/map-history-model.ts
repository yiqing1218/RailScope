import type {FeatureCollection, Geometry} from 'geojson'
import type {LineHistory, MetroAtlas} from './api'
import type {HistoryLine, PlaybackFrame} from './history-model.ts'
import {drawingEndpoints, lifecycle, planHistoryMotion, type MotionLayer} from './history-motion.ts'
import {pointAlong, type DrawingPoint} from './rail-drawing.ts'
import {singleTrack} from './history-appearance.ts'
import {urbanLinePaint,type UrbanPalette} from './urban-palette.ts'

type Track=MetroAtlas['tracks'][number]
export type HistoryGroup={name:string;tracks:Track[];color:string;lines:HistoryLine[]}
export const historyPalette=['#117568','#ba452d','#2b6bb2','#804ca6','#a77513','#b53469','#38688a','#44773b']
const color=(value?:string|null)=>value&&/^#[0-9a-f]{6}$/i.test(value)?value:undefined

export function projectName(name:string,shanghai:boolean) {
  if(!shanghai)return name
  if(/机场联络线|市域机场线/.test(name))return '市域机场线'
  if(/两港|南汇线$|南汇支线/.test(name))return '南汇支线'
  if(/上海磁浮/.test(name))return '磁浮线'
  if(name==='崇明线')return '22号线'
  return name.replace(/^上海(?:地铁|轨道交通)/,'')
}

function taggedHistory(name:string,tracks:Track[],snapshot:string,covered:Set<string>):LineHistory|undefined {
  const dates=new Map<string,string[]>()
  const edges:LineHistory['edges']={}
  const drawing_edges:NonNullable<LineHistory['drawing_edges']>={}
  for(const track of tracks){
    if(!track.start_date||covered.has(track.id))continue
    const ids=dates.get(track.start_date)??[]
    ids.push(track.id)
    dates.set(track.start_date,ids)
    edges[track.id]=track.geometry
    drawing_edges[track.id]={edge_id:track.id,from_node:track.from_node,to_node:track.to_node}
  }
  if(!dates.size)return
  const source={reference:'https://wiki.openstreetmap.org/wiki/Key:start_date',version:snapshot,
    verification_status:'automatic_reference',confidence:null}
  return {name,snapshot,source,edges,drawing_edges,missing_edges:[],events:[...dates.keys()].sort().map(date=>({
    code:date,name:'轨道来源标注的启用日期',date,status:'operating',edge_ids:dates.get(date)!,
  }))}
}

export function historyGroups(atlas:MetroAtlas|undefined,records:HistoryLine[],shanghai:boolean,names:string[],palette?:UrbanPalette) {
  const groups=new Map<string,HistoryGroup>()
  function group(name:string){
    let value=groups.get(name)
    if(!value){value={name,tracks:[],color:historyPalette[groups.size%historyPalette.length],lines:[]};groups.set(name,value)}
    return value
  }
  const namesByTrack=new Map<string,string>()
  for(const track of atlas?.tracks??[]){
    if(shanghai&&/^(苏州|嘉兴|昆山|太仓|南通|湖州|无锡|宁波|杭州)/.test(track.name))continue
    const name=projectName(track.name,shanghai)
    if(!name)continue
    const value=group(name)
    value.tracks.push(track)
    namesByTrack.set(track.id,name)
  }
  const covered=new Set<string>()
  for(const line of records){
    const edges=Object.values(line.history.drawing_edges??{})
    const votes=new Map<string,number>()
    for(const {edge_id} of edges){
      covered.add(edge_id)
      const name=namesByTrack.get(edge_id)
      if(name)votes.set(name,(votes.get(name)??0)+1)
    }
    const matched=[...votes].sort((a,b)=>b[1]-a[1])[0]?.[0]
    const value=group(matched??projectName(line.history.name,shanghai))
    value.lines.push(line)
  }
  for(const name of names)group(name)
  for(const value of groups.values()){
    const metro=shanghai||!!value.tracks.length||value.lines.some(line=>line.mode==='metro')
    const recorded=value.lines.map(line=>color(line.history.color)??color(line.color)).find(Boolean)
      ??value.tracks.map(track=>color(track.color)).find(Boolean)
    const paint=urbanLinePaint(palette,value.name,shanghai?'上海':undefined)
    value.color=(paint?.origin==='snapshot'?paint.color:undefined)??recorded??paint?.color??(metro?'#708089':value.color)
    const history=taggedHistory(value.name,value.tracks,atlas?.snapshot??'',covered)
    if(history)value.lines.push({id:'source-dates:'+value.name,color:value.color,history})
    value.lines=value.lines.map(line=>{
      const color=value.color
      if(!metro||line.mode==='rail')return {...line,color}
      // One representative per set of tracks introduced by the same event.
      // This preserves branches and the dates of distinct phases.
      const events=line.history.events.map(event=>{
        const candidates=event.edge_ids.filter(id=>line.history.edges[id]?.type==='LineString')
        const chosen=new Set(singleTrack(candidates,id=>line.history.edges[id]))
        return {...event,edge_ids:event.edge_ids.filter(id=>line.history.edges[id]?.type!=='LineString'||chosen.has(id))}
      })
      const used=new Set(events.flatMap(event=>event.edge_ids))
      const edges=Object.fromEntries(Object.entries(line.history.edges).filter(([id])=>used.has(id)))
      return {...line,color,mode:'metro',history:{...line.history,color,events,edges}}
    })
  }
  return [...groups.values()].sort((a,b)=>a.name.localeCompare(b.name,'zh',{numeric:true}))
}

function properties(group:HistoryGroup,status:string){
  return {status,color:group.color}
}

export function snapshotFeatures(groups:HistoryGroup[],status:string,oneTrack=false):FeatureCollection {
  const features:FeatureCollection['features']=[]
  for(const group of groups){
    const hasCurrent=group.tracks.some(track=>track.status==='operating')
    if(group.tracks.length){
      const scoped=group.tracks.filter(track=>status==='all'||track.status===status)
      const statuses=new Set(scoped.map(track=>track.status))
      const tracks=oneTrack?[...statuses].flatMap(state=>singleTrack(
        scoped.filter(track=>track.status===state),track=>track.geometry)):scoped
      for(const track of tracks){
        features.push({
          type:'Feature',geometry:track.geometry,properties:properties(group,track.status),
        })
      }
      if(hasCurrent||status!=='operating'&&status!=='all')continue
    }
    for(const {history,context} of group.lines){
      if(context&&(status==='all'||status==='operating'))features.push({
        type:'Feature',geometry:context,properties:properties(group,'operating'),
      })
      if(context||group.tracks.length)continue
      const current=new Map<string,string>()
      for(const event of [...history.events].sort((a,b)=>a.date.localeCompare(b.date))){
        for(const id of event.edge_ids)current.set(id,lifecycle(event))
      }
      for(const [id,state] of current){
        const geometry=history.edges[id]
        if(geometry&&(status==='all'||state===status))features.push({
          type:'Feature',geometry,properties:properties(group,state),
        })
      }
    }
  }
  return {type:'FeatureCollection',features}
}

const latitudeScale=111195
function coordinates(origin:DrawingPoint){
  const longitudeScale=latitudeScale*Math.cos(origin[1]*Math.PI/180)
  return {
    project:([x,y]:number[]):DrawingPoint=>[(x-origin[0])*longitudeScale,(y-origin[1])*latitudeScale],
    unproject:([x,y]:DrawingPoint):DrawingPoint=>[x/longitudeScale+origin[0],y/latitudeScale+origin[1]],
  }
}

export function historyMapStage(lines:HistoryLine[],stage:string,origin:DrawingPoint){
  const draw=prepareHistoryMap(lines,origin)(stage)
  return (frame:PlaybackFrame)=>{
    const {base,progress,center}=draw(frame)
    return {features:{type:'FeatureCollection',features:[...base.features,...progress.features]} as FeatureCollection,center}
  }
}

export function prepareHistoryMap(lines:HistoryLine[],origin:DrawingPoint){
  const {project,unproject}=coordinates(origin)
  const layers:MotionLayer[]=lines.map(line=>{
    const edges:MotionLayer['edges']=new Map()
    for(const [id,g] of Object.entries(line.history.edges)){
      if(g.type!=='LineString')continue
      const [from,to]=drawingEndpoints(line.history.drawing_edges?.[id])
      edges.set(id,{id,from,to,points:g.coordinates.map(project)})
    }
    return {history:line.history,edges,color:line.color??historyPalette[0],stations:[]}
  })
  return (stage:string)=>{
    const motion=planHistoryMotion(layers,stage,{construction:true,operating:true,planned:true,disused:true,unknown:true},'connection')
    type Event=LineHistory['events'][number]
    const base:FeatureCollection={type:'FeatureCollection',features:[]}
    const changes:{index:number;id:string;event:Event}[]=[]
    function feature(index:number,event:Event,geometry:Geometry):FeatureCollection['features'][number]{
      return {type:'Feature',geometry,properties:{status:lifecycle(event),
        color:layers[index].color}}
    }
    motion.states.forEach(({now,before},index)=>{
      for(const [id,event] of now){
        const geometry=layers[index].history.edges[id]
        if(!geometry)continue
        if(motion.drawn(index,id,0)){
          changes.push({index,id,event})
          const prior=before.get(id)
          if(prior)base.features.push(feature(index,prior,geometry))
        }else base.features.push(feature(index,event,geometry))
      }
    })
    return (frame:PlaybackFrame)=>{
      const progress:FeatureCollection={type:'FeatureCollection',features:[]}
      for(const {index,id,event} of changes){
        const trace=motion.drawn(index,id,frame.growth)!
        if(trace.offset<=0)continue
        let geometry=layers[index].history.edges[id]
        if(trace.offset<trace.path.length){
          const tip=pointAlong(trace.path,trace.offset)
          geometry={type:'LineString',coordinates:[...trace.path.points.slice(0,tip.index+1),tip.point].map(unproject)}
        }
        progress.features.push(feature(index,event,geometry))
      }
      const drawn=motion.sample(Math.min(.999999,frame.growth))
      if(drawn&&frame.growth>0&&frame.growth<1)progress.features.push({type:'Feature',
        geometry:{type:'Point',coordinates:unproject(drawn.point)},properties:{status:'head',color:drawn.color}})
      return {base,progress,center:drawn?unproject(drawn.camera):undefined}
    }
  }
}
