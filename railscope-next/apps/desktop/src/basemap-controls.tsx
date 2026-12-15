import { basemaps, imageryOverlays, isImagery, providers, type ImageryOverlay, type MapTheme } from './basemap'
import { t } from './i18n'
import {themeInfo,thematicBasemaps} from './thematic-basemaps'

export type BasemapControlsProps = {
  theme:MapTheme
  setTheme:(value:MapTheme)=>void
  overlay:ImageryOverlay
  setOverlay:(value:ImageryOverlay)=>void
}

export function BasemapControls({theme,setTheme,overlay,setOverlay,details=false}:BasemapControlsProps & {details?:boolean}) {
  const thematic=themeInfo(theme)
  const source=thematic??providers[theme]
  return <div className="basemap-controls">
    <label>{t("底图")}<select aria-label={t("底图主题")} value={theme} onChange={event=>setTheme(event.target.value as MapTheme)}>
      {(['offline','online'] as const).map(group=><optgroup key={group} label={t(group==='offline'?'离线底图':'在线底图')}>
        {Object.entries(basemaps).filter(([,item])=>item.group===group).map(([id,item])=><option key={id} value={id}>{t(item.name)}</option>)}
      </optgroup>)}
      <optgroup label="专题底图">{Object.entries(thematicBasemaps).map(([id,item])=>
        <option key={id} value={id}>{item.name}</option>)}</optgroup>
    </select></label>
    {isImagery(theme)&&<label>{t("影像叠加")}<select aria-label={t("影像叠加")} value={overlay}
      onChange={event=>setOverlay(event.target.value as ImageryOverlay)}>
      {Object.entries(imageryOverlays).map(([id,name])=><option value={id} key={id}>{t(name)}</option>)}
    </select></label>}
    {details&&<p className="basemap-detail">{thematic?.detail??t(basemaps[theme as keyof typeof basemaps].detail)}
      {source&&<> <a href={source.url} target="_blank" rel="noreferrer">{t("查看数据来源")}</a></>}
    </p>}
  </div>
}

export function ThematicLegend({theme,opacity,setOpacity,variant,setVariant,options,status}:{
  theme:MapTheme;opacity:number;setOpacity:(value:number)=>void;variant:string;setVariant:(value:string)=>void;
  options?:readonly {value:string;label:string}[];status?:string;
}){
  const info=themeInfo(theme)
  if(!info)return null
  const choices=options??info.options
  return <details className="thematic-legend" aria-label="专题底图图例" open>
    <summary><strong>{info.name}</strong><small>{info.period}</small></summary>
    <div className="thematic-legend-content">
      {choices?.length ? <label>{theme==='ethnicity'?'统计组别':'年份'}<select aria-label="专题图类别" value={variant} onChange={e=>setVariant(e.target.value)}>
        {choices.map(item=><option key={item.value} value={item.value}>{item.label}</option>)}
      </select></label> : null}
      <label>透明度<input aria-label="专题底图不透明度" type="range" min={0} max={100} step={5}
        value={Math.round(opacity*100)} onChange={e=>setOpacity(Number(e.target.value)/100)}/><small>{Math.round(opacity*100)}%</small></label>
      {!!info.legend.length&&<ul>{info.legend.map(item=><li key={item.label}>
        <i style={{background:item.color}}/>{item.label}</li>)}</ul>}
      {status&&<small role="status" className="thematic-status">{status}</small>}
      <a href={info.url} target="_blank" rel="noreferrer">{info.source}</a>
    </div>
  </details>
}
