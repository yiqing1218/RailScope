import nationalReference from './urban-color-reference.json' with {type:'json'}

export type PaletteRoute={
  id:string
  name:string
  code:string
  network:string
  colors:{color:string;source:string}[]
}
export type LinePaint={
  color:string
  origin:'snapshot'|'reference'
  sources:string[]
}
export type UrbanPalette={
  byLine:ReadonlyMap<string,LinePaint>
  byService:ReadonlyMap<string,LinePaint>
}
const cities=Object.keys(nationalReference).sort((a,b)=>b.length-a.length)
export function urbanPaletteCity(label:string){
  const value=label.trim()
  if(/^Shanghai(?:\s|$)/i.test(value))return '上海'
  return cities.find(city=>value.startsWith(city)&&(
    !/^[\u4e00-\u9fff]/.test(value.slice(city.length))||
    /^(市|地铁|轨道|轨交|有轨|轻轨|单轨|交通|铁路|捷运|港铁|磁浮)/.test(value.slice(city.length))
  ))
}

// User-supplied screen colors, December 2026. Use only when the map has no color.
const reference:Record<string,string>={
  '1':'#e3002b','2':'#8cc220','3':'#fcd600','4':'#461d84','5':'#944d9a','6':'#d40068',
  '7':'#ed6f00','8':'#0094d8','9':'#87caed','10':'#c6afd4','11':'#871c2b','12':'#007860',
  '13':'#e999c0','14':'#616020','15':'#b6a27a','16':'#98d1c0','17':'#bc796f','18':'#c4984f',
  '19':'#f5a487','20':'#00a65a','21':'#f5a800','22':'#65417d','23':'#a4d65e',
  '浦江线':'#b3b3b3','磁浮线':'#0e7572','市域机场线':'#3d6b8a',
}

export function shanghaiLineKey(name:string,city?:string){
  if(city&&city!=='上海'&&city!=='上海市')return
  const prefix=/^上海(?:市)?(?:轨道交通|地铁|轨交|\s*[·・]\s*|\s+)?/
  if(!city&&!prefix.test(name))return
  const local=name.trim().replace(prefix,'')
  if(/^浦江(?:线|$)/.test(local))return '浦江线'
  if(/^磁(?:浮|悬浮)(?:线|示范运营线|列车)?(?:$|[：: （(])/.test(local))return '磁浮线'
  if(/^(?:市域(?:铁|铁路)?\s*)?机场(?:联络)?线(?:$|[：: （(])/.test(local))return '市域机场线'
  if(/^崇明线(?:$|[：: （(一二三])/.test(local))return '22'
  const number=local.match(/^([1-9]\d?)号线/)?.[1]
  return number&&Object.hasOwn(reference,number)?number:undefined
}

function lineKey(city:string,name:string){
  const local=name.trim().normalize('NFKC')
  if(!local)return
  const shanghai=city==='上海'?shanghaiLineKey(local,city):undefined
  const bare=local.startsWith(city)?local.slice(city.length).replace(/^(?:市)?\s*(?:轨道交通|地铁|轨交)?\s*[·・]?\s*/,''):local
  // Direction titles share identity; named lines and tram systems keep their prefixes.
  const clean=bare.replace(/[:：].*$/,'').trim().replace(/\s+/g,'')
  const number=clean.match(/^(\d+)号线(?:$|[北南东西]延|[一二三四]期|普通车|大站车|直达车|\/)/)?.[1]
  return city+'/'+(shanghai??(number?number+'号线':clean))
}

export function buildUrbanPalette(routes:PaletteRoute[]):UrbanPalette{
  const candidates=new Map<string,PaletteRoute['colors']>()
  const identities=new Map<string,string>()
  const byLine=new Map<string,LinePaint>()
  for(const [city,rows] of Object.entries(nationalReference)){
    for(const [name,color,source] of rows){
      const key=lineKey(city,name)
      if(key)byLine.set(key,{color,origin:'reference',sources:[source]})
    }
  }
  for(const [key,color] of Object.entries(reference)){
    byLine.set('上海/'+key,{color,origin:'reference',sources:['用户提供的上海线路屏幕参考色']})
  }
  for(const route of routes){
    const city=urbanPaletteCity(route.network)??urbanPaletteCity(route.name)
    if(!city)continue
    const key=lineKey(city,/^\d+$/.test(route.code)?route.code+'号线':route.name)
    if(!key)continue
    identities.set(route.id,key)
    candidates.set(key,[...(candidates.get(key)??[]),...route.colors])
  }
  for(const [key,sources] of candidates){
    const entries=sources.filter(entry=>/^#[\da-f]{6}$/i.test(entry.color))
    const colors=new Set(entries.map(entry=>entry.color.toLowerCase()))
    // Conflicting route records keep their own map colors.
    if(colors.size>1){byLine.delete(key);continue}
    const color=colors.values().next().value
    if(color)byLine.set(key,{color,origin:'snapshot',sources:[...new Set(entries.map(entry=>entry.source))].sort()})
  }
  const byService=new Map<string,LinePaint>()
  for(const [id,key] of identities){
    const paint=byLine.get(key)
    if(paint)byService.set(id,paint)
  }
  return {byLine,byService}
}

export function urbanLinePaint(palette:UrbanPalette|undefined,name:string,city?:string){
  const located=city?city.replace(/市$/,''):urbanPaletteCity(name)
  const key=located?lineKey(located,name):undefined
  return key?palette?.byLine.get(key):undefined
}
