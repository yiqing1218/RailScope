import type { LayerGroup } from './layers'
import {themeInfo,type ThematicTheme} from './thematic-basemaps'

export const basemaps = {
  river: { name:'水系留白', detail:'仅保留水域、区界与交通图层，弱化城市背景。', group:'offline' },
  blueprint: { name:'蓝晒配线', detail:'靛蓝地面配青色河道、街道与白色地名。', group:'offline' },
  paper: { name:'暖白街区', detail:'米色街区与灰绿色公园，适合浅色印刷。', group:'offline' },
  light: { name:'浅灰制图', detail:'近白地面、低对比街道，适合常规浏览和制图。', group:'offline' },
  color: { name:'彩色地理图', detail:'蓝色水域、绿色植被和清晰区界，适合区域概览。', group:'offline' },
  dark: { name:'深色夜览', detail:'深蓝底色与低亮度地理参考，适合持续查看线路。', group:'offline' },
  transport: { name:'纯交通图', detail:'素白底面，保留已选交通图层，适合线路示意。', group:'offline' },
  relief: { name:'地形晕渲', detail:'Mapzen 高程阴影，适合查看山脊、山谷和线路走向。', group:'online' },
  sentinel: { name:'Sentinel‑2 卫星', detail:'EOxCloudless 2016 合成影像，约 10 米，瓦片至 Z14。', group:'online' },
  blueMarble: { name:'Blue Marble 全球影像', detail:'NASA Earthdata 全球影像，适合大区域概览，瓦片至 Z8。', group:'online' },
} as const

export type MapTheme = keyof typeof basemaps|ThematicTheme
export type ImageryOverlay = 'clean' | 'rail' | 'hybrid'

type Provider = {type:'raster'|'raster-dem';template:string;maxzoom:number;credit:string;url:string}
export const providers: Partial<Record<MapTheme,Provider>> = {
  sentinel: {
    type:'raster',maxzoom:14,
    template:'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg',
    credit:'EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016)',
    url:'https://cloudless.eox.at/documentation/faq',
  },
  blueMarble: {
    type:'raster',maxzoom:8,
    template:'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg',
    credit:'NASA Earthdata GIBS · Blue Marble',
    url:'https://nasa-gibs.github.io/gibs-api-docs/access-basics/',
  },
  relief: {
    type:'raster-dem',maxzoom:15,
    template:'https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png',
    credit:'Mapzen Terrain Tiles / AWS Open Data · USGS and elevation data contributors',
    url:'https://github.com/tilezen/joerd/blob/master/docs/attribution.md',
  },
}
export const imageryOverlays:Record<ImageryOverlay,string> = {
  clean:'纯影像',rail:'铁路叠加',hybrid:'按图层叠加',
}
const referenceGroups:readonly LayerGroup[] = [
  'geography','referenceRoads','waterLines','buildings','boundaries','cities','villages','localNames','localPoi',
]
const roadGroups:readonly LayerGroup[] = ['road','roadConstruction','roadPlanned','roadNames','roadSites']

export function isImagery(theme:MapTheme) {
  return providers[theme]?.type==='raster'
}

export function permitsGroup(theme:MapTheme,overlay:ImageryOverlay,group:LayerGroup) {
  if(theme==='river'&&referenceGroups.includes(group))return ['geography','waterLines','boundaries'].includes(group)
  if(theme==='transport')return !referenceGroups.includes(group)
  if(!isImagery(theme)||overlay==='hybrid')return true
  if(group==='geography')return true // Local land and water stay underneath as a fallback.
  return overlay==='rail'&&!referenceGroups.includes(group)&&!roadGroups.includes(group)
}

export function readBasemap(storage:Pick<Storage,'getItem'>):MapTheme {
  const current=storage.getItem('railscope-next.basemap')
  if(current&&(Object.hasOwn(basemaps,current)||themeInfo(current)))return current as MapTheme
  if(storage.getItem('railscope-next.satellite')==='true')return 'sentinel'
  const legacy=storage.getItem('railscope-next.theme')
  return legacy&&Object.hasOwn(basemaps,legacy)?legacy as MapTheme:'light'
}
