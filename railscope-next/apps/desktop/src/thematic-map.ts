import maplibre, {type ExpressionSpecification,type LayerSpecification,type SourceSpecification} from 'maplibre-gl'
import type {FeatureCollection} from 'geojson'
import {thematicAsset} from './api'
import {ethnicityColors,themeInfo,thematicVariant,type ThematicTheme} from './thematic-basemaps'

const sourcePrefix='thematic-'
const terrain='https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png'
const areaCorners:[[number,number],[number,number],[number,number],[number,number]]=[[72,56],[137,56],[137,16],[72,16]]

type Option={value:string;label:string}
type ThemeLayout={
  sources:Record<string,SourceSpecification>
  layers:LayerSpecification[]
  objectUrl?:string
  options?:Option[]
}
const choropleth:ExpressionSpecification=['step',['get','percent'],ethnicityColors[0],
  1,ethnicityColors[1],5,ethnicityColors[2],15,ethnicityColors[3],40,ethnicityColors[4]]
let contourSource:Promise<string>|undefined

async function contours(){
  return contourSource??=(async ()=>{
    const {default:contour}=await import('maplibre-contour')
    const dem=new contour.DemSource({url:terrain,encoding:'terrarium',maxzoom:14,
      cacheSize:80,id:'railscope-contours',worker:true})
    dem.setupMaplibre(maplibre)
    return dem.contourProtocolUrl({thresholds:{8:[300,1500],10:[100,500],12:[50,250],13:[25,100],14:[20,100]},
      contourLayer:'contours',elevationKey:'elevation',levelKey:'major'})
  })().catch(error=>{contourSource=undefined;throw error})
}

async function readAsset(name:string,signal:AbortSignal){
  const response=await fetch(thematicAsset(name),{signal})
  if(!response.ok)throw new Error('当前安装缺少这份专题数据。')
  return response
}

async function geojson(name:string,signal:AbortSignal):Promise<FeatureCollection>{
  return (await readAsset(name,signal)).json()
}

async function prepare(theme:ThematicTheme,variant:string,signal:AbortSignal):Promise<ThemeLayout>{
  const attribution=themeInfo(theme)?.source
  const id=sourcePrefix+'base'
  const extra=sourcePrefix+'detail'
  const raster=(url:string,maxzoom:number):ThemeLayout=>({
    sources:{[id]:{type:'raster',tiles:[url],tileSize:256,maxzoom,attribution}},
    layers:[{id,type:'raster',source:id,paint:{'raster-fade-duration':120}}],
  })
  if(theme==='buildings')return {
    sources:{[id]:{type:'vector',url:'https://tiles.openfreemap.org/planet',attribution}},
    layers:[{id,type:'fill',source:id,'source-layer':'building',minzoom:13,
      paint:{'fill-color':'#ac9291','fill-outline-color':'#8b7170'}}],
  }
  if(theme==='landcover')return raster('https://mapproxy.terrascope.be/mapproxy/service?service=WMS&version=1.1.1&request=GetMap&layers=esa-worldcover-map-10m-2021-v2_map&styles=&format=image/png&transparent=true&width=256&height=256&srs=EPSG:3857&bbox={bbox-epsg-3857}',14)
  if(theme==='waterchange')return raster('https://storage.googleapis.com/water-world/tiles2024/transitions/{z}/{x}/{y}.png',13)
  if(theme==='nightLights')return raster('https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png',8)
  if(theme==='contours'){
    const url=await contours()
    return {
      sources:{[id]:{type:'raster-dem',tiles:[terrain],tileSize:256,encoding:'terrarium',maxzoom:14,attribution},
        [extra]:{type:'vector',tiles:[url],minzoom:8,maxzoom:14,attribution}},
      layers:[{id,type:'hillshade',source:id,paint:{'hillshade-shadow-color':'#79674b','hillshade-highlight-color':'#fff6dc'}},
        {id:extra,type:'line',source:extra,'source-layer':'contours',minzoom:8,
          paint:{'line-color':['case',['==',['get','major'],0],'#796c59','#4d4130'],
            'line-width':['case',['==',['get','major'],0],.55,1.2]}},
        {id:extra+'-label',type:'symbol',source:extra,'source-layer':'contours',minzoom:10,
          filter:['>', ['get','major'],0],layout:{'symbol-placement':'line','symbol-spacing':430,
            'text-field':['concat',['to-string',['get','elevation']],' m'],'text-size':10,'text-font':['Microsoft YaHei UI']},
          paint:{'text-color':'#504434','text-halo-color':'#fbf4dc','text-halo-width':1.25}}],
    }
  }
  if(theme==='population'||theme==='urbanGrowth'){
    const file=theme==='population'?'population-2020.png':`urban-${thematicVariant(theme,variant)}.png`
    const blob=await (await readAsset(file,signal)).blob()
    const objectUrl=URL.createObjectURL(blob)
    return {objectUrl,sources:{[id]:{type:'image',url:objectUrl,coordinates:areaCorners}},
      layers:[{id,type:'raster',source:id,paint:{'raster-fade-duration':0,'raster-resampling':'nearest'}}]}
  }
  if(theme==='watersheds'){
    const [basins,rivers]=await Promise.all([geojson('basins.geojson',signal),geojson('rivers.geojson',signal)])
    return {
      sources:{[id]:{type:'geojson',data:basins,tolerance:1,attribution},
        [extra]:{type:'geojson',data:rivers,tolerance:1,attribution}},
      layers:[{id,type:'fill',source:id,paint:{'fill-color':['match',['%', ['to-number',['get','code']],4],0,'#afd9d1',1,'#b9d7df',2,'#c2ded5','#b4d5c5']}},
        {id:id+'-edge',type:'line',source:id,paint:{'line-color':'#579595','line-width':.8}},
        {id:extra,type:'line',source:extra,paint:{'line-color':'#267ca5','line-width':['interpolate',['linear'],['get','order'],5,.45,9,2.15]}}],
    }
  }
  if(theme==='dialects'){
    const data=await geojson('dialects.geojson',signal)
    return {sources:{[id]:{type:'geojson',data,attribution}},layers:[
      {id,type:'circle',source:id,paint:{'circle-color':['match',['get','level'],'dialect','#a64b47','#156b7c'],
        'circle-radius':['interpolate',['linear'],['zoom'],4,3.5,10,6],
        'circle-stroke-width':1.5,'circle-stroke-color':'#fff'}},
      {id:id+'-label',type:'symbol',source:id,minzoom:7,layout:{'text-field':['get','name'],
        'text-size':11,'text-offset':[0,1.1],'text-font':['Microsoft YaHei UI']},
      paint:{'text-color':'#243c45','text-halo-color':'#fff','text-halo-width':1.2}},
    ]}
  }
  const data=await geojson('ethnicity.geojson',signal) as FeatureCollection&{options?:string[]}
  const group=data.options?.includes(variant)?variant:(data.options?.[0]??'少数民族合计')
  for(const feature of data.features){
    const properties=feature.properties
    const count=properties?.counts?.[group]
    if(!properties||typeof count!=='number'||!properties.total)continue
    properties.count=count
    properties.percent=100*count/properties.total
    properties.group=group
    delete properties.counts
  }
  return {options:data.options?.map(value=>({value,label:value})),
    sources:{[id]:{type:'geojson',data,attribution}},
    layers:[{id,type:'fill',source:id,filter:['has','percent'],paint:{'fill-color':choropleth}},
      {id:id+'-edge',type:'line',source:id,paint:{'line-color':'#285f61','line-width':.9}},
    ]}
}

export class ThematicMap{
  private request?:AbortController
  private layout?:ThemeLayout
  private popup?:maplibre.Popup
  private key=''
  private theme?:ThematicTheme
  private opacity=.8
  constructor(private readonly map:maplibre.Map){}

  async set(theme:ThematicTheme,variant:string,retry:boolean){
    const key=theme+'|'+variant
    if(key===this.key&&!retry&&this.layout)return this.layout.options
    this.clear()
    this.key=key
    this.theme=theme
    const request=new AbortController()
    this.request=request
    let layout:ThemeLayout
    try{layout=await prepare(theme,variant,request.signal)}
    catch(error){if(request.signal.aborted)return;throw error}
    if(request.signal.aborted){
      if(layout.objectUrl)URL.revokeObjectURL(layout.objectUrl)
      return
    }
    this.layout=layout
    for(const [id,source] of Object.entries(layout.sources))this.map.addSource(id,source)
    for(const layer of layout.layers)this.map.addLayer(layer)
    this.setOpacity(this.opacity)
    return layout.options
  }

  clear(){
    this.request?.abort()
    this.popup?.remove()
    if(this.layout){
      for(const layer of this.layout.layers)if(this.map.getLayer(layer.id))this.map.removeLayer(layer.id)
      for(const id of Object.keys(this.layout.sources))if(this.map.getSource(id))this.map.removeSource(id)
      if(this.layout.objectUrl)URL.revokeObjectURL(this.layout.objectUrl)
    }
    this.layout=undefined
    this.theme=undefined
    this.key=''
  }

  place(before?:string){
    for(const layer of this.layout?.layers??[])this.map.moveLayer(layer.id,before)
  }

  setOpacity(value:number){
    this.opacity=value
    for(const layer of this.layout?.layers??[]){
      const id=layer.id
      if(layer.type==='hillshade'){this.map.setPaintProperty(id,'hillshade-exaggeration',value*.42);continue}
      const property=({fill:'fill-opacity',line:'line-opacity',raster:'raster-opacity',circle:'circle-opacity',
        symbol:'text-opacity'} as Record<string,string>)[layer.type]
      if(property)this.map.setPaintProperty(id,property,value*(this.theme==='watersheds'&&layer.type==='fill'?.38:1))
    }
  }

  showDetails(point:maplibre.Point,lngLat:maplibre.LngLat){
    this.popup?.remove()
    if(this.theme!=='dialects'&&this.theme!=='ethnicity')return
    const layer=sourcePrefix+'base'
    if(!this.map.getLayer(layer))return
    const hit=this.map.queryRenderedFeatures([[point.x-3,point.y-3],[point.x+3,point.y+3]],{layers:[layer]})[0]
    if(!hit?.properties?.name)return
    const properties=hit.properties
    const content=document.createElement('div')
    content.className='thematic-popup'
    const title=document.createElement('strong')
    title.textContent=properties.name
    const description=document.createElement('div')
    if(this.theme==='ethnicity'){
      description.textContent=`${properties.year} 年 · ${properties.group} ${Number(properties.count).toLocaleString('zh-CN')} 人，占 ${Number(properties.percent).toFixed(2)}%`
    }else{
      description.textContent=[properties.original===properties.name?'':properties.original,properties.group,properties.code].filter(Boolean).join(' · ')
      if(/^https:\/\/glottolog\.org\//.test(String(properties.url))){
        const link=document.createElement('a')
        link.href=properties.url
        link.target='_blank'
        link.rel='noreferrer'
        link.textContent='Glottolog 条目'
        description.append(document.createTextNode(' '),link)
      }
    }
    content.append(title,description)
    this.popup=new maplibre.Popup({maxWidth:'280px'}).setLngLat(lngLat).setDOMContent(content).addTo(this.map)
  }
}
