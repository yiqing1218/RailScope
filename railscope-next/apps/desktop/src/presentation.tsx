import { invoke } from '@tauri-apps/api/core'
import { ExternalLink } from 'lucide-react'
import { useState, type RefObject } from 'react'
import { t } from './i18n'

export function downloadFile(blob:Blob, name:string, extension:string) {
  const url=URL.createObjectURL(blob)
  const link=document.createElement('a')
  link.href=url
  link.download=`${name.replace(/[<>:"/\\|?*]/g,'_').trim().slice(0,120)||'RailScope'}.${extension}`
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(()=>URL.revokeObjectURL(url),30_000)
}

export function serializeFigure(svg:SVGSVGElement) {
  const document=svg.cloneNode(true) as SVGSVGElement
  if(svg.hasAttribute('data-embed-style')){
    const original=[svg,...svg.querySelectorAll<SVGElement>('*')]
    const copied=[document,...document.querySelectorAll<SVGElement>('*')]
    const properties=['fill','stroke','stroke-width','stroke-dasharray','opacity','font-family','font-size','font-weight','paint-order']
    for(const [index,node] of original.entries()){
      if(node.closest('[data-interactive]'))continue
      const style=getComputedStyle(node)
      for(const property of properties)copied[index].style.setProperty(property,style.getPropertyValue(property))
    }
  }else{
    document.removeAttribute('style')
  }
  document.querySelectorAll('[data-interactive]').forEach(node=>node.remove())
  document.removeAttribute('class')
  return new XMLSerializer().serializeToString(document)
}

export function FigureActions({svg,title,caption,disabled=false}:{svg:RefObject<SVGSVGElement|null>;title:string;caption:string;disabled?:boolean}) {
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  async function publish() {
    if(!svg.current)return
    setError('');setBusy(true)
    try {
      await invoke('publish_view',{title,caption,svg:serializeFigure(svg.current),language:document.documentElement.lang})
    } catch(cause) {setError(String(cause))}
    finally {setBusy(false)}
  }
  return <>
    <button type="button" className="secondary compact" disabled={disabled} onClick={()=>{
      if(svg.current)downloadFile(new Blob([serializeFigure(svg.current)],{type:'image/svg+xml'}),title,'svg')
    }}>{t("导出 SVG")}</button>
    <button type="button" className="secondary compact" disabled={disabled||busy} onClick={()=>void publish()}>
      <ExternalLink size={14}/>{t("在浏览器展示")}
    </button>
    {error&&<small role="alert" className="error-text">{error}</small>}
  </>
}
