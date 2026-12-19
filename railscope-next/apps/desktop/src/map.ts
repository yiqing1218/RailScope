import { t } from './i18n'
import { isImagery, permitsGroup, providers, type ImageryOverlay, type MapTheme } from './basemap'
import {themeInfo,type ThematicTheme} from './thematic-basemaps'
import {ThematicMap} from './thematic-map'
import maplibre, { type ExpressionSpecification, type GeoJSONSource, type MapGeoJSONFeature } from 'maplibre-gl'
import type { Feature, FeatureCollection, Geometry, Point } from 'geojson'
import { type Bounds, type FocusStation, type Kind, type Pack, type Summary, type Visual, tileTemplate } from './api'
import { trainColor } from './train-color'
import type {UrbanPalette} from './urban-palette'
import { trackSymbol, defaultTrackViews, facilityStyles, lifecycle, lifecycles, metroColor, metroStationSymbols, nationalStationSymbols, nonRailStationNames, railPaint, siteIcon, sites, siteSymbol, stationColors, svgSymbol, trackProperty, type TrackViews } from './cartography'
import { defaultLayers, type Visibility, type LayerGroup } from './layers'
import { corridorKey, trustLabel, type CorridorMap, type CorridorMapProperties } from './operations-api'

export type MapTrain = { id:string; label:string; point:[number,number]; bearing?:number; kind:'rail'|'metro' }
export type FocusLevel = 'line'|'corridor'|'run'|'train'
export type FocusAppearance = {lineIds:string[]; tint?:string}
const colors = { rail: '#DF4244', metro: metroColor, road: '#9f771f', station: '#314C65', facility: '#627880', poi: '#9f771f' }
const vectorSources = {
  rail: 'rail', metro: 'metro', road: 'road', station: 'points', poi: 'points', facility: 'facilities',
}
const selection = '#3178C6'
type SelectableKind = Exclude<Kind, 'line'>

const trackLayers = (kind: 'rail' | 'metro') => Object.keys(lifecycles).map(life=>`${kind}-${life}`)
const localTrackLayers = ['rail-local-active','rail-local-unknown','rail-local-construction','rail-local-proposed']
const serviceTrackLayers = ['rail-service-active','rail-service-unknown','metro-service-active','metro-service-unknown']
const auxiliaryTrack:ExpressionSpecification=['in',trackSymbol,['literal',['track_siding','track_yard','track_spur','track_crossover']]]
const railwayLayers = [...trackLayers('rail'),...trackLayers('metro'),...localTrackLayers,...serviceTrackLayers]
const constructionNames = ['rail-construction-names','metro-construction-names','road-construction-names']
const plannedNames = ['rail-planned-names','metro-planned-names','road-planned-names']
const lineLabels = ['rail-line-names','metro-line-names',...constructionNames,...plannedNames]
const facilityGroups=['national','urban','local','unclassified'] as const
const facilityLayers=(system:string)=>Object.keys(facilityStyles).flatMap(key=>[`area-${system}-${key}`,`line-${system}-${key}`])
const stripes = ['metro-service-1','metro-service-2','metro-service-3']
const editId = 'workspace-points'
const stationSource = 'station-marks'
const focusStationSource = 'line-focus-station-marks'
const stationModes = ['rail','metro'] as const
const focusStationLayers=(mode:'rail'|'metro')=>[`${mode}-focused-stations`,`${mode}-focused-station-names`] as const
const hasStationNames=(mode:'rail'|'metro',visibility:Visibility)=>mode==='rail'?visibility.railStationNames:visibility.metroStationNames
const stationLabels = stationModes.flatMap(mode=>[`${mode}-station-names`,`${mode}-edited-station-names`])
const basemapSource='online-basemap'
const basemapLayer='online-basemap'
const contextGeography=['base-green','base-water','base-water-line','base-road']
const contextCities=['city-core','place-labels']
const contextIds=[...contextGeography,'base-admin',...contextCities].map(id=>`context-${id}`)
const detailBaseZoom=9
const regionalPreviewLimit=12
const baseLayers=['land','base-green','base-water','base-water-line','base-buildings','base-admin','base-road','city-core','place-labels','minor-places','local-road-names',...contextIds]
const labelLayers = [...lineLabels,'road-names',...stationLabels,'facility-labels','poi-labels','business-badges','technical-badges','city-core','place-labels','minor-places','local-road-names']
const trainKinds=['rail','metro'] as const
const trainMarkers=trainKinds.map(mode=>`${mode}-train-marker`)
const nationalMarker='national-train-marker'
const nationalLabel='national-train-label'
const nationalRoute='national-plan-route'
const nationalRouteCasing='national-plan-route-casing'
const nationalStops='national-plan-stops'
const nationalHalo='national-train-halo'
const nationalSelectedLabel='national-selected-label'
const nationalLayers=[nationalRouteCasing,nationalRoute,nationalStops,nationalHalo,nationalMarker,nationalLabel,nationalSelectedLabel]
const trainLabels=trainKinds.map(mode=>`${mode}-train-label`)
const corridorInventory = 'saved-corridors'
export const corridorColors = {rail:'#7550b9',metro:'#05887e'}
const overlays=[...trainMarkers,...trainLabels,...nationalLayers,'train-route','corridor-route','seam-arrival','seam-departure','seam-alternative','seam-contact','seam-continuous-reference','seam-unverified-berth',corridorInventory,'operation-focus','exact-point','exact-line','exact-area',editId]
const layerIds: Record<LayerGroup, string[]> = {
  geography:['land','base-green','base-water','context-base-green','context-base-water'],
  referenceRoads:['base-road','context-base-road'],waterLines:['base-water-line','context-base-water-line'],buildings:['base-buildings'],
  boundaries:['base-admin','context-base-admin'],
  cities:[...contextCities,...contextCities.map(id=>`context-${id}`)], villages:['minor-places'],localNames:['local-road-names'],localPoi:['poi-labels'],
  rail:trackLayers('rail').filter(id=>!['rail-construction','rail-proposed'].includes(id)),railNames:['rail-line-names'],station:['rail-stations','rail-edited-stations'],railStationNames:['rail-station-names','rail-edited-station-names',...focusStationLayers('rail')],
  facility:[...facilityLayers('national'),'national-facility-points','national-site-fill','national-site-outline'],
  technical:['facility-symbols','facility-labels','operating-site-symbols','operating-site-labels','technical-badges','business-badges'],signals:['signal-symbols'],relics:[],
  metro:[...trackLayers('metro').filter(id=>!['metro-construction','metro-proposed'].includes(id)),...stripes],metroNames:['metro-line-names'],metroStations:['metro-stations','metro-edited-stations'],metroStationNames:['metro-station-names','metro-edited-station-names',...focusStationLayers('metro')],
  railConstruction:['rail-construction',constructionNames[0]],metroConstruction:['metro-construction',constructionNames[1]],
  railPlanned:['rail-proposed',plannedNames[0]],metroPlanned:['metro-proposed',plannedNames[1]],
  railServiceTracks:serviceTrackLayers.slice(0,2),metroServiceTracks:serviceTrackLayers.slice(2),
  localRail:localTrackLayers.slice(0,2),localConstruction:[localTrackLayers[2]],localPlanned:[localTrackLayers[3]],localFacilities:[...facilityLayers('local'),'local-facility-points','local-site-fill','local-site-outline','local-device-symbols'],
  unknownFacilities:[...facilityLayers('unclassified'),'unclassified-facility-points','unclassified-site-fill','unclassified-site-outline','operating-site-fill','operating-site-outline','unclassified-device-symbols'],
  interchanges:[],metroFacilities:[...facilityLayers('urban'),'urban-facility-points','metro-entrances','metro-site-fill','metro-site-outline'],
  metroTechnical:['metro-device-symbols'],
  road:['road'],roadConstruction:['road-construction',constructionNames[2]],roadPlanned:['road-proposed',plannedNames[2]],roadNames:['road-names'],roadSites:['poi','poi-area'],
  route:['train-route',nationalRoute,nationalRouteCasing,nationalStops],corridor:[corridorInventory,'corridor-route','operation-focus','seam-arrival','seam-departure','seam-alternative','seam-contact','seam-continuous-reference','seam-unverified-berth'],
  railTrains:[trainMarkers[0],trainLabels[0],nationalMarker,nationalLabel,nationalHalo,nationalSelectedLabel],metroTrains:[trainMarkers[1],trainLabels[1]],edit:['exact-point','exact-line','exact-area',editId],
}
const interactiveLayers = [editId,...Object.values(layerIds).flat().filter(id=>!baseLayers.includes(id)&&!overlays.includes(id)&&id!=='poi-labels').reverse()]
const siteSymbols=[...stationModes.flatMap(mode=>[`${mode}-stations`,`${mode}-edited-stations`]),...stationLabels,...stationModes.flatMap(focusStationLayers),'operating-site-symbols','operating-site-labels']
const empty = { type: 'FeatureCollection', features: [] } as const
const palettes = {
  river: {water:'#b8dbee',land:'#fff',green:'#fff',built:'#fff',road:'#fff',label:'#34495a',halo:'#fff',admin:'#a6b0c1'},
  blueprint:{water:'#205276',land:'#122d50',green:'#183c5a',built:'#294867',road:'#407199',label:'#e3f4ff',halo:'#102e49',admin:'#528dad'},
  paper:{water:'#bfd9de',land:'#f9f5eb',green:'#d2dfc1',built:'#e6dcc8',road:'#c9bca4',label:'#54493f',halo:'#fffdf5',admin:'#b38772'},
  light: {water:'#dbe5eb',land:'#f7f8f9',green:'#e8eeeb',built:'#dde1e6',road:'#c3cbd4',label:'#424f5e',halo:'#fff',admin:'#8894a2'},
  color: {water:'#90c5de',land:'#f6ebd4',green:'#afd1a7',built:'#d7bba4',road:'#bc9b75',label:'#294856',halo:'#fff7e8',admin:'#8a7584'},
  dark: {water:'#071a28',land:'#121b2b',green:'#1a352e',built:'#29374d',road:'#46556d',label:'#e0ecff',halo:'#0c1422',admin:'#665f87'},
  transport: {water:'#fbfaf7',land:'#fbfaf7',green:'#fbfaf7',built:'#fbfaf7',road:'#fbfaf7',label:'#253a49',halo:'#fff',admin:'#fbfaf7'},
  relief: {water:'#b3d0dd',land:'#e6dfc6',green:'#cedabc',built:'#c6baaa',road:'#998b71',label:'#263e48',halo:'#f8f5eb',admin:'#7d7482'},
  imagery: {water:'#b9ced7',land:'#e6e9df',green:'#d2dccb',built:'#b8b8b6',road:'#e2e3dc',label:'#fff',halo:'#152024',admin:'#f1d1a1'},
} as const

function color(defaultColor: string | ExpressionSpecification): ExpressionSpecification {
  return ['case', ['boolean', ['feature-state', 'selected'], false], selection,
    ['to-color', ['coalesce', ['feature-state', 'color'], defaultColor]]]
}

const businessLabel: ExpressionSpecification = ['match', ['get','label'],
  ['线路','轨道','道路','铁路线路','未命名线路'], '', ['coalesce',['get','label'],'']]

export class MapController {
  readonly map: maplibre.Map
  private ready: Promise<void>
  private generation = 0
  private visibility:Visibility = defaultLayers
  private visualState: Visual[] = []
  private urbanPalette?:UrbanPalette
  private selected: { source: string; sourceLayer?: string; id: number } | undefined
  private theme: MapTheme = 'light'
  private focusLines:number[]=[]
  private workspaceFocusStations:number[]=[]
  private focusedStations:FocusStation[]=[]
  private imageryOverlay:ImageryOverlay='clean'
  private loadedProvider?:MapTheme
  private basemapFailed=false
  private thematicMap:ThematicMap
  private thematicError=false
  private contextMaxZoom?:number
  private history=false
  private networkStatus?:'all'|'operating'|'construction'|'planned'
  private trackViews: TrackViews = defaultTrackViews
  private filterZoom = -1
  private packId?: string
  private following = false
  private operationLevel?:FocusLevel
  private mapLineFocus=false
  private operationRuns = new Set<string>()
  private focusedLines: string[] = []
  private latestTrains:{trains:MapTrain[];selected?:string}={trains:[]}
  private unmutedPaint = new Map<string,Record<string,number|ExpressionSpecification>>()
  private corridorPopup?:maplibre.Popup

  constructor(element: HTMLElement, onPick: (id: number | null) => void, onMove: () => void, onError: (error: string) => void,
    onTrainPick?: (id: string) => void, onManualMove?:()=>void, onCorridorPick?:(id:string,version:number)=>void) {
    this.map = new maplibre.Map({
      container: element, center: [106, 33], zoom: 3.7, maxZoom: 22,
      maxCanvasSize: [5760,5760],
      dragRotate: false, pitchWithRotate: false, renderWorldCopies: false,
      maxTileCacheSize: 144, maxTileCacheZoomLevels: 4,
      localIdeographFontFamily: 'Microsoft YaHei UI',
      style: {
        version: 8,
        sources: {
          'line-history': {type:'geojson',data:{...empty,features:[]}},
          'line-history-progress': {type:'geojson',data:{...empty,features:[]}},
          [focusStationSource]:{type:'geojson',promoteId:'rid',data:{...empty,features:[]}},
          exact: { type: 'geojson', data: { ...empty, features: [] } },
          'train-path': { type: 'geojson', data: { ...empty, features: [] } },
          'seam-preview': { type: 'geojson', data: { ...empty, features: [] } },
          'corridor-path': { type: 'geojson', data: { ...empty, features: [] } },
          [corridorInventory]: { type: 'geojson', data: { ...empty, features: [] } },
          'operation-focus': { type:'geojson',data:{ ...empty,features:[] } },
          trains: { type: 'geojson', data: { ...empty, features: [] } },
          'national-trains':{type:'geojson',data:{...empty,features:[]}},
          'national-route':{type:'geojson',data:{...empty,features:[]}},
          [editId]: { type: 'geojson', promoteId: 'rid', data: { ...empty, features: [] } },
        },
        layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#cadde0' } },
          ...['line-history','line-history-progress'].flatMap(source=>(['planned','construction','operating','disused','unknown'] as const).map((status):maplibre.LayerSpecification=>({
            id:`${source}-${status}`,type:'line',source,filter:['==',['get','status'],status],
            layout:{'line-join':'round','line-cap':'round'},
            paint:{'line-width':4,'line-color':['coalesce',['get','color'],{operating:'#e23349',construction:'#d0842d',
              planned:'#8a68b3',disused:'#77838e',unknown:'#aab2b9'}[status]],
              ...(status==='planned'||status==='construction'?{'line-dasharray':status==='planned'?[1,3]:[5,3]}:{})}
          }))),{id:'line-history-head',type:'circle',source:'line-history-progress',filter:['==',['get','status'],'head'],
            paint:{'circle-radius':5,'circle-color':['coalesce',['get','color'],'#117568'],
              'circle-stroke-color':'white','circle-stroke-width':2}},
          {id:'line-history-stations',type:'circle',source:'line-history',minzoom:8,
            filter:['==',['get','status'],'historical-station'],
            paint:{'circle-radius':3,'circle-color':'white','circle-stroke-color':['coalesce',['get','color'],'#117568'],'circle-stroke-width':1.7}},
          {id:'line-history-station-names',type:'symbol',source:'line-history',minzoom:11,
            filter:['==',['get','status'],'historical-station'],
            layout:{'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':11,'text-offset':[0,1.05]},
            paint:{'text-color':'#183e43','text-halo-color':'#fff','text-halo-width':1.3}}],
      },
      attributionControl: false,
    })
    this.thematicMap=new ThematicMap(this.map)
    this.ready = new Promise<void>(resolve => this.map.once('load', () => resolve())).then(async () => {
      await Promise.all(Object.entries(sites).map(([id, [,, graphic]]) => new Promise<void>((resolve, reject) => {
        const img = new Image()
        img.onload = () => { if (!this.map.hasImage(id)) this.map.addImage(id, img, {pixelRatio:2}); resolve() }
        img.onerror = () => reject(new Error(t("无法载入地图符号 · {0}", id)))
        img.src = svgSymbol(graphic)
      })))
    })
    this.map.on('zoom', () => this.setZoomFilters())
    this.map.on('render', () => this.updateBasePreview())
    this.map.addControl(new maplibre.AttributionControl({ compact: true }), 'bottom-right')
    this.map.addControl(new maplibre.NavigationControl({ showCompass: false }), 'top-right')
    this.map.addControl(new maplibre.ScaleControl({ unit: 'metric' }), 'bottom-left')
    this.map.on('click', event => {
      const { x, y } = event.point
      const trainLayers=[...trainMarkers,nationalMarker].filter(id=>this.map.getLayer(id))
      if (trainLayers.length) {
        const hits=this.map.queryRenderedFeatures([[x-6,y-6],[x+6,y+6]], {layers:trainLayers})
        const delta=(hit:typeof hits[number])=>{
          if(hit.geometry.type!=='Point')return Infinity
          const p=this.map.project(hit.geometry.coordinates as [number,number])
          return Math.hypot(p.x-x,p.y-y)
        }
        const train=hits.sort((a,b)=>delta(a)-delta(b))[0]
        if (typeof train?.properties.run === 'string') {onTrainPick?.(train.properties.run); return}
      }
      const zoom=this.map.getZoom()
      const stationLayers=siteSymbols.filter(id=>this.map.getLayer(id))
      const stationHits=stationLayers.length?this.map.queryRenderedFeatures([[x-13,y-13],[x+13,y+13]],{layers:stationLayers}):[]
      const station=stationHits.find(hit=>zoom<16&&typeof hit.id==='number'&&!hit.state?.relocated&&
        (hit.properties?.mode==='rail'||hit.layer.id.startsWith('rail-')))
      if(station){this.selectFeature(station);onPick(station.id as number);return}
      const hits = this.map.queryRenderedFeatures([[x - 5, y - 5], [x + 5, y + 5]], {
        layers: interactiveLayers.filter(id => this.map.getLayer(id)),
      })
      const eligible=hits.filter(hit=>typeof hit.id==='number'&&!hit.state?.relocated)
      const point = eligible.find(hit=>hit.layer.id===editId||siteSymbols.includes(hit.layer.id)||hit.geometry.type==='Point')
      const precise=zoom>=16.5?eligible.find(hit=>(hit.layer.id==='exact-line'||/^(rail|metro)-/.test(hit.layer.id))&&hit.layer.type==='line'):undefined
      const picked = precise??point??eligible.find(hit=>hit.layer.type!=='fill')??eligible[0]
      if (!point && !precise && onCorridorPick && this.map.getLayer(corridorInventory)) {
        const matches = this.map.queryRenderedFeatures([[x-4,y-4],[x+4,y+4]],{layers:[corridorInventory]})
        const paths = new Map<string,CorridorMapProperties>()
        for (const hit of matches) {
          const path=hit.properties as CorridorMapProperties
          paths.set(corridorKey(path),path)
        }
        if (paths.size) {
          this.corridorPopup?.remove()
          const content=document.createElement('div')
          content.className='corridor-popup'
          const title=document.createElement('strong')
          title.textContent=t('共享通道')
          content.append(title)
          for (const path of paths.values()) {
            const row=document.createElement('button')
            row.type='button'
            row.className='station-link'
            row.textContent=`${path.name} · v${path.version} · ${t(trustLabel[path.verification_status])}`
            row.onclick=()=>{this.corridorPopup?.remove();onCorridorPick(path.id,path.version)}
            content.append(row)
          }
          if (typeof picked?.id==='number') {
            const id=picked.id
            const track=document.createElement('button')
            track.type='button'
            track.className='station-link'
            track.textContent=t('查看下方地图对象')
            track.onclick=()=>{this.corridorPopup?.remove();this.selectFeature(picked);onPick(id)}
            content.append(track)
          }
          this.corridorPopup=new maplibre.Popup({maxWidth:'340px'}).setLngLat(event.lngLat).setDOMContent(content).addTo(this.map)
          return
        }
      }
      this.selectFeature(picked)
      onPick(typeof picked?.id === 'number' ? picked.id : null)
      if(!picked)this.thematicMap.showDetails(event.point,event.lngLat)
    })
    this.map.on('moveend', onMove)
    this.map.on('movestart',event=>{
      if(!event.originalEvent)return
      this.following=false
      onManualMove?.()
    })
    this.map.on('dragstart',()=>{
      this.following=false
      onManualMove?.()
    })
    this.map.on('error', event => {
      const sourceId=(event as {sourceId?:string}).sourceId
      if(sourceId?.startsWith('thematic-')){
        if(!this.thematicError){
          this.thematicError=true
          onError('部分专题数据暂时无法加载。基础地图和铁路仍可查看。')
        }
        return
      }
      if(sourceId===basemapSource){
        if(!this.basemapFailed){
          this.basemapFailed=true
          if(this.map.getLayer(basemapLayer))this.map.setLayoutProperty(basemapLayer,'visibility','none')
          this.paintBasemap()
          onError(t("在线底图加载失败，已显示离线底图。可在视图中重试。"))
        }
        return
      }
      onError(event.error.message)
    })
  }

  async setPack(pack: Pack, overview = false) {
    const generation = ++this.generation
    await this.ready
    if (generation !== this.generation) return
    const changingPack = this.packId !== pack.snapshot
    const picked = changingPack ? undefined : this.selected
    if (changingPack) {
      this.clearSelection()
      this.corridorPopup?.remove()
    }
    this.packId = pack.snapshot
    this.visualState = []
    this.unmutedPaint.clear()
    this.updateEdits()
    for (const id of new Set(Object.values(layerIds).flat())) {
      if (this.map.getLayer(id)) this.map.removeLayer(id)
    }
    for (const id of ['transport', 'base', 'context', stationSource]) {
      if (this.map.getSource(id)) this.map.removeSource(id)
    }
    this.contextMaxZoom=undefined
    const tiles = [tileTemplate(pack.snapshot, overview)]
    if (pack.basemap) {
      this.map.addSource('base', {
        type: 'vector', tiles: [tileTemplate(pack.snapshot, true)], minzoom: 0, maxzoom: 7,
        attribution: 'Natural Earth',
      })
      this.map.addLayer({ id: 'land', type: 'fill', source: 'base', 'source-layer': 'land',
        paint: { 'fill-color': '#eef0e7', 'fill-outline-color': '#eef0e7' } })
    }
    this.map.addSource('transport', {
      type: 'vector', tiles, minzoom: pack.min_zoom, maxzoom: overview ? pack.max_zoom : 22, promoteId: 'rid',
      attribution: '© OpenStreetMap contributors · ODbL 1.0',
    })
    this.map.addSource(stationSource, {
      type:'vector', tiles:[`${tileTemplate(pack.snapshot)}/stations`], minzoom:7, maxzoom:22, promoteId:'rid',
    })
    if (pack.source_schema >= 3) {
      this.map.addSource('context', {
        type:'vector', tiles:[`${tileTemplate(pack.snapshot)}/context`], minzoom:3, maxzoom:8,
        attribution:'© OpenStreetMap contributors · ODbL 1.0',
      })
      this.contextMaxZoom=overview?22:detailBaseZoom
      this.addBaseLayers('context',3,this.contextMaxZoom)
    }
    this.addBaseLayers('transport',pack.source_schema>=3?detailBaseZoom:0)
    const road = {type:'line',source:'transport','source-layer':'road',layout:{'line-cap':'round','line-join':'round'}} as const
    for (const [id,phase,dash,opacity] of [['road-construction','construction',[4,3],.82],['road-proposed','planned',[1,3],.68]] as const) {
      this.map.addLayer({...road,id,filter:['==',['get','status'],phase],paint:{
        'line-color':color(colors.road),'line-width':['coalesce',['feature-state','width'],2],
        'line-dasharray':[...dash],'line-opacity':['coalesce',['feature-state','opacity'],opacity],
      }})
    }
    this.map.addLayer({...road,id:'road',
      filter:['!', ['in',['get','status'],['literal',['construction','planned','disused']]]],
      paint:{
        'line-color':color(colors.road),
        'line-width':['interpolate',['linear'],['zoom'],5,['coalesce',['feature-state','width'],.65],
          10,['coalesce',['feature-state','width'],1.35],14,['coalesce',['feature-state','width'],2.35],18,['coalesce',['feature-state','width'],4]],
        'line-opacity':['coalesce',['feature-state','opacity'],.63],
      },
    })
    this.addRailLayers()
    this.addSiteLayers()
    this.addBusinessLabels()
    this.map.moveLayer('city-core')
    if(this.map.getLayer('context-city-core')) this.map.moveLayer('context-city-core')
    this.addStationLayers()
    this.setFocusLine(this.focusLines,this.workspaceFocusStations,this.focusedStations)
    this.map.addLayer({ id: editId, source: editId, type: 'circle', filter:['!', ['has','mode']],
      paint: {
        'circle-radius': 5,
        'circle-color': ['case', ['boolean', ['feature-state', 'selected'], false], selection, ['to-color', ['get', 'color']]],
        'circle-stroke-width': 1.4, 'circle-stroke-color': '#fafbf6',
      } })
    this.map.addLayer({ id: 'exact-area', source: 'exact', type: 'fill', filter: ['==', ['geometry-type'], 'Polygon'],
      paint: { 'fill-color': selection, 'fill-opacity': 0.23 } })
    this.map.addLayer({ id: 'exact-line', source: 'exact', type: 'line',
      paint: { 'line-color': selection, 'line-width': 3 } })
    this.map.addLayer({ id: 'exact-point', source: 'exact', type: 'circle', filter: ['==', ['geometry-type'], 'Point'],
      paint: { 'circle-radius': 7, 'circle-color': selection, 'circle-stroke-width': 2, 'circle-stroke-color': '#fff' } })
    this.map.addLayer({id:'train-route',source:'train-path',type:'line',
      paint:{'line-color':['to-color',['get','tint'],'#775bd7'],'line-width':4,'line-opacity':.94}})
    this.map.addLayer({id:corridorInventory,source:corridorInventory,type:'line',layout:{'line-join':'round'},
      paint:{'line-color':['match',['get','mode'],'metro',corridorColors.metro,corridorColors.rail],
        'line-width':['interpolate',['linear'],['zoom'],4,2,10,3,16,4.5],
        'line-dasharray':[2.4,1.2],'line-opacity':.86}},'train-route')
    this.map.addLayer({id:'corridor-route',source:'corridor-path',type:'line',
      layout:{'line-cap':'round','line-join':'round'},
      paint:{'line-color':'#26798c','line-width':4.25,'line-opacity':.83}})
    this.map.addLayer({id:'seam-context',source:'seam-preview',type:'line',filter:['==',['get','role'],'context'],
      paint:{'line-color':'#798c98','line-width':1.4,'line-opacity':.72}})
    for(const [role,color] of [['arrival','#2365c0'],['departure','#be6418'],['alternative','#7c3ca9']] as const){
      this.map.addLayer({id:'seam-'+role,source:'seam-preview',type:'line',
        filter:['==',['get','role'],role],layout:{'line-cap':'round','line-join':'round'},
        paint:{'line-color':color,'line-width':5,'line-opacity':.9,'line-dasharray':[2.3,1.3]}})
    }
    this.map.addLayer({id:'seam-direction',source:'seam-preview',type:'symbol',
      filter:['==',['get','role'],'direction'],layout:{'text-field':'▲','text-size':12,'text-rotate':['get','heading'],
        'text-rotation-alignment':'map','text-allow-overlap':false},paint:{'text-color':'#14283b','text-halo-color':'#fff','text-halo-width':1}})
    this.map.addLayer({id:'seam-conflict',source:'seam-preview',type:'line',filter:['==',['get','role'],'conflict'],
      paint:{'line-color':'#e43a48','line-width':6,'line-dasharray':[1.1,.85]}})
    this.map.addLayer({id:'seam-contact',source:'seam-preview',type:'circle',filter:['all',['==',['geometry-type'],'Point'],['!=',['get','role'],'direction'],['!=',['get','role'],'unverified-berth'],['!=',['get','role'],'conflicting-berth']],
      paint:{'circle-radius':7,'circle-color':['match',['get','role'],'arrival','#2365c0','departure','#be6418','#7c3ca9'],
        'circle-stroke-color':'#fff','circle-stroke-width':2}})
    this.map.addLayer({id:'seam-continuous-reference',source:'seam-preview',type:'line',
      filter:['==',['get','role'],'continuous-reference'],layout:{'line-cap':'round','line-join':'round'},
      paint:{'line-color':'#7652a5','line-width':4.75,'line-opacity':.9}})
    this.map.addLayer({id:'seam-unverified-berth',source:'seam-preview',type:'circle',
      filter:['in',['get','role'],['literal',['unverified-berth','conflicting-berth']]],
      paint:{'circle-radius':8,'circle-color':'#fff','circle-stroke-color':['match',['get','role'],'conflicting-berth','#b3273c','#8759b4'],'circle-stroke-width':2}})
    this.map.addLayer({id:'operation-focus',source:'operation-focus',type:'line',
      layout:{'line-cap':'round','line-join':'round'},
      paint:{'line-color':['to-color',['get','tint'],'#218697'],'line-width':4.5,'line-opacity':.94}},'train-route')
    for(const [i,mode] of trainKinds.entries()){
      const filter:ExpressionSpecification=['==',['get','kind'],mode]
      this.map.addLayer({id:trainMarkers[i],source:'trains',type:'circle',filter,
        layout:{'circle-sort-key':['case',['boolean',['get','selected'],false],1,0]},paint:{
          'circle-radius':['case',['boolean',['get','selected'],false],7,4.5],
          'circle-color':mode==='metro'?'#008573':['to-color',['get','color'],'#7553cc'],'circle-stroke-color':'#fff','circle-stroke-width':1.5,
          'circle-opacity':['case',['boolean',['get','dimmed'],false],.24,1],
          'circle-stroke-opacity':['case',['boolean',['get','dimmed'],false],.24,1]}})
      this.map.addLayer({id:trainLabels[i],source:'trains',type:'symbol',minzoom:8,filter,layout:{
        'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':12,'text-offset':[0,1.15],
        'symbol-sort-key':['case',['boolean',['get','selected'],false],0,1]},
        paint:{'text-color':mode==='metro'?'#174740':'#322359','text-halo-color':'#fff','text-halo-width':1.1,
          'text-opacity':['case',['boolean',['get','dimmed'],false],.13,1]}})
    }
    this.map.addLayer({id:nationalRouteCasing,source:'national-route',type:'line',filter:['==',['geometry-type'],'LineString'],
      layout:{'line-cap':'round','line-join':'round'},paint:{'line-width':9,'line-color':'#fff','line-opacity':.94}})
    this.map.addLayer({id:nationalRoute,source:'national-route',type:'line',filter:['==',['geometry-type'],'LineString'],
      layout:{'line-cap':'round','line-join':'round'},paint:{'line-width':5.5,'line-color':['to-color',['get','color'],'#147a87']}})
    this.map.addLayer({id:nationalStops,source:'national-route',type:'circle',filter:['==',['geometry-type'],'Point'],
      paint:{'circle-radius':['case',['get','terminal'],6,3.8],'circle-color':'#fff',
        'circle-stroke-color':['to-color',['get','color'],'#147a87'],'circle-stroke-width':2.4}})
    this.map.addLayer({id:nationalHalo,source:'national-trains',type:'circle',filter:['==',['get','selected'],true],
      paint:{'circle-radius':15,'circle-color':['to-color',['get','color'],'#147a87'],'circle-opacity':.32,
        'circle-stroke-color':'#fff','circle-stroke-width':1.25}})
    this.map.addLayer({id:nationalMarker,source:'national-trains',type:'circle',
      layout:{'circle-sort-key':['case',['get','selected'],1,0]},paint:{
        'circle-radius':['interpolate',['linear'],['zoom'],4,['case',['get','selected'],9,2.8],9,['case',['get','selected'],10,4.9]],
        'circle-color':['to-color',['get','color'],'#147a87'],'circle-stroke-width':['case',['get','selected'],2.8,.9],'circle-stroke-color':'#fff',
        'circle-opacity':['case',['get','muted'],.46,1],'circle-stroke-opacity':['case',['get','muted'],.56,1]}})
    this.map.addLayer({id:nationalLabel,source:'national-trains',type:'symbol',minzoom:8,filter:['==',['get','selected'],false],
      layout:{'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':11,'text-offset':[0,1.15]},
      paint:{'text-color':'#105867','text-halo-color':'#fff','text-halo-width':1.3,'text-opacity':['case',['get','muted'],.42,1]}})
    this.map.addLayer({id:nationalSelectedLabel,source:'national-trains',type:'symbol',filter:['==',['get','selected'],true],
      layout:{'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':15,'text-offset':[0,-1.5],'text-allow-overlap':true},
      paint:{'text-color':'#142d3b','text-halo-color':'#fff','text-halo-width':2.2}})
    for(const mode of stationModes)for(const id of focusStationLayers(mode))this.map.moveLayer(id)
    for(const source of ['line-history','line-history-progress']){
      for(const status of ['planned','construction','operating','disused','unknown'])this.map.moveLayer(`${source}-${status}`)
    }
    for(const id of ['line-history-stations','line-history-station-names','line-history-head',...nationalLayers])this.map.moveLayer(id)
    this.orderBasemap()
    this.paintBasemap()
    this.setTrackViews(this.trackViews)
    this.refreshVisibility()
    this.applyFocusPaint()
    if(changingPack) this.fit(pack.bounds, pack.region === '全国' ? 6 : 11)
    else if(picked && this.map.getSource(picked.source)) this.map.setFeatureState(picked,{selected:true})
  }

  private addRailLayers() {
    const width = ['coalesce',['feature-state','width'],trackProperty(2)] as ExpressionSpecification
    for (const kind of ['rail','metro'] as const) {
      for (const [life,[,alpha,minzoom,dash]] of Object.entries(lifecycles)) {
        const variants=[`${kind}-${life}`]
        if(['active','unknown'].includes(life)){
          variants.push(`${kind}-service-${life}`)
          if(kind==='rail')variants.push(`rail-local-${life}`)
        }
        if(kind==='rail'&&['construction','proposed'].includes(life))variants.push(`rail-local-${life}`)
        for (const id of variants) this.map.addLayer({id,type:'line',source:'transport','source-layer':kind,minzoom,
          layout:{'line-cap':'round','line-join':'round'},paint:{
            'line-color':color(kind==='rail'?railPaint(this.trackViews.rail):trackProperty(1)),
            'line-width':['interpolate',['linear'],['zoom'],6,['*',.55,width],10,['*',.75,width],14,width,17,['*',1.15,width],20,['*',1.25,width]],
            'line-opacity':['coalesce',['feature-state','opacity'],alpha],
            ...(dash ? {'line-dasharray':[...dash]} : {}),
          }})
      }
    }
    stripes.forEach((id,index)=>this.map.addLayer({id,type:'line',source:'transport','source-layer':'metro',minzoom:9,
      filter:['all',['==',lifecycle,'active'],['!',auxiliaryTrack],['has',`service${index+1}`]],layout:{'line-cap':'round','line-join':'round'},
      paint:{'line-color':color(this.metroColor(`service${index+1}`,['metro_color','metro_secondary','metro_tertiary'][index])),
        'line-offset':['case',['>=',['to-number',['get','service_count']],3],[-3.5,0,3.5][index],
          ['==',['to-number',['get','service_count']],2],[-1.75,1.75,0][index],0],
        'line-width':['case',['>', ['to-number',['get','service_count']],1],2.6,3],
      }}))
  }

  private addSiteLayers() {
    const polygon = ['==',['geometry-type'],'Polygon'] as ExpressionSpecification
    const point = ['==',['geometry-type'],'Point'] as ExpressionSpecification
    const isStation = ['in',siteSymbol,['literal',[...nationalStationSymbols,...metroStationSymbols]]] as ExpressionSpecification
    const isNonRailStation = ['in',siteSymbol,['literal',Object.keys(nonRailStationNames)]] as ExpressionSpecification
    const isOtherPlace:ExpressionSpecification = ['all',['!',isStation],['!=',['get','station_duplicate'],1]]
    const operatingSite = ['in',['get','site_role'],['literal',['junction','marshalling','yard','depot']]] as ExpressionSpecification
    const relocated = ['case',['boolean',['feature-state','relocated'],false],0,1] as ExpressionSpecification
    const system:ExpressionSpecification = ['coalesce',['get','system'],'unclassified']
    for (const group of facilityGroups) for (const [key, style] of Object.entries(facilityStyles)) {
      const filter:ExpressionSpecification=['all',['==',system,group],['==',siteSymbol,key],['!',operatingSite]]
      this.map.addLayer({id:`area-${group}-${key}`,type:'fill',source:'transport','source-layer':'facilities',minzoom:style.zoom,
        filter:['all',filter,polygon],paint:{'fill-color':color(style.fill),'fill-opacity':style.opacity}})
      this.map.addLayer({id:`line-${group}-${key}`,type:'line',source:'transport','source-layer':'facilities',minzoom:style.zoom,
        filter:['all',filter,key==='station_area'?polygon:['in',['geometry-type'],['literal',['LineString','Polygon']]]],
        paint:{'line-color':color(style.outline),'line-width':key==='platform'?['case',polygon,1,4]:1,
          ...(key==='station_area'?{'line-dasharray':[4,3]}:{})}})
    }
    const siteAreas:[string,'points'|'facilities',ExpressionSpecification][]=[
      ['national-site','points',['all',polygon,['has','site_role'],['==',system,'national']]],
      ['local-site','points',['all',polygon,['has','site_role'],['==',system,'local']]],
      ['unclassified-site','points',['all',polygon,['has','site_role'],['==',system,'unclassified'],['!=',['get','site_role'],'metro']]],
      ['metro-site','points',['all',polygon,['==',['get','site_role'],'metro']]],
      ['operating-site','facilities',['all',polygon,operatingSite]],
    ]
    for (const [id,layer,filter] of siteAreas) {
      const base={source:'transport','source-layer':layer,minzoom:id==='operating-site'?12:13,filter}
      const tint=id==='metro-site'?'#238c81':id==='operating-site'?'#af763d':'#3d75a7'
      this.map.addLayer({...base,id:`${id}-fill`,type:'fill',paint:{'fill-color':color(tint),'fill-opacity':.18}})
      this.map.addLayer({...base,id:`${id}-outline`,type:'line',paint:{'line-color':color(tint),'line-width':1.3}})
    }
    for(const group of facilityGroups)this.map.addLayer({id:`${group}-facility-points`,type:'circle',source:'transport','source-layer':'facilities',minzoom:15,
      filter:['all',point,['==',system,group],['==',siteSymbol,'platform']],paint:{'circle-color':color(facilityStyles.platform.outline),'circle-radius':3,'circle-opacity':relocated}})
    this.map.addLayer({id:'poi-area',type:'fill',source:'transport','source-layer':'points',minzoom:11,
      filter:['all',polygon,isOtherPlace,['!',isNonRailStation]],paint:{'fill-color':color(colors.poi),'fill-opacity':.26}})
    this.map.addLayer({id:'poi',type:'circle',source:'transport','source-layer':'points',minzoom:12,
      filter:['all',point,isOtherPlace,['!',isNonRailStation]],paint:{'circle-color':color(colors.poi),'circle-radius':3.5,
        'circle-stroke-color':'#fff','circle-stroke-width':1,'circle-opacity':relocated,'circle-stroke-opacity':relocated}})
    for (const id of ['facility-symbols','operating-site-symbols','metro-entrances','signal-symbols','metro-device-symbols','local-device-symbols','unclassified-device-symbols']) {
      const scale = ['/', ['coalesce',['get','size_pct'],100], 100] as ExpressionSpecification
      const site = id==='operating-site-symbols'
      this.map.addLayer({id,type:'symbol',source:site?stationSource:'transport','source-layer':site?'operating_sites':'facilities',
        minzoom:id==='signal-symbols'?17:site?7:6,
        layout:{'icon-image':siteIcon,'icon-size':['interpolate',['linear'],['zoom'],6,['*',.55,scale],14,scale,18,['*',1.05,scale]],
          'icon-allow-overlap':site,'icon-padding':1},
        paint:{'icon-opacity':relocated}})
    }
    for (const [id,layer,field,minzoom, filter] of [
      ['poi-labels','points','label',13,isOtherPlace],
      ['facility-labels','facilities','label',11,['in',siteSymbol,['literal',['switch_detail','railway_crossing_detail']]]],
      ['operating-site-labels','operating_sites','label',7,['!=',['get','label'],'']],
    ] as const) {
      this.map.addLayer({id,type:'symbol',source:layer==='operating_sites'?stationSource:'transport','source-layer':layer,minzoom,
        filter:['all',filter as ExpressionSpecification,['has',field]],layout:{'text-field':['get',field],'text-font':['Microsoft YaHei UI'],
          'text-size':field==='label'?12:10,
          ...(field==='label'?{'text-variable-anchor':['top','bottom','right','left'],'text-radial-offset':.85,'text-padding':4}:{'text-anchor':'left','text-offset':[1,0]}),
          'symbol-sort-key':['coalesce',['get','rank'],4]},
        paint:{'text-color':'#193941','text-halo-color':'#eef0e7','text-halo-width':1.2,'text-opacity':relocated}})
    }
  }

  private addStationLayers() {
    for (const mode of stationModes) for (const moved of [false,true]) {
      const prefix = moved ? `${mode}-edited` : mode
      const source = moved ? {source:editId} : {source:stationSource,'source-layer':'stations'}
      const matchMode:ExpressionSpecification = ['==',['get','mode'],mode]
      const tint = stationColors[mode]
      const relocated:number|ExpressionSpecification = moved ? 1 :
        ['case',['boolean',['feature-state','relocated'],false],0,1]
      this.map.addLayer({id:`${prefix}-stations`,...source,type:'circle',minzoom:mode==='rail'?7:9,filter:matchMode,
        paint:{'circle-radius':mode==='rail'?['interpolate',['linear'],['zoom'],7,4,11,5.5,17,4]:4,'circle-color':'#fff','circle-stroke-width':1.8,
          'circle-stroke-color':moved?color(['coalesce',['get','color'],tint]):color(tint),
          'circle-opacity':relocated,'circle-stroke-opacity':relocated}})
      this.map.addLayer({id:`${prefix}-station-names`,...source,type:'symbol',minzoom:mode==='rail'?7:9,filter:matchMode,
        layout:{'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':12,
          'text-variable-anchor':['top','bottom','right','left'],'text-radial-offset':1,'text-padding':4,
          'symbol-sort-key':['coalesce',['get','rank'],4]},
        paint:{'text-color':'#193a51','text-halo-color':'#f9fcfc','text-halo-width':1.25,'text-opacity':relocated}})
    }
    for (const mode of stationModes) {
      const [marks,names]=focusStationLayers(mode)
      const filter:ExpressionSpecification=['==',['get','mode'],mode]
      this.map.addLayer({id:marks,source:focusStationSource,type:'circle',filter,paint:{
        'circle-radius':['interpolate',['linear'],['zoom'],4,3,9,5,14,['case',['boolean',['get','interchange'],false],7,5.5]],
        'circle-color':'#fff','circle-stroke-width':2.4,'circle-stroke-color':selection,
      }})
      this.map.addLayer({id:names,source:focusStationSource,type:'symbol',filter:['all',filter,['!=',['get','label'],'']],
        layout:{'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':12,
          'text-variable-anchor':['top','bottom','right','left'],'text-radial-offset':1,'text-padding':4,'text-ignore-placement':false},
        paint:{'text-color':'#005aaf','text-halo-color':'#fff','text-halo-width':2.15}})
    }
    for (const [id,field,minzoom] of [['business-badges','business',15],['technical-badges','technical',13]] as const) {
      this.map.addLayer({id,type:'symbol',source:stationSource,'source-layer':'stations',minzoom,
        filter:['has',field],layout:{'text-field':['get',field],'text-font':['Microsoft YaHei UI'],
          'text-size':10,'text-anchor':'left','text-offset':[1,0]},
        paint:{'text-color':'#193a51','text-halo-color':'#f9fcfc','text-halo-width':1.2,
          'text-opacity':['case',['boolean',['feature-state','relocated'],false],0,1]}})
    }
  }

  private setZoomFilters(force = false) {
    const zoom = Math.floor(this.map.getZoom())
    if ((!force && zoom === this.filterZoom) || !this.map.getLayer('rail-active')) return
    this.filterZoom = zoom
    for (const kind of ['rail','metro'] as const) for (const life of Object.keys(lifecycles)) {
      const filters: ExpressionSpecification = ['all',['==',lifecycle,life],['<=',trackProperty(3),zoom]]
      if(kind==='rail'&&['active','unknown','construction','proposed'].includes(life)) {
        this.map.setFilter(`rail-local-${life}`,['all',filters,['==',['get','system'],'local']])
        filters.push(['!=',['get','system'],'local'])
      }
      if(['active','unknown'].includes(life)){
        this.map.setFilter(`${kind}-service-${life}`,['all',filters,auxiliaryTrack])
        filters.push(['!',auxiliaryTrack])
      }
      if (kind==='metro' && life==='active' && this.trackViews.metro==='lines' && zoom>=9) filters.push(['!', ['has','service1']])
      this.map.setFilter(`${kind}-${life}`,filters)
    }
    const keys = Object.entries(sites).filter(([,site])=>site[1]<=zoom).map(([key])=>key)
    const railKeys=nationalStationSymbols
    const metroKeys=metroStationSymbols
    const moved=this.visualState.flatMap(item=>item.station&&item.value.point?[item.station.render_id]:[])
    for (const mode of stationModes) {
      const filter:ExpressionSpecification = ['all',['==',['get','mode'],mode],['<=',['get','min_z'],zoom]]
      if(moved.length)filter.push(['!',['in',['get','rid'],['literal',moved]]])
      const hidden=this.focusedStations.filter(item=>item.mode===mode&&hasStationNames(mode,this.visibility)).map(item=>item.render_id)
      const edited:ExpressionSpecification=['==',['get','mode'],mode]
      if(hidden.length){
        const exclude:ExpressionSpecification=['!',['in',['get','rid'],['literal',hidden]]]
        filter.push(exclude)
        this.map.setFilter(`${mode}-edited-stations`,['all',edited,exclude])
        this.map.setFilter(`${mode}-edited-station-names`,['all',edited,exclude])
      }else{
        this.map.setFilter(`${mode}-edited-stations`,edited)
        this.map.setFilter(`${mode}-edited-station-names`,edited)
      }
      this.map.setFilter(`${mode}-stations`,filter)
      const labels:ExpressionSpecification = ['all',filter]
      if (mode==='metro' && this.visibility.railStationNames) {
        const adjusted=this.visualState.flatMap(item=>item.station&&(item.value.name||item.value.point)?[item.station.render_id]:[])
        const preferred:ExpressionSpecification = ['any',['!',['has','rail_peer']],['>',['get','rail_peer_z'],zoom]]
        if(adjusted.length)preferred.push(['in',['get','rid'],['literal',adjusted]],['in',['get','rail_peer'],['literal',adjusted]])
        labels.push(['any',preferred,this.stationFocus()])
      }
      this.map.setFilter(`${mode}-station-names`,labels)
    }
    const detailKeys=keys.filter(key=>!['signal_detail','subway_entrance',...railKeys,...metroKeys].includes(key))
    const system:ExpressionSpecification=['coalesce',['get','system'],'unclassified']
    const isDevice:ExpressionSpecification=['all',['==',['geometry-type'],'Point'],['!', ['has','site_role']],['in',siteSymbol,['literal',detailKeys]]]
    this.map.setFilter('facility-symbols',['all',isDevice,['==',system,'national']])
    this.map.setFilter('facility-labels',['all',['!', ['has','site_role']],['in',siteSymbol,['literal',detailKeys]],['==',system,'national'],['has','label']])
    this.map.setFilter('metro-entrances',['all',['==',['geometry-type'],'Point'],['==',siteSymbol,'subway_entrance']])
    this.map.setFilter('signal-symbols',['all',['==',siteSymbol,'signal_detail'],['==',system,'national']])
    for(const [id,group] of [['metro-device-symbols','urban'],['local-device-symbols','local'],['unclassified-device-symbols','unclassified']] as const){
      const filter:ExpressionSpecification=zoom>=17?['any',isDevice,['all',['==',['geometry-type'],'Point'],['==',siteSymbol,'signal_detail']]]:isDevice
      this.map.setFilter(id,['all',['==',system,group],filter])
    }
  }

  private addBusinessLabels(){
    const phase:ExpressionSpecification=['coalesce',['get','life'],['case',['==',['get','construction'],1],'construction','active']]
    for(const [id,layer,minzoom,state] of [['rail-line-names','rail_names',8,'active'],['metro-line-names','metro_names',10,'active'],
      [constructionNames[0],'rail_names',8,'construction'],[constructionNames[1],'metro_names',10,'construction'],
      [plannedNames[0],'rail_names',9,'proposed'],[plannedNames[1],'metro_names',10,'proposed'],
      [constructionNames[2],'road_names',10,'construction'],[plannedNames[2],'road_names',10,'proposed'],['road-names','road_names',10,'active']] as const){
      this.map.addLayer({id,type:'symbol',source:'transport','source-layer':layer,minzoom,
        filter:['==',phase,state],
        layout:{'symbol-placement':'line-center','text-field':businessLabel,'text-font':['Microsoft YaHei UI'],
          'text-size':id==='rail-line-names'?12:11,'text-max-angle':35,'text-padding':11,'text-offset':[0,-.4],
          'text-keep-upright':true,'symbol-sort-key':['coalesce',['get','rank'],3]},
        paint:{'text-color':state==='construction'?'#805425':state==='proposed'?'#654c85':'#263e53','text-halo-color':'#f9fcfc','text-halo-width':1.75}})
    }
  }

  private stationFocus():ExpressionSpecification {
    const filters:ExpressionSpecification[] = this.focusLines.map(id=>
      ['>=',['index-of',`,${id},`,['coalesce',['get','line_rids'],'']],0])
    if(this.workspaceFocusStations.length)filters.push(['in',['get','rid'],['literal',this.workspaceFocusStations]])
    return ['any',false,...filters]
  }

  setFocusLine(renderIds:number[]=[],workspaceStations:number[]=[],stations:FocusStation[]=[]){
    this.focusLines=renderIds
    this.workspaceFocusStations=workspaceStations
    this.focusedStations=stations
    this.updateFocusedStations()
    const belongs=this.stationFocus()
    const rank:ExpressionSpecification=['coalesce',['get','rank'],4]
    for(const id of [...lineLabels,'road-names',...stationLabels]){
      if(!this.map.getLayer(id))continue
      const isStation=stationLabels.includes(id)
      const associated:ExpressionSpecification=isStation?belongs:['in',['get','rid'],['literal',renderIds]]
      this.map.setLayoutProperty(id,'symbol-sort-key',['case',associated,-1,rank])
      if(isStation){
        this.map.setPaintProperty(id,'text-color',this.stationTextColor())
        this.map.setPaintProperty(id,'text-halo-width',['case',belongs,2.15,1.25])
      }
    }
    for(const mode of stationModes)for(const prefix of [mode,`${mode}-edited`]){
      const id=`${prefix}-stations`
      if(!this.map.getLayer(id))continue
      this.map.setPaintProperty(id,'circle-color',['case',belongs,'#3178c6','#fff'])
      this.map.setPaintProperty(id,'circle-stroke-color',['case',belongs,'#fff',color(['coalesce',['get','color'],stationColors[mode]])])
    }
    this.setZoomFilters(true)
    this.applyFocusPaint()
  }

  setTrackViews(views: TrackViews) {
    this.trackViews = views
    this.updateRailwayColors()
    this.setZoomFilters(true)
    this.refreshVisibility()
  }

  private updateBasePreview() {
    if(this.contextMaxZoom===undefined||this.contextMaxZoom===22)return
    const zoom=this.map.getZoom()
    const pending=zoom>=detailBaseZoom&&zoom<regionalPreviewLimit&&!this.map.isSourceLoaded('transport')
    const maxZoom=pending?regionalPreviewLimit:detailBaseZoom
    if(this.contextMaxZoom===maxZoom)return
    this.contextMaxZoom=maxZoom
    // Preserve the geographic reference while exact tiles for the regional view arrive.
    for(const id of contextIds)this.map.setLayerZoomRange(id,3,maxZoom)
  }

  private addBaseLayers(source:'transport'|'context',min:number,maxzoom=22) {
    const context=source==='context'
    const layerId=(id:string)=>context?`context-${id}`:id
    const polygon=['==',['geometry-type'],'Polygon'] as ExpressionSpecification
    const linear=['==',['geometry-type'],'LineString'] as ExpressionSpecification
    for (const [id,layer] of [['base-green','base_green'],['base-water','base_water'],['base-buildings','base_building']] as const) {
      if(context&&id==='base-buildings')continue
      this.map.addLayer({id:layerId(id),type:'fill',source,'source-layer':layer,minzoom:min,maxzoom,filter:polygon,paint:{'fill-color':'#d5ded6'}})
    }
    for (const [id,layer] of [['base-water-line','base_water'],['base-road','base_road'],['base-admin','base_admin']] as const)
      this.map.addLayer({id:layerId(id),type:'line',source,'source-layer':layer,minzoom:min,maxzoom,...(id==='base-admin'?{}:{filter:linear}),
        paint:{'line-color':'#d5ded6','line-width':['interpolate',['linear'],['zoom'],5,0.55,9,0.9,18,2.1]}})
    const major=['in',['get','class'],['literal',['city','county','province','state','borough','district']]] as ExpressionSpecification
    const name=['all',['has','label'],['!=',['get','label'],'']] as ExpressionSpecification
    for(const [id,minzoom,test] of [['place-labels',context?3:5,['all',major,['!=',['get','class'],'city']]],['minor-places',11,['!',major]]] as const){
      if(context&&id==='minor-places')continue
      this.map.addLayer({id:layerId(id),type:'symbol',source,'source-layer':'base_place',minzoom:Math.max(min,minzoom),maxzoom,
        filter:['all',name,test as ExpressionSpecification],layout:{
          'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],
          'symbol-sort-key':['match',['get','class'],'city',0,'province',1,'county',2,4],
          'text-size':id==='place-labels'?['match',['get','class'],'city',16,'province',14,12]:10},
        paint:{'text-color':'#586d7e','text-halo-width':1.15}})
    }
    this.map.addLayer({id:layerId('city-core'),type:'symbol',source,'source-layer':'base_place',minzoom:Math.max(min,context?3:5),maxzoom,
      filter:['all',name,['==',['get','class'],'city']],layout:{
        'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':16,
        'text-variable-anchor':['top','bottom','right','left'],'text-radial-offset':.6,'text-padding':4},
      paint:{'text-color':'#586d7e','text-halo-width':1.25}})
    if(!context) this.map.addLayer({id:'local-road-names',type:'symbol',source,'source-layer':'base_road',minzoom:12,filter:name,
      layout:{'symbol-placement':'line','symbol-spacing':315,'text-field':['get','label'],'text-font':['Microsoft YaHei UI'],'text-size':10},
      paint:{'text-color':'#657482','text-halo-width':1}})
  }

  async setBasemap(theme:MapTheme,overlay:ImageryOverlay,retry=false,variant='') {
    const changed=theme!==this.theme
    this.theme=theme
    this.imageryOverlay=overlay
    if(changed||retry){this.basemapFailed=false;this.thematicError=false}
    await this.ready
    if(theme!==this.theme)return
    const thematic=themeInfo(theme)
    if(!thematic)this.thematicMap.clear()
    if(this.loadedProvider!==theme||retry){
      if(this.map.getLayer(basemapLayer))this.map.removeLayer(basemapLayer)
      if(this.map.getSource(basemapSource))this.map.removeSource(basemapSource)
      this.loadedProvider=undefined
      const provider=providers[theme]
      if(provider){
        const source={tiles:[provider.template],tileSize:256,maxzoom:provider.maxzoom,attribution:provider.credit}
        if(provider.type==='raster-dem'){
          this.map.addSource(basemapSource,{...source,type:'raster-dem',encoding:'terrarium'})
          this.map.addLayer({id:basemapLayer,type:'hillshade',source:basemapSource,paint:{
            'hillshade-exaggeration':.43,'hillshade-shadow-color':'#443925',
            'hillshade-highlight-color':'#fff6de','hillshade-accent-color':'#575038',
          }})
        }else{
          this.map.addSource(basemapSource,{...source,type:'raster'})
          this.map.addLayer({id:basemapLayer,type:'raster',source:basemapSource,paint:{'raster-opacity':1,'raster-fade-duration':175}})
        }
        this.loadedProvider=theme
      }
    }
    this.orderBasemap()
    this.paintBasemap()
    if(thematic){
      const options=await this.thematicMap.set(theme as ThematicTheme,variant,retry)
      if(theme===this.theme)this.orderBasemap()
      return options
    }
  }

  setThematicOpacity(value:number){this.thematicMap.setOpacity(value)}

  basemapCredit() {
    if(themeInfo(this.theme))return themeInfo(this.theme)?.source
    if(this.basemapFailed||!this.loadedProvider)return
    return providers[this.loadedProvider]?.credit
  }

  allowsLayer(group:LayerGroup) {
    return permitsGroup(this.theme,this.imageryOverlay,group)
  }

  private orderBasemap() {
    const thematicBefore=this.map.getStyle().layers.find(layer=>layer.id==='road-construction'||layer.id==='road')?.id
    this.thematicMap.place(thematicBefore)
    if(!this.map.getLayer(basemapLayer))return
    const before=this.map.getStyle().layers.find(layer=>
      layer.id!=='background'&&layer.id!==basemapLayer&&!baseLayers.includes(layer.id))?.id
    if(!this.map.getLayer('road')){
      this.map.moveLayer(basemapLayer,before)
      return
    }
    this.map.moveLayer(basemapLayer,before)
    for(const group of ['waterLines','referenceRoads','buildings','boundaries','cities','villages','localNames'] as const){
      for(const id of layerIds[group]){
        if(this.map.getLayer(id))this.map.moveLayer(id,before)
      }
    }
  }

  private basemapPalette() {
    if(themeInfo(this.theme))return this.theme==='nightLights'?palettes.imagery:palettes.light
    if(this.theme==='sentinel'||this.theme==='blueMarble')return this.basemapFailed?palettes.light:palettes.imagery
    return palettes[this.theme as keyof typeof palettes]
  }

  private stationTextColor():ExpressionSpecification {
    const palette=this.basemapPalette()
    return ['case',this.stationFocus(),palette===palettes.imagery||this.theme==='dark'||this.theme==='blueprint'?'#98d6ff':'#005aaf',palette.label]
  }

  private paintBasemap() {
    const imagery=isImagery(this.theme)&&!this.basemapFailed
    const night=this.theme==='dark'||this.theme==='blueprint'
    const palette=this.basemapPalette()
    const paint:[string,string,string|number|ExpressionSpecification][] = [
      ['background','background-color',palette.water],['land','fill-color',palette.land],
      ['land','fill-outline-color',palette.land],['base-green','fill-color',palette.green],
      ['base-water','fill-color',palette.water],['base-water-line','line-color',palette.water],
      ['base-buildings','fill-color',palette.built],['base-buildings','fill-opacity',imagery?.12:1],
      ['base-admin','line-color',palette.admin],['base-admin','line-opacity',imagery?.52:.72],
      ['base-road','line-color',palette.road],['base-road','line-opacity',imagery?.45:night?.64:.77],
    ]
    for(const id of labelLayers){
      paint.push([id,'text-color',stationLabels.includes(id)?this.stationTextColor():palette.label],
        [id,'text-halo-color',palette.halo])
    }
    for(const mode of stationModes){
      const id=focusStationLayers(mode)[1]
      paint.push([id,'text-color',imagery||night?'#a8dcff':'#005aaf'],[id,'text-halo-color',palette.halo])
    }
    for(const [id,key,value] of paint)for(const target of [id,`context-${id}`]) {
      if(this.map.getLayer(target)) this.map.setPaintProperty(target,key,value)
    }
    this.refreshVisibility()
  }

  setUrbanPalette(value?:UrbanPalette){
    this.urbanPalette=value
    this.updateRailwayColors()
  }

  private metroColor(service: string, osmColor: string): ExpressionSpecification {
    const entries=[...(this.urbanPalette?.byService??[])]
    const match=(colors:[string,string][],otherwise:ExpressionSpecification):ExpressionSpecification=>{
      const grouped=new Map<string,string[]>()
      for(const [id,color] of colors){
        const group=grouped.get(color)
        if(group)group.push(id)
        else grouped.set(color,[id])
      }
      const [first,...rest]=[...grouped.entries()]
      return first?['match',['coalesce',['get',service],''],first[1],first[0],
        ...rest.flatMap(([color,ids])=>[ids,color]),otherwise]:otherwise
    }
    const fallback=match(entries.flatMap(([id,paint])=>paint.origin==='reference'?[[id,paint.color]]:[]),trackProperty(1))
    const source=['coalesce',['get',osmColor],fallback] as ExpressionSpecification
    const fromMap=match(entries.flatMap(([id,paint])=>paint.origin==='snapshot'?[[id,paint.color]]:[]),source)
    return match(this.visualState.flatMap(item=>item.kind==='line'&&item.value.color?[[item.id,item.value.color]]:[]),fromMap)
  }

  setTrains(trains: MapTrain[], selectedId?:string) {
    this.latestTrains={trains,selected:selectedId}
    const source=this.map.getSource('trains') as GeoJSONSource | undefined
    source?.setData({type:'FeatureCollection',features:trains.map(train=>({
      type:'Feature',id:train.id,geometry:{type:'Point',coordinates:train.point},
      properties:{run:train.id,label:train.label,color:trainColor(train.label),selected:train.id===selectedId,kind:train.kind,bearing:train.bearing??0,
        dimmed:!!this.operationLevel&&!this.operationRuns.has(train.id)&&train.id!=='draft-preview'},
    }))})
  }

  setOperationFocus(level:FocusLevel|undefined,geometry:Geometry|null,runs:string[],appearance?:FocusAppearance,mapLine=false) {
    const ids=level?appearance?.lineIds??[]:[]
    const changed=level!==this.operationLevel || ids.join('/')!==this.focusedLines.join('/')
    const visibilityChanged=this.mapLineFocus!==mapLine
    this.mapLineFocus=mapLine
    this.operationLevel=level
    this.focusedLines=ids
    this.operationRuns=new Set(runs)
    const source=this.map.getSource('operation-focus') as GeoJSONSource|undefined
    source?.setData({type:'FeatureCollection',features:level&&geometry?[{type:'Feature',geometry,properties:{tint:appearance?.tint??null}}]:[]})
    if(changed)this.applyFocusPaint()
    if(visibilityChanged)this.refreshVisibility()
    this.setTrains(this.latestTrains.trains,this.latestTrains.selected)
  }

  private focusedMetroService(index:number):ExpressionSpecification {
    return ['in',['get',`service${index+1}`],['literal',this.focusedLines]]
  }

  private updateRailwayColors() {
    const muted='#707976'
    for (const id of railwayLayers) {
      if(!this.map.getLayer(id))continue
      const normal=color(id.startsWith('rail-')?railPaint(this.trackViews.rail):trackProperty(1))
      this.map.setPaintProperty(id,'line-color',this.operationLevel?muted:normal)
    }
    stripes.forEach((id,index)=>{
      if(!this.map.getLayer(id))return
      const normal=color(this.metroColor(`service${index+1}`,['metro_color','metro_secondary','metro_tertiary'][index]))
      this.map.setPaintProperty(id,'line-color',this.operationLevel
        ? ['case',this.focusedMetroService(index),normal,muted] : normal)
    })
  }

  private applyFocusPaint() {
    const factor=this.operationLevel?{line:.46,corridor:.34,run:.25,train:.18}[this.operationLevel]:1
    const opacity={line:['line-opacity'],fill:['fill-opacity'],circle:['circle-opacity','circle-stroke-opacity'],
      symbol:['text-opacity','icon-opacity']} as const
    this.updateRailwayColors()
    if(this.map.getLayer(corridorInventory)) {
      this.map.setPaintProperty(corridorInventory,'line-opacity',factor===1?.86:.18)
      this.map.setPaintProperty(corridorInventory,'line-color',factor===1
        ? ['match',['get','mode'],'metro',corridorColors.metro,corridorColors.rail] : '#707976')
    }
    for(const layer of this.map.getStyle()?.layers??[]) {
      if(!('source' in layer)||!['transport','context',stationSource,editId].includes(layer.source))continue
      if(!(layer.type in opacity))continue
      let original=this.unmutedPaint.get(layer.id)
      if(!original) {
        if(factor===1)continue
        original={}
        for(const key of opacity[layer.type as keyof typeof opacity]){
          const value=this.map.getPaintProperty(layer.id,key)
          original[key]=value==null?1:value as number|ExpressionSpecification
        }
        this.unmutedPaint.set(layer.id,original)
      }
      const stripe=stripes.indexOf(layer.id)
      for(const [key,value] of Object.entries(original)){
        const scale:ExpressionSpecification|number=stripe>=0?['case',this.focusedMetroService(stripe),1,factor]
          :this.focusLines.length&&siteSymbols.includes(layer.id)?['case',this.stationFocus(),1,factor]:factor
        this.map.setPaintProperty(layer.id,key,factor===1?value:['*',value,scale])
      }
    }
    if(factor===1)this.unmutedPaint.clear()
  }

  private historyBase?:FeatureCollection|null
  private historyProgress?:FeatureCollection
  setHistory(features:FeatureCollection|null,progress?:FeatureCollection) {
    const changed=this.history!==!!features
    this.history=!!features
    if(this.historyBase!==features){
      const source=this.map.getSource('line-history') as GeoJSONSource|undefined
      source?.setData(features??{...empty,features:[]})
      if(source)this.historyBase=features
    }
    if(this.historyProgress!==progress){
      const source=this.map.getSource('line-history-progress') as GeoJSONSource|undefined
      source?.setData(progress??{...empty,features:[]})
      if(source)this.historyProgress=progress
    }
    if(changed)this.refreshVisibility()
  }

  onNationalViewport(listener:()=>void){
    this.map.on('moveend',listener)
    return ()=>{this.map.off('moveend',listener)}
  }

  setNationalTrains(points:{id:string;label:string;point:[number,number];origin_operating_date?:string}[],selected?:string){
    const source=this.map.getSource('national-trains') as GeoJSONSource|undefined
    source?.setData({type:'FeatureCollection',features:points.map(train=>({
      type:'Feature',geometry:{type:'Point',coordinates:train.point},
      properties:{run:'national:'+train.id,originOperatingDate:train.origin_operating_date??'',label:train.label,color:trainColor(train.label),selected:train.id===selected,
        muted:!!selected&&train.id!==selected},
    }))})
  }

  setNationalRoute(geometry:Geometry|null,code='',stops:{point:[number,number];name:string}[]=[]){
    const source=this.map.getSource('national-route') as GeoJSONSource|undefined
    const color=trainColor(code)
    source?.setData({type:'FeatureCollection',features:[
      ...(geometry?[{type:'Feature' as const,geometry,properties:{color}}]:[]),
      ...stops.map(({point,name},i)=>({type:'Feature' as const,geometry:{type:'Point' as const,coordinates:point},
        properties:{color,name,terminal:i===0||i===stops.length-1}})),
    ]})
  }

  setNetworkStatus(value?:MapController['networkStatus']){
    if(this.networkStatus===value)return
    this.networkStatus=value
    this.refreshVisibility()
  }

  setTrainPath(geometry: Geometry | null,tint?:string) {
    const source=this.map.getSource('train-path') as GeoJSONSource | undefined
    source?.setData({type:'FeatureCollection',features:geometry?[{type:'Feature',geometry,properties:{tint:tint??null}}]:[]})
  }

  focusTrain(point:[number,number], follow:boolean) {
    this.following=follow
    if(follow&&this.map.project(point).dist(this.map.project(this.map.getCenter()))<0.5)return
    this.map.easeTo({center:point,zoom:follow?this.map.getZoom():Math.max(this.map.getZoom(),11),
      duration:follow?210:500,...(follow?{easeId:'train-follow'}:{})})
  }

  stopFollowing(){
    if(this.following)this.map.stop()
    this.following=false
  }

  fit(bounds: Bounds, maxZoom = 15) {
    const [west, south, east, north] = bounds
    this.map.fitBounds([[west, south], [east, north]], { padding: 65, maxZoom, duration: 440 })
  }

  view() {
    const bounds = this.map.getBounds()
    return {
      center: this.map.getCenter(),
      zoom: this.map.getZoom(),
      bounds: [Math.max(-180, bounds.getWest()), Math.max(-90, bounds.getSouth()),
        Math.min(180, bounds.getEast()), Math.min(90, bounds.getNorth())] as Bounds,
    }
  }

  setLayers(visibility: Visibility) {
    this.visibility=visibility
    this.setZoomFilters(true)
    this.refreshVisibility()
    this.updateEdits()
  }

  private refreshVisibility() {
    if(!this.visibility.corridor)this.corridorPopup?.remove()
    if (this.map.getLayer('metro-stations')) {
      this.map.setPaintProperty('metro-stations','circle-radius',this.visibility.interchanges
        ? ['case',['==',['get','interchange'],1],6,4] : 4)
    }
    for (const [group, ids] of Object.entries(layerIds) as [LayerGroup,string[]][]) for (const id of ids) {
      if (!this.map.getLayer(id)) continue
      let visible = this.visibility[group]
      if(group==='buildings'&&this.theme==='buildings')visible=true
      if(this.networkStatus){
        if(['rail','metro','railNames','metroNames','station','railStationNames','metroStations','metroStationNames'].includes(group)){
          visible=this.networkStatus==='all'||this.networkStatus==='operating'
        }
        if(['railConstruction','metroConstruction','localConstruction'].includes(group))visible=this.networkStatus==='all'||this.networkStatus==='construction'
        if(['railPlanned','metroPlanned','localPlanned'].includes(group))visible=this.networkStatus==='all'||this.networkStatus==='planned'
      }
      if(id==='operation-focus'&&this.mapLineFocus)visible=true
      if(this.history&&(!baseLayers.includes(id)&&![...nationalLayers,'poi-labels','poi','poi-area'].includes(id)))visible=false
      visible &&= this.allowsLayer(group)
      if(group==='geography'&&id!=='land'&&isImagery(this.theme)&&!this.basemapFailed&&this.imageryOverlay!=='hybrid')visible=false
      if (/-abandoned$|-razed$/.test(id)) visible &&= this.visibility.relics
      if (stripes.includes(id)) visible &&= this.trackViews.metro==='lines'
      if (id.endsWith('-badges')) visible &&= this.trackViews.rail==='technical'
      const value=visible?'visible':'none'
      if ((this.map.getLayoutProperty(id,'visibility')??'visible')!==value) this.map.setLayoutProperty(id,'visibility',value)
    }
  }

  private selectFeature(feature?: MapGeoJSONFeature) {
    this.clearSelection()
    if (typeof feature?.id !== 'number') return
    this.selected = { source: feature.source, sourceLayer: feature.sourceLayer ?? undefined, id: feature.id }
    this.map.setFeatureState(this.selected, { selected: true })
  }

  selectSummary(item: Summary) {
    this.clearSelection()
    if (item.kind !== 'line' && this.map.getSource('transport')) {
      const visual = this.visualState.find(value=>value.render_id===item.render_id)
      const id = visual?.station?.render_id ?? item.render_id
      this.selected = visual?.value.point
        ? { source: editId, id }
        : item.kind==='station'
          ? { source:stationSource,sourceLayer:'stations',id }
          : { source:'transport',sourceLayer:vectorSources[item.kind],id }
      this.map.setFeatureState(this.selected, { selected: true })
    }
  }

  setVisuals(visuals: Visual[]) {
    if (!this.map.getSource('transport')) return
    const target = (visual: Visual) => ({ source: 'transport', sourceLayer: vectorSources[visual.kind as SelectableKind], id: visual.render_id })
    const marker = (id:number) => ({source:stationSource,sourceLayer:'stations',id})
    const operatingSite = (id:number) => ({source:stationSource,sourceLayer:'operating_sites',id})
    for (const old of this.visualState.filter(visual=>visual.kind!=='line')) {
      this.map.removeFeatureState(target(old), 'color')
      this.map.removeFeatureState(target(old), 'relocated')
      this.map.removeFeatureState(target(old), 'width')
      this.map.removeFeatureState(target(old), 'opacity')
      if(old.kind==='station'||old.kind==='facility')this.map.removeFeatureState(operatingSite(old.render_id),'relocated')
      if(old.station) {
        this.map.removeFeatureState(marker(old.station.render_id),'color')
        this.map.removeFeatureState(marker(old.station.render_id),'relocated')
      }
    }
    const stationVisuals = new Map<number,Visual>()
    for(const visual of visuals) {
      const id=visual.station?.render_id
      if(id!=null&&(!stationVisuals.has(id)||id===visual.render_id))stationVisuals.set(id,visual)
    }
    this.visualState = [...visuals.filter(visual=>!visual.station),...stationVisuals.values()]
    for (const visual of this.visualState.filter(visual=>visual.kind!=='line')) {
      const { color, point, width, opacity } = visual.value
      this.map.setFeatureState(target(visual), { ...(color && { color }), ...(point && { relocated: true }),
        ...(width!=null&&{width}),...(opacity!=null&&{opacity}) })
      if(point&&(visual.kind==='station'||visual.kind==='facility'))this.map.setFeatureState(operatingSite(visual.render_id),{relocated:true})
      if(visual.station)this.map.setFeatureState(marker(visual.station.render_id), {color:color||null,relocated:!!point})
    }
    this.updateRailwayColors()
    const names=this.visualState.filter(item=>item.value.name)
    for(const id of [...lineLabels,'road-names','rail-station-names','metro-station-names','facility-labels','operating-site-labels','poi-labels']){
      if(!this.map.getLayer(id))continue
      const fallback:ExpressionSpecification=lineLabels.includes(id)||id==='road-names'?businessLabel:['get','label']
      const stationLabel=id==='rail-station-names'||id==='metro-station-names'
      const applicable=names.filter(item=>!!item.station===stationLabel)
      this.map.setLayoutProperty(id,'text-field',applicable.length?['match',['get','rid'],...applicable.flatMap(item=>[item.station?.render_id??item.render_id,item.value.name]),fallback]:fallback)
    }
    this.setZoomFilters(true)
    this.updateEdits()
    this.updateFocusedStations()
  }

  private updateFocusedStations() {
    const source=this.map.getSource(focusStationSource) as GeoJSONSource|undefined
    const adjusted=new Map(this.visualState.flatMap(item=>item.station?[[item.station.render_id,item.value] as const]:[]))
    const features=this.focusedStations.map((station):Feature<Point>=>{
      const edit=adjusted.get(station.render_id)
      return {type:'Feature',geometry:{type:'Point',coordinates:edit?.point??station.point},
        properties:{rid:station.render_id,mode:station.mode,label:edit?.name||station.name,interchange:station.interchange}}
    })
    source?.setData({type:'FeatureCollection',features})
  }

  private updateEdits() {
    const source = this.map.getSource(editId) as GeoJSONSource | undefined
    if (!source) return
    const features = this.visualState.flatMap(({ render_id, kind, value, station }): Feature<Point>[] => {
      if (!value.point || kind === 'line') return []
      const layer = kind === 'poi' ? 'roadSites' : kind
      if (!station && !this.visibility[layer]) return []
      return [{ type: 'Feature', geometry: { type: 'Point', coordinates: value.point },
        properties: station
          ? {rid:station.render_id, mode:station.mode,label:value.name||station.name,line_rids:`,${station.line_rids?.join(',')??''},`,...(value.color&&{color:value.color})}
          : {rid:render_id,color:value.color||colors[kind]} }]
    })
    source.setData({ type: 'FeatureCollection', features })
  }

  clearSelection() {
    if (this.selected && this.map.getSource(this.selected.source)) this.map.removeFeatureState(this.selected, 'selected')
    this.selected = undefined
    this.setFocusLine()
    this.setExact(null)
  }

  setExact(geometry: Geometry | null) {
    const source = this.map.getSource('exact') as GeoJSONSource | undefined
    source?.setData({ type: 'FeatureCollection', features: geometry ? [{ type: 'Feature', properties: {}, geometry }] : [] })
  }

  setSeamPreview(features:FeatureCollection|null){
    const source=this.map.getSource('seam-preview') as GeoJSONSource|undefined
    source?.setData(features??{type:'FeatureCollection',features:[]})
  }

  setCorridorPath(geometry:Geometry|null){
    const source=this.map.getSource('corridor-path') as GeoJSONSource|undefined
    source?.setData({type:'FeatureCollection',features:geometry?[{type:'Feature',properties:{},geometry}]:[]})
    if(geometry?.type!=='GeometryCollection')return
    const bounds:Bounds=[180,90,-180,-90]
    for(const segment of geometry.geometries){
      if(segment.type!=='LineString')continue
      for(const [x,y] of segment.coordinates){
        bounds[0]=Math.min(bounds[0],x);bounds[1]=Math.min(bounds[1],y)
        bounds[2]=Math.max(bounds[2],x);bounds[3]=Math.max(bounds[3],y)
      }
    }
    if(bounds[0]<=bounds[2])this.fit(bounds,15)
  }

  setCorridorInventory(inventory:CorridorMap|null) {
    const source=this.map.getSource(corridorInventory) as GeoJSONSource|undefined
    source?.setData(inventory??{type:'FeatureCollection',features:[]})
  }

  destroy() {
    this.generation++
    this.thematicMap.clear()
    this.map.remove()
  }
}
