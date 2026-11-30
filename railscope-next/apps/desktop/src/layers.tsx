import { t } from './i18n'
import { useEffect, useRef, useState } from 'react'

export const layerGroups = [
  {name:'底图与地理参考', items:[
    ['geography','地表、水域与道路骨架'],['boundaries','行政边界'],['cities','城市与重要地名'],
    ['villages','乡镇与村庄名'],['localNames','普通道路名'],['localPoi','普通兴趣点名'],
  ]},
  {name:'国家铁路', items:[
    ['rail','国铁与普通铁路轨道'],['railConstruction','在建线路'],['railNames','铁路线路名称'],['station','国铁车站圆圈'],['railStationNames','国铁车站名称'],
    ['railServiceTracks','铁路站线、车场线与渡线'],['facility','国铁站台、站房与站区'],['technical','线路所、运营场站与道岔'],['signals','信号设备'],['relics','废弃与拆除轨道'],
  ]},
  {name:'城市轨道交通', items:[
    ['metro','城市轨道线路'],['metroConstruction','在建线路'],['metroNames','运营线路名称'],['metroStations','城轨车站圆圈'],
    ['metroStationNames','城轨车站名称'],['interchanges','突出显示换乘站'],['metroFacilities','城轨出入口、站台、站房与站区'],['metroTechnical','城轨技术设施'],['metroServiceTracks','城轨车辆段与辅助股道'],
  ]},
  {name:'地方铁路及待分类', items:[
    ['localRail','地方、工矿与专用轨道'],['localFacilities','地方铁路设施'],['unknownFacilities','归属待核验设施'],
  ]},
  {name:'规划线路', items:[['railPlanned','铁路规划'],['metroPlanned','城轨规划']]},
  {name:'高速公路', items:[
    ['road','高速公路线路'],['roadNames','公路编号与名称'],['roadSites','服务区与交通设施'],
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
const futureLayers:LayerGroup[] = ['railConstruction','metroConstruction','railPlanned','metroPlanned']
const optional:LayerGroup[] = [...futureLayers,'villages','localNames','localPoi','signals','relics','metroTechnical']
export const defaultLayers = Object.fromEntries(keys.map(key=>[key,!optional.includes(key)])) as Visibility
export const presetDefaults = Object.fromEntries(keys.filter(key=>!futureLayers.includes(key)).map(key=>[key,defaultLayers[key]])) as Partial<Visibility>
export const presets = {
  '默认交通地图':presetDefaults,
  '国家铁路':{...presetDefaults,metro:false,metroNames:false,metroStations:false,metroStationNames:false,interchanges:false,metroFacilities:false,metroTechnical:false,metroServiceTracks:false,localRail:false,localFacilities:false,road:false,roadNames:false,roadSites:false},
  '城市轨道交通':{...presetDefaults,rail:false,railNames:false,station:false,railStationNames:false,railServiceTracks:false,facility:false,technical:false,localRail:false,localFacilities:false,unknownFacilities:false,road:false,roadNames:false,roadSites:false},
  '综合交通':{...presetDefaults,localNames:true},
  '详细地理参考':{...presetDefaults,villages:true,localNames:true,localPoi:true},
} satisfies Record<string,Partial<Visibility>>

export function LayerPreset({onPreset}:{onPreset:(value:Partial<Visibility>)=>void}) {
  return <label className="layer-preset">{t("地图预设")}<select aria-label={t("地图预设")} value="" onChange={event=>{
      const key=event.target.value as keyof typeof presets
      if(key)onPreset(presets[key])
    }}><option value="">{t("选择预设")}</option>{Object.keys(presets).map(key=><option key={key} value={key}>{t(key)}</option>)}</select></label>
}

export function LayerTree({visibility,onLayer,onPreset,includeConstruction=false,onlyPlanned=false}:{
  visibility:Visibility;onLayer:(key:LayerGroup,value:boolean)=>void;onPreset:(value:Partial<Visibility>)=>void;includeConstruction?:boolean;onlyPlanned?:boolean
}){
  return <div className="layer-controls">
    {layerGroups.filter(group=>!onlyPlanned||group.name==='规划线路').map((group,index)=><LayerSection key={group.name} name={group.name}
      items={group.items.filter(([key])=>includeConstruction||!key.endsWith('Construction'))} visibility={visibility}
      onLayer={onLayer} onPreset={onPreset} initiallyOpen={index<3}/>)}
  </div>
}

function LayerSection({name,items,visibility,onLayer,onPreset,initiallyOpen}:{
  name:string;items:readonly (readonly [LayerGroup,string])[];visibility:Visibility;onLayer:(key:LayerGroup,value:boolean)=>void;
  onPreset:(value:Partial<Visibility>)=>void;initiallyOpen:boolean
}){
  const enabled=items.filter(([key])=>visibility[key]).length
  const [expanded,setExpanded]=useState(initiallyOpen)
  const checkbox=useRef<HTMLInputElement>(null)
  useEffect(()=>{if(checkbox.current)checkbox.current.indeterminate=enabled>0&&enabled<items.length},[enabled,items.length])
  return <details className="layer-section" open={expanded} onToggle={event=>setExpanded(event.currentTarget.open)}>
    <summary><input ref={checkbox} type="checkbox" aria-label={t(name)} checked={enabled===items.length}
      onClick={event=>event.stopPropagation()} onChange={event=>onPreset(Object.fromEntries(items.map(([key])=>[key,event.target.checked])))}/>{t(name)}</summary>
    {items.map(([key,label])=><label className="layer-control" key={key}><span>{t(label)}</span>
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
