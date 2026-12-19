import type {ArchiveLine,ArchiveStation} from './research-data'

function dateBoundary(date:string){
  if(date.length===10)return date
  if(date.length===4)return date+'-12-31'
  const [year,month]=date.split('-').map(Number)
  return new Date(Date.UTC(year,month,0)).toISOString().slice(0,10)
}
export {dateBoundary as endOfPeriod}

export function stationsAtDate(line:ArchiveLine, day:string){
  const dated=line.events.filter(event=>event.date&&!event.forecast&&(event.url||event.source))
  const openedSections=new Map<string,boolean>()
  const delayedStations=new Map<string,string>()
  const normalize=(name:string)=>name.replace(/站$/,'')
  for(const event of dated){
    if(!event.date)continue
    const effective=dateBoundary(event.date)
    if(event.origin&&event.origin===event.destination&&/补开/.test(event.kind)){
      const name=normalize(event.origin)
      const previous=delayedStations.get(name)
      if(!previous||effective<previous)delayedStations.set(name,effective)
      continue
    }
    if(!event.section||effective>day)continue
    if(event.status==='operating')openedSections.set(event.section,true)
    if(event.status==='disused')openedSections.set(event.section,false)
  }
  const results:Array<ArchiveStation&{displayName:string;originalName:boolean;eventUrl?:string}>=[]
  for(const station of line.stations??[]){
    const stationEvents=(line.station_events??[]).filter(item=>item.section_id===station.section_id&&item.seq===station.seq)
    const resolved=stationEvents.filter(item=>dateBoundary(item.date)<=day)
    const openingAfter=stationEvents.some(item=>item.kind==='opening')&&!resolved.some(item=>item.kind==='opening')
    if(openingAfter||day<(delayedStations.get(normalize(station.name))??''))continue
    const status=resolved.filter(item=>item.kind==='opening'||item.kind==='closure').at(-1)
    if(status?.kind==='closure')continue
    if(!status?.kind&&(!station.section_id||!openedSections.get(station.section_id)))continue
    const pastRename=resolved.filter(item=>item.kind==='rename').at(-1)
    const futureRename=stationEvents.find(item=>item.kind==='rename'&&dateBoundary(item.date)>day)
    const name=pastRename?.name??futureRename?.previous_name
    results.push({...station,displayName:name??station.name,originalName:!!name,
      eventUrl:pastRename?.url??futureRename?.url??status?.url})
  }
  return results
}
