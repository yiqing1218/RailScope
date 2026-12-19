import type {Entity} from './api'

export type MapLineCandidate={snapshot:string;lineId?:string;edgeId?:string;lineName?:string}
export type MapLinePick=Omit<MapLineCandidate,'snapshot'>&{requestId:number}

const physicalLineClasses=new Set(['railway','conventional','high_speed','freight'])
const inactive=new Set(['disused','abandoned','construction','planned'])

/** Use the geometry actually clicked, never a parent picked for the inspector. */
export function mapCorridorCandidate(snapshot:string, clicked:Pick<Entity,'id'|'kind'|'status'|'class'|'name'|'has_edge'>):MapLineCandidate|undefined{
  if(!snapshot||!clicked.id||inactive.has(clicked.status))return
  if(clicked.kind==='rail'&&clicked.has_edge&&clicked.status==='operating'&&clicked.class!=='unknown')
    return {snapshot,edgeId:clicked.id,lineName:clicked.name||undefined}
  if(clicked.kind==='line'&&physicalLineClasses.has(clicked.class))
    return {snapshot,lineId:clicked.id,lineName:clicked.name||undefined}
}

export function requestMapCorridorPick(candidate:MapLineCandidate|undefined,snapshot:string,requestId:number):MapLinePick|undefined{
  if(!candidate||candidate.snapshot!==snapshot||(!candidate.lineId&&!candidate.edgeId))return
  const {lineId,edgeId,lineName}=candidate
  return {requestId,lineId,edgeId,lineName}
}
