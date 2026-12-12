import { t } from './i18n'
import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Factory, Layers3, Map as MapIcon, Mountain, Route, Search, TrainFront, TramFront } from 'lucide-react'

export const layerGroups = [
  {name:'底图与地理参考', items:[
    ['geography','地表与水面'],['referenceRoads','背景道路'],['waterLines','河流线'],['buildings','背景建筑'],['boundaries','行政边界'],['cities','城市与重要地名'],
    ['villages','乡镇与村庄名'],['localNames','普通道路名'],['localPoi','普通兴趣点名'],
  ]},
  {name:'国家铁路', items:[
    ['rail','国铁与普通铁路轨道'],['railConstruction','在建线路'],['railPlanned','规划线路'],['railNames','铁路线路名称'],['station','国铁车站圆圈'],['railStationNames','国铁车站名称'],
    ['railServiceTracks','铁路站线、车场线与渡线'],['facility','国铁站台、站房与站区'],['technical','线路所、运营场站与道岔'],['signals','信号设备'],['relics','废弃与拆除轨道'],
  ]},
  {name:'城市轨道交通', items:[
    ['metro','城市轨道线路'],['metroConstruction','在建线路'],['metroPlanned','规划线路'],['metroNames','运营线路名称'],['metroStations','城轨车站圆圈'],
    ['metroStationNames','城轨车站名称'],['interchanges','突出显示换乘站'],['metroFacilities','城轨出入口、站台、站房与站区'],['metroTechnical','城轨技术设施'],['metroServiceTracks','城轨车辆段与辅助股道'],
  ]},
  {name:'地方铁路及待分类', items:[
    ['localRail','地方、工矿与专用轨道'],['localConstruction','在建线路'],['localPlanned','规划线路'],['localFacilities','地方铁路设施'],['unknownFacilities','归属待核验设施'],
  ]},
  {name:'高速公路', items:[
    ['road','高速公路线路'],['roadConstruction','在建线路'],['roadPlanned','规划线路'],['roadNames','公路编号与名称'],['roadSites','服务区与交通设施'],
  ]},
  {name:'运行图层', items:[
    ['route','所选车次走行路径'],['corridor','共享通道'],['railTrains','国铁列车'],['metroTrains','城轨列车'],
  ]},
  {name:'专业叠加', items:[
    ['edit','编辑节点与分析结果'],
  ]},
] as const

export type LayerGroup = typeof layerGroups[number]['items'][number][0]
export type Visibility = Record<LayerGroup,boolean>
const keys = layerGroups.flatMap(group=>group.items.map(([key])=>key))
const futureLayers:LayerGroup[] = keys.filter(key=>key.endsWith('Construction')||key.endsWith('Planned'))
const optional:LayerGroup[] = [...futureLayers,'villages','localNames','localPoi','buildings','signals','relics','metroTechnical']
export const defaultLayers = Object.fromEntries(keys.map(key=>[key,!optional.includes(key)])) as Visibility
export const presetDefaults = Object.fromEntries(keys.filter(key=>!futureLayers.includes(key)).map(key=>[key,defaultLayers[key]])) as Partial<Visibility>
export const presets = {
  '默认交通地图':presetDefaults,
  '国家铁路':{...presetDefaults,metro:false,metroNames:false,metroStations:false,metroStationNames:false,interchanges:false,metroFacilities:false,metroTechnical:false,metroServiceTracks:false,localRail:false,localFacilities:false,road:false,roadNames:false,roadSites:false},
  '城市轨道交通':{...presetDefaults,rail:false,railNames:false,station:false,railStationNames:false,railServiceTracks:false,facility:false,technical:false,localRail:false,localFacilities:false,unknownFacilities:false,road:false,roadNames:false,roadSites:false},
  '综合交通':{...presetDefaults,localNames:true},
  '详细地理参考':{...presetDefaults,villages:true,localNames:true,localPoi:true,buildings:true},
} satisfies Record<string,Partial<Visibility>>

export function LayerPreset({onPreset}:{onPreset:(value:Partial<Visibility>)=>void}) {
  return <label className="layer-preset">{t("地图预设")}<select aria-label={t("地图预设")} value="" onChange={event=>{
      const key=event.target.value as keyof typeof presets
      if(key)onPreset(presets[key])
    }}><option value="">{t("选择预设")}</option>{Object.keys(presets).map(key=><option key={key} value={key}>{t(key)}</option>)}</select></label>
}

export function LayerTree({visibility,onLayer,onPreset}:{
  visibility:Visibility;onLayer:(key:LayerGroup,value:boolean)=>void;onPreset:(value:Partial<Visibility>)=>void
}){
  const [query,setQuery]=useState('')
  const needle=query.trim().toLocaleLowerCase()
  const icons=[Mountain,TrainFront,TramFront,Factory,Route,MapIcon,Layers3]
  const total=keys.filter(key=>visibility[key]).length
  const groups=layerGroups.flatMap((group,i)=>{
    const items=t(group.name).toLocaleLowerCase().includes(needle)?group.items:
      group.items.filter(([,label])=>t(label).toLocaleLowerCase().includes(needle))
    return items.length?[{...group,items,Icon:icons[i],index:i}]:[]
  })
  return <div className="layer-controls atlas-layer-tree">
    <div className="atlas-layer-head">
      <div className="atlas-layer-title"><span className="atlas-panel-icon"><Layers3 size={18}/></span>
        <div><strong>{t('地图图层')}</strong><small>{total} / {keys.length} 显示</small></div></div>
      <label className="atlas-layer-search"><Search size={15}/>
        <input value={query} placeholder="搜索图层" aria-label="搜索图层" onChange={event=>setQuery(event.target.value)}/></label>
    </div>
    {groups.map(group=><LayerSection key={group.name} name={group.name}
      items={group.items} visibility={visibility} Icon={group.Icon} filtering={!!needle}
      onLayer={onLayer} onPreset={onPreset} initiallyOpen={group.index<3}/>)}
    {!groups.length&&<p className="atlas-empty">没有匹配的图层。</p>}
  </div>
}

function LayerSection({name,items,visibility,onLayer,onPreset,initiallyOpen,Icon,filtering}:{
  name:string;items:readonly (readonly [LayerGroup,string])[];visibility:Visibility;onLayer:(key:LayerGroup,value:boolean)=>void;
  onPreset:(value:Partial<Visibility>)=>void;initiallyOpen:boolean;Icon:typeof TrainFront;filtering:boolean;
}){
  const enabled=items.filter(([key])=>visibility[key]).length
  const [expanded,setExpanded]=useState(initiallyOpen)
  const checkbox=useRef<HTMLInputElement>(null)
  useEffect(()=>{if(checkbox.current)checkbox.current.indeterminate=enabled>0&&enabled<items.length},[enabled,items.length])
  return <details className="layer-section" open={filtering||expanded} onToggle={event=>{if(!filtering)setExpanded(event.currentTarget.open)}}>
    <summary><span className="atlas-group-icon"><Icon size={15}/></span><strong>{t(name)}</strong><small>{enabled}/{items.length}</small>
      <input ref={checkbox} type="checkbox" aria-label={t(name)} checked={enabled===items.length}
        onClick={event=>event.stopPropagation()} onChange={event=>onPreset(Object.fromEntries(items.map(([key])=>[key,event.target.checked])))}/>
      <ChevronDown size={13} className="atlas-layer-chevron"/></summary>
    {items.map(([key,label])=><label className="layer-control" key={key}><span className="atlas-layer-dot" data-on={visibility[key]}/>
      <span>{t(label)}</span>
      <input aria-label={t(key==='railConstruction'?'国铁在建线路':key==='metroConstruction'?'城轨在建线路':label)}
        type="checkbox" checked={visibility[key]} onChange={event=>onLayer(key,event.target.checked)}/></label>)}
  </details>
}


const layerProfileKey='railscope-next.layer-profiles'
export function LayerProfiles({visibility,onPreset}:{visibility:Visibility;onPreset:(value:Visibility)=>void}) {
  const [name,setName]=useState('')
  const [selected,setSelected]=useState('')
  const [profiles,setProfiles]=useState<Record<string,Visibility>>(()=>{
    try {return JSON.parse(localStorage.getItem(layerProfileKey)??'{}')??{}} catch {return {}}
  })
  function save(next:Record<string,Visibility>){
    localStorage.setItem(layerProfileKey,JSON.stringify(next));setProfiles(next)
  }
  return <div className="layer-profiles">
    <label className="layer-preset">{t("自定义显示方案")}<select value={selected} onChange={event=>{
      setSelected(event.target.value)
      if(Object.hasOwn(profiles,event.target.value))onPreset(profiles[event.target.value])
    }}><option value="">{t("选择显示方案")}</option>{Object.keys(profiles).sort().map(key=><option key={key}>{key}</option>)}</select></label>
    <form className="ops-inline" onSubmit={event=>{
      event.preventDefault()
      const label=name.trim()
      if(!label||Object.hasOwn(profiles,label)&&!window.confirm(t("覆盖同名显示方案？")))return
      save({...profiles,[label]:{...visibility}});setSelected(label);setName('')
    }}>
      <input value={name} maxLength={40} onChange={event=>setName(event.target.value)} placeholder={t("显示方案名称")} aria-label={t("显示方案名称")}/>
      <button className="secondary compact" disabled={!name.trim()}>{t("保存")}</button>
    </form>
    {selected&&<button className="secondary compact" onClick={()=>{
      const next={...profiles};delete next[selected];save(next);setSelected('')
    }}>{t("移除当前显示方案")}</button>}
  </div>
}
