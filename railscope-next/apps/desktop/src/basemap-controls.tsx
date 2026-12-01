import { basemaps, imageryOverlays, isImagery, providers, type ImageryOverlay, type MapTheme } from './basemap'
import { t } from './i18n'

export type BasemapControlsProps = {
  theme:MapTheme
  setTheme:(value:MapTheme)=>void
  overlay:ImageryOverlay
  setOverlay:(value:ImageryOverlay)=>void
}

export function BasemapControls({theme,setTheme,overlay,setOverlay,details=false}:BasemapControlsProps & {details?:boolean}) {
  const source=providers[theme]
  return <div className="basemap-controls">
    <label>{t("底图")}<select aria-label={t("底图主题")} value={theme} onChange={event=>setTheme(event.target.value as MapTheme)}>
      {(['offline','online'] as const).map(group=><optgroup key={group} label={t(group==='offline'?'离线底图':'在线底图')}>
        {Object.entries(basemaps).filter(([,item])=>item.group===group).map(([id,item])=><option key={id} value={id}>{t(item.name)}</option>)}
      </optgroup>)}
    </select></label>
    {isImagery(theme)&&<label>{t("影像叠加")}<select aria-label={t("影像叠加")} value={overlay}
      onChange={event=>setOverlay(event.target.value as ImageryOverlay)}>
      {Object.entries(imageryOverlays).map(([id,name])=><option value={id} key={id}>{t(name)}</option>)}
    </select></label>}
    {details&&<p className="basemap-detail">{t(basemaps[theme].detail)}
      {source&&<> <a href={source.url} target="_blank" rel="noreferrer">{t("查看数据来源")}</a></>}
    </p>}
  </div>
}
