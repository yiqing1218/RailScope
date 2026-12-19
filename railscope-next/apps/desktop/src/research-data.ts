import {invoke} from '@tauri-apps/api/core'
import type { Geometry } from 'geojson'
import type { HistoryLine } from './history-model'
import {singleTrack} from './history-appearance'
import {endOfPeriod} from './history-stations'

export type PlanDate={day:string;runs:number;bound:number}
export type PlanIndex={days:PlanDate[];categories:string[];cities:string[];gaps:{day:string;reason:string;count:number}[]}
export type StationCall=Pick<PlanRun,'id'|'day'|'code'|'origin'|'destination'|'arrival'|'departure'>
export type StationDay={items:StationCall[];next:number|null}
export type PlanRun={
  id:string;day:string;code:string;display_code?:string;aliases:string;category:string;record:string;origin:string;destination:string;
  departure:number|null;arrival:number|null;corridor:string|null;reason:string;stop_count:number
}
export type PlanStop={
  station_id:string;name:string;rail_id:string|null;x:number|null;y:number|null;seq:number;code:string;
  arrival:number|null;departure:number|null;evidence:string;arrival_code?:string|null;departure_code?:string|null;
}
export type PlanDetail=PlanRun&{stops:PlanStop[];identity_events?:{seq:number;kind:'number_change'|'direction_change';url:string;note:string}[];geometry?:Geometry;meters?:number;edges?:number;
  reference?:{source:string;verification:string;snapshot:string};
    manual_corridor?:{id:string;version:number;name:string};
  missing_intervals?:{from_code:string;from_name:string;from_id:string|null;to_code:string;to_name:string;to_id:string|null;
    reason:'station_identity'|'missing_candidate'}[];
  parallel?:{id:string;code:string;stops:PlanStop[]}[];source?:{label:string;url:string;version:string}}
export type PlanMarker={id:string;label:string;point:[number,number]}
export type NationalMarker=PlanMarker&{day:string;origin_operating_date:string;category:string}
export type NationalRun=PlanRun&{origin_operating_date:string;active:boolean;schedule_version?:string;operation_status?:string}
export type NationalFrame={day:string;seconds:number;markers:NationalMarker[];
  stats:{planned_today:number;reference_today:number;through_today:number|null;active:number;active_previous_days?:number;located:number;unlocated:number;missing_reference?:number;missing_motion?:number;timing_unknown_today?:number};
  coverage:{status:'complete_for_imported_window'|'incomplete'|'unavailable';missing_days:string[];partial_days:string[]}}
export type ScheduleStation={id:string;name:string;x:number|null;y:number|null}
export type SectionRun={id:string;code:string;seq:number;forward:boolean;departure:number;arrival:number}
export type NationalSectionRun=SectionRun&{day:string;origin_operating_date:string;schedule_version?:string}
export type PlanPage={items:PlanRun[];next:number|null;total:number}
export type ArchiveEvent={
  date:string|null;precision:'year'|'month'|'day'|null;kind:string;status:string|null;forecast:boolean;
  label:string;locator:string;section:string|null;section_name:string;origin:string;destination:string;
  source:string;url:string;version:string;geometry:Geometry|null;geometry_source:string
}
export type StationEvidence={city:string;name:string;station_type:string;opened_on:string|null;station_code:string|null;former_names:string|null;operator:string|null;levels:string|null;platform_count:string|null;track_count:string|null;accessibility:string|null;url:string;source_date:string;source_locator:string}
export type ArchiveStation={seq:number;name:string;section:string|null;section_id:string|null;x:number|null;y:number|null;
  current:boolean;url?:string;source_date?:string;source_locator?:string}
export type ArchiveStationEvent={section_id:string;seq:number;date:string;precision:'day'|'month'|'year';
  kind:'opening'|'rename'|'closure';name:string|null;previous_name:string|null;url:string}
export type ArchiveLine={
  id:string;mode:'rail'|'metro';city:string;name:string;class:string;status:string;origin:string;destination:string;
  operator:string;color:string;events:ArchiveEvent[];context?:Geometry;
  catalog_ids?:string[];
  stations?:ArchiveStation[];
  station_events?:ArchiveStationEvent[];
  sections?:{name:string;origin:string;destination:string;status:string}[];
  profile?:{label:string;value:string;date:string;url:string}[];
}

function read<T>(action:string,fields:Record<string,unknown>={}){
  return invoke<T>('research_data',{request:{action,...fields}})
}
export const research={
  status:()=>read<PlanIndex|null>('status'),
  runs:(day:string,query:string,category:string,offset=0)=>read<PlanPage|null>('runs',{day,query,category,offset}),
  nationalFrame:(day:string,seconds:number)=>read<NationalFrame|null>('national_frame',{day,seconds}),
  nationalRuns:(day:string,seconds:number,scope:'day'|'running',query:string,offset:number)=>
    read<{items:NationalRun[];next:number|null;total:number}|null>('national_runs',{day,seconds,scope,query,category:'',offset}),
  run:(id:string)=>read<PlanDetail|null>('run',{id}),
  frame:(day:string,seconds:number)=>read<PlanMarker[]|null>('frame',{day,seconds}),
  scheduleStations:(query:string)=>read<ScheduleStation[]>('schedule_stations',{query}),
  nationalSectionRuns:(day:string,from:string,to:string)=>read<NationalSectionRun[]>('national_section_runs',{day,from,to}),
  sectionRuns:(day:string,from:string,to:string)=>read<SectionRun[]>('section_runs',{day,from,to}),
  history:(city?:string)=>read<ArchiveLine[]>('history',{city:city??null}),
  line:(id:string)=>read<ArchiveLine|null>('line',{id}),
  stationEvidence:(name:string,line_ids:string[])=>read<StationEvidence[]>('station_evidence',{name,line_ids}),
  stationDay:(id:string,day:string,offset:number,snapshot?:string,line_id?:string)=>
    read<StationDay|null>('station_day',{id,day,offset,snapshot,line_id}),
}

export const externalUrl=(value?:string|null)=>value&&/^https?:\/\//i.test(value)?value:undefined
export const lineTitle=(line:ArchiveLine)=>line.mode==='metro'&&!line.name.startsWith(line.city)?line.city+' · '+line.name:line.name
export const archiveColor=(value:string|null|undefined)=>value&&/^#[0-9a-fA-F]{6}$/.test(value)?value:undefined

export function archiveHistory(lines:ArchiveLine[]):HistoryLine[]{
  return lines.map(line=>{
    const edges:Record<string,Geometry>={}
    const drawing_edges:NonNullable<HistoryLine['history']['drawing_edges']>={}
    const events=line.events.flatMap((event,i)=>{
      if(!event.date||event.forecast)return []
      const id=event.section
      if(id&&event.geometry&&event.status){
        const displayNode=(point:number[])=>id+':'+point.slice(0,2).join(',')
        if(event.geometry.type==='MultiLineString'){
          event.geometry.coordinates.forEach((coords,part)=>{
            if(coords.length<2)return
            const key=id+'/'+part
            edges[key]={type:'LineString',coordinates:coords}
            drawing_edges[key]={edge_id:key,from_node:displayNode(coords[0]),to_node:displayNode(coords.at(-1)!)}
          })
        }else if(event.geometry.type==='LineString'&&event.geometry.coordinates.length>=2){
          edges[id]=event.geometry
          drawing_edges[id]={edge_id:id,from_node:displayNode(event.geometry.coordinates[0]),to_node:displayNode(event.geometry.coordinates.at(-1)!)}
        }
      }
      const edge_ids=id&&event.geometry&&event.status?Object.keys(edges).filter(key=>key===id||key.startsWith(id+'/')):[]
      const label=[event.section_name,event.kind,event.precision==='day'?'':event.date,edge_ids.length?'现状轨道参考':''].filter(Boolean).join(' · ')
      return [{
        code:id??line.id+'/'+i,
        name:label,date:endOfPeriod(event.date),status:event.status??'unknown',edge_ids,
        display_date:event.date,
        source:{reference:externalUrl(event.url)??event.source??'移交资料',version:event.version??'',
          verification_status:'automatic_reference',confidence:null},
      }]
    }).sort((a,b)=>a.date.localeCompare(b.date))
    const context=line.context
    const display=line.mode==='metro'&&context?.type==='MultiLineString'?{
      ...context,coordinates:singleTrack(context.coordinates,coordinates=>({type:'LineString',coordinates})),
    }:context
    return {id:line.id,context:display,mode:line.mode,color:archiveColor(line.color),history:{
      name:lineTitle(line),snapshot:'移交资料',events,edges,drawing_edges,missing_edges:[],
    }}
  })
}
