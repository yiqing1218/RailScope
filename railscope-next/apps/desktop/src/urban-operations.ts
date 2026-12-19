import type { OperationList } from './operations-api'
import type { LineGroup } from './operations-directory'

export const SHANGHAI_LINE7 = 'metro:reference:shanghai-metro:7'

export function metroOperations(data:OperationList):OperationList {
  const services=data.services.filter(service=>service.mode==='metro')
  const serviceIds=new Set(services.map(service=>service.id))
  const corridors=data.corridors.filter(path=>path.mode==='metro')
  const corridorIds=new Set(corridors.map(path=>path.id))
  const runs=data.runs.filter(run=>serviceIds.has(run.service_id)&&(!run.corridor_id||corridorIds.has(run.corridor_id)))
  const runIds=new Set(runs.map(run=>run.id))
  const dates=data.dates_by_mode?.metro??[...new Set(runs.map(run=>run.service_date))].sort().reverse()
  const keys=new Set(corridors.map(path=>path.id+':'+path.version))
  const latest_run_dates=Object.fromEntries(Object.entries(data.latest_run_dates??{}).filter(([key])=>keys.has(key)))
  return {...data,services,corridors,runs,dates,dates_by_mode:{metro:dates},latest_run_dates,
    assignments:data.assignments.filter(item=>runIds.has(item.run_id))}
}

export function preferredMetroLine(groups:LineGroup[], dates:Record<string,string>):string|undefined {
  const metro=groups.filter(group=>group.mode==='metro')
  return metro.find(group=>group.id===SHANGHAI_LINE7)?.id
    ??metro.find(group=>group.corridors.some(path=>dates[path.id+':'+path.version]))?.id
    ??metro[0]?.id
}
