import { convertFileSrc, invoke } from '@tauri-apps/api/core'
import type { Feature, Geometry, MultiPolygon, Polygon } from 'geojson'
import type {PaletteRoute} from './urban-palette'
import type { siteAreaNames, siteRoleNames } from './cartography'

export type Kind = 'rail' | 'metro' | 'road' | 'station' | 'poi' | 'facility' | 'line'
export type Bounds = [number, number, number, number]

export type Pack = {
  snapshot: string
  region: string
  source: string
  source_file: string
  source_sha256: string
  license: string
  basemap: string | null
  min_zoom: number
  max_zoom: number
  bounds: Bounds
  counts: Partial<Record<Kind, number>>
  source_schema: number
  source_objects: Record<string, number>
}
export type Summary = {
  id: string
  render_id: number
  name: string
  kind: Kind
  class: string
  status: string
  bounds: Bounds
  workspace_category?: string
}
export type LineConnection={site:Summary;line:Summary;node_id:string;source_ref:string}
export type Entity = Summary & {
  source_ref: string
  source_version: number
  verification: string
  confidence: string
  tags: Record<string, string>
  semantics: { rail_system:string; render_class: string; lifecycle: string; reason: string; speed_kmh: number | null;
    gauge_mm: number | null; electrification: string | null; business: string | null; technical: string | null; grade: number | null }
  memberships: Summary[]
  map_line_reference?: {line:Summary;source:string;snapshot:string;source_version:number;verification_status:string;confidence:string}|null
  station_links: {line:Summary;relation:'infrastructure'|'route_reference'|'service'|'area_track';evidence:string;source_ref:string}[]
  site: {
    role:keyof typeof siteRoleNames
    evidence:string
    owner:Summary|null
    areas:{object:Summary;kind:keyof typeof siteAreaNames;evidence:string}[]
  }|null
  has_geometry: boolean
  has_edge: boolean
}
export type Override = { name: string; note: string; color: string; point: [number, number] | null; group: string;
  width?:number|null;opacity?:number|null;designation?:string;operator?:string;category?:string;associated_lines?:string[];
  profile?:ObjectProfile;import_sources?:Record<string,ImportSource>;station_drawing?:DrawingSettings }
export type ImportSource = { reference:string;version:string;verification_status:string;confidence:number|null }
export type ObjectProfile = {
  former_names:string[];other_names:string[];business:string|null;technical:string|null;station_grade:string|null;
  rail_type:string|null;railway_grade:string|null;urban_system:string|null;city:string|null;opened_on:string|null;
  speed_kmh:number|null;gauge_mm:number|null;electrification:string|null;track_type:string|null;
  sections:{code:string;name:string;status:string;opened_on:string|null;edge_ids:string[];events?:{date:string;status:string;label?:string}[]}[];extra:Record<string,string>
}
export type Workspace = { revision: number; value: Override; can_undo: boolean; can_redo: boolean }
export type Inspection = { entity: Entity; workspace: Workspace; workspace_stations?:Summary[];map_service_group?:Summary[] }
export type Page = { items: Summary[]; next: string | null }
export type Filter = { kind?: Kind; classes?: string[]; parent?: string; query: string; bbox?: Bounds; cursor?: string }
export type Stats = { hits: number; misses: number; evictions: number; bytes: number; read_micros: number; pending: number;
  disk_hits: number; precise_tiles: number; precise_micros: number }
export type Route = { edges: string[]; meters: number; verification: string; geometry: Geometry | null }
export type Visual = Pick<Summary, 'id' | 'render_id' | 'kind' | 'class'> & {
  value: Override; station?: {render_id:number;mode:'rail'|'metro';name:string;line_rids?:number[]}|null
}
export type ExchangeScope = {kind:string;query?:string;parent?:string;date?:string;format:string}
export type ExchangeReport = {documents:number;records:number;changed:number;first_date:string|null}
export type Conflict = { entity: string; source_snapshot: string; reason: string }
export type Group = { name: string; count: number }
export type RawSource={ref:string;kind:string;version?:number;tags?:Record<string,string>;license:string;
  complete:boolean;point?:[number,number];next?:number;rows:Array<{ordinal:number;ref:string;role?:string;longitude?:number;latitude?:number}>}
export type BusinessLineList = { lines: {id: string; name: string; member_count: number}[]; undo: boolean; redo: boolean }
type LineEditRequest = {action: 'list' | 'undo' | 'redo'} |
  {action: 'create'; name: string; sources: string[]; split_at: number | null} |
  {action: 'rename'; id: string; name: string} |
  {action: 'members'; id: string; offset: number}

export type MapStationLabel = {name:string;mode:'rail'|'metro';point:[number,number]}
export type FocusStation = MapStationLabel & {render_id:number;interchange:boolean}
export type Boundary = Feature<Polygon|MultiPolygon>
export type AdminBoundary = {id:number;name:string;level:string}
export type HistoryEvent = {code:string;name:string;date:string;status:string;edge_ids:string[];source?:ImportSource}
export type HistoryDrawingEdge = {edge_id:string;from_node:string;to_node:string;interval?:[number,number]}
export type LineHistory = {name:string;snapshot:string;color?:string|null;source?:ImportSource|null;events:HistoryEvent[];
  edges:Record<string,Geometry>;drawing_edges?:Record<string,HistoryDrawingEdge>;missing_edges:string[]}
export type HistoryEntry = {id:string;name:string;aliases:string[]}
export type UrbanNetwork = {name:string;bounds:Bounds;lines:number}
export type MetroAtlas={snapshot:string;truncated:boolean;base:{kind:string;geometry:Geometry}[];
  tracks:{id:string;name:string;status:string;geometry:Geometry;source_ref:string;source_version:number;verification:string;confidence:string;
    from_node:string;to_node:string;start_date:string|null;color:string|null}[]}
export type LayoutKind = 'main'|'track'|'yard'|'siding'|'spur'|'crossover'|'platform'|'platform_source'|
  'boundary'|'building'|'railway_land'|'switch'|'signal'|'buffer_stop'|'station'
export type LayoutObject = {
  node_id?:string|null
  id:string;kind:LayoutKind;mode:'rail'|'metro'|null;name:string;reference:string|null;status:string;
  source_ref:string;source_version:number;verification:string;confidence:string;station_evidence:string|null;
  from_node:string|null;to_node:string|null;meters:number|null;geometry:Geometry
}
export type StationLayout = {
  lines:Record<string,LayoutLine>
  station_id:string;name:string;snapshot:string;mode:'rail'|'metro';center:[number,number];radius_m:number;
  objects:LayoutObject[];nodes:Record<string,[number,number]>;truncated:boolean;revision:number;drawing:DrawingSettings|null
}
export type LayoutLine = {name:string;origin:string|null;destination:string|null;edges:string[];source_ref:string;source_version:number;verification:string;confidence:string
  origin_point?:[number,number]|null;destination_point?:[number,number]|null}
export type YardStroke='natural'|'straight'|'angled'|'rounded'
export type DrawingSettings = {
  strokes?:Record<string,YardStroke>;learn?:boolean;style?:YardStroke|null
  pins?:Record<string,[number,number]>;detail?:number|null
  free_alignment?:boolean;turnout_angle?:number|null
  directions?:Record<string,{left?:string|null;right?:string|null}>
  axis_deg:number|null;body_start_m:number|null;body_end_m:number|null;
  body_scale:number;left_scale:number;right_scale:number;track_spacing:number;straighten:number
}

export const api = {
  packs: () => invoke<{ active: Pack | null; packs: Pack[]; repair_start_snapshot: string | null }>('list_data_packs'),
  activate: (snapshot: string) => invoke<Pack>('activate_data_pack', { snapshot }),
  install: (path:string,job:string)=>invoke<Pack>('install_data_pack',{path,job}),
  packJob:(job:string,cancel=false)=>invoke<[number,number]|null>('data_pack_job',{job,cancel}),
  page: (snapshot: string, filter: Filter) => invoke<Page>('catalog_page', { snapshot, filter }),
  entity: (snapshot: string, id: string) => invoke<Inspection>('get_entity', { snapshot, id }),
  lineStations: (snapshot:string,id:string)=>invoke<Summary[]>('get_line_stations',{snapshot,id}),
  lineConnections:(snapshot:string,id:string)=>invoke<LineConnection[]>('get_line_connections',{snapshot,id}),
  geometry: (snapshot: string, id: string) => invoke<Geometry | null>('get_geometry', { snapshot, id }),
  lineHistory: (snapshot:string,id:string)=>invoke<LineHistory|null>('get_line_history',{snapshot,id}),
  metroHistories: (snapshot:string)=>invoke<HistoryEntry[]>('list_metro_histories',{snapshot}),
  metroAtlas: (snapshot:string)=>invoke<MetroAtlas>('get_metro_atlas',{snapshot}),
  urbanPalette: (snapshot:string)=>invoke<PaletteRoute[]>('get_urban_palette',{snapshot}),
  urbanNetworks: (snapshot:string)=>invoke<UrbanNetwork[]>('list_urban_networks',{snapshot}),
  urbanTracks: (snapshot:string,bounds:Bounds,shanghai:boolean)=>invoke<MetroAtlas>('get_urban_tracks',{snapshot,bounds,shanghai}),
  networkHistories: (snapshot:string,bounds?:Bounds)=>invoke<HistoryEntry[]>('list_network_histories',{snapshot,bounds:bounds??null}),
  stationLayout: (snapshot:string,id:string,radiusM:number)=>invoke<StationLayout>('get_station_layout',{snapshot,id,radiusM}),
  saveStationDrawing: (snapshot:string,id:string,expected:number,drawing:DrawingSettings)=>
    invoke<Workspace>('save_station_drawing',{snapshot,id,expected,drawing}),
  boundaryList: (snapshot:string,region:string)=>invoke<AdminBoundary[]|null>('get_admin_boundary',{snapshot,region,id:null}),
  boundary: (snapshot:string,id:number)=>invoke<Boundary>('get_admin_boundary',{snapshot,region:'',id}),
  focusStations: (snapshot:string,lineIds:string[],stationIds:string[])=>invoke<FocusStation[]>('get_focus_stations',{snapshot,lineIds,stationIds}),
  exportStationLabels: (snapshot:string,bounds:Bounds)=>invoke<MapStationLabel[]>('get_export_station_labels',{snapshot,bounds}),
  rawSource:(snapshot:string,reference:string,offset=0)=>invoke<RawSource>('get_osm_source',{snapshot,reference,offset}),
  importMetadata: (snapshot:string,content:string,preview:boolean)=>
    invoke<{records:number;changed:number;preview:boolean}>('import_external_data',{snapshot,content,preview}),
  exportMetadata: (snapshot:string,filter:{kind:string;query?:string;cursor?:string;parent?:string})=>
    invoke<{content:string;count:number;next:string|null}>('export_external_data',{snapshot,filter}),
  exchangeArchive:(snapshot:string,job:string,scope?:ExchangeScope,preview=false)=>
    invoke<ExchangeReport|null>('exchange_archive',{snapshot,job,scope:scope??null,preview}),
  exchangeProgress:(job:string,cancel=false)=>invoke<[number,number]|null>('exchange_job',{job,cancel}),
  lineTracks: (snapshot:string,id:string)=>invoke<unknown[]>('external_line_tracks',{snapshot,id}),
  lineEdit: <T>(snapshot: string, request: LineEditRequest) => invoke<T>('edit_business_line', {snapshot, request}),
  update: (snapshot: string, id: string, expected: number, value: Override) =>
    invoke<Workspace>('update_workspace', { snapshot, id, expected, value }),
  replay: (snapshot: string, id: string, expected: number, redo: boolean) =>
    invoke<Workspace>('replay_workspace', { snapshot, id, expected, redo }),
  visuals: (snapshot: string, after?: string) => invoke<Visual[]>('workspace_visuals', { snapshot, after }),
  conflicts: (snapshot: string) => invoke<Conflict[]>('workspace_conflicts', { snapshot }),
  groups: (snapshot: string) => invoke<Group[]>('workspace_groups', { snapshot }),
  groupMembers: (snapshot: string, group: string, after?: string) =>
    invoke<Page>('workspace_group_members', { snapshot, group, after }),
  route: (snapshot: string, start: string, end: string, job: string) =>
    invoke<Route>('query_path', { snapshot, start, end, job }),
  cancel: (job: string) => invoke<void>('cancel_path', { job }),
  diagnostics: () => invoke<Stats | null>('diagnostics'),
}

export function tileTemplate(snapshot: string, archive = false) {
  return `${convertFileSrc('', 'railscope-tile').replace(/\/+$/, '')}/${snapshot}/{z}/{x}/{y}${archive ? '/archive' : ''}`
}

export function thematicAsset(name:string){
  return `${convertFileSrc('', 'railscope-tile').replace(/\/+$/, '')}/theme/${name}`
}
