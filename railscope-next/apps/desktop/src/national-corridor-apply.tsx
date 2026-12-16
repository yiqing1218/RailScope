import {useEffect,useRef,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import type {Geometry} from 'geojson'
import {corridorKey,describeError,opsApi,type Corridor,type CorridorPreview} from './operations-api'
import {research,type PlanRun} from './research-data'

export function NationalCorridorApply({snapshot,run,show,refresh,initialCorridor}:{snapshot:string;run:PlanRun;initialCorridor:string;
  show:(shape:Geometry|null)=>void;refresh:()=>void}){
  const [open,setOpen]=useState(!!initialCorridor)
  const [loading,setLoading]=useState(false)
  const sending=useRef(false)
  const [options,setOptions]=useState<Corridor[]>([])
  const [chosen,setChosen]=useState(initialCorridor)
  const [query,setQuery]=useState('')
  const [items,setItems]=useState<PlanRun[]>([])
  const [batch,setBatch]=useState<PlanRun[]>([])
  const [busy,setBusy]=useState(false)
  const [notice,setNotice]=useState('')
  const [error,setError]=useState('')
  const target=options.find(x=>corridorKey(x)===chosen)
  useEffect(()=>{
    if(!open)return
    let live=true
    setLoading(true)
    void opsApi.list(snapshot,run.day).then(x=>{
      if(live)setOptions(x.corridors.filter(c=>c.mode==='rail'&&c.current_version!==false&&c.verification_status!=='schematic'))
    }).catch(e=>{if(live)setError(describeError(e))}).finally(()=>{if(live)setLoading(false)})
    return ()=>{live=false}
  },[snapshot,run.day,open])
  useEffect(()=>()=>show(null),[show])
  async function perform(action:'apply'|'clear'|'preview'|'search'){
    if(sending.current)return
    sending.current=true
    setError('');setNotice('');setBusy(true)
    try{
      if(action==='search'){
        const found=await research.runs(run.day,query.trim(),'',0)
        setItems(found?.items.filter(x=>x.id!==run.id&&x.day===run.day&&x.record==='dated_plan')??[])
        return
      }
      if(action==='preview'){
        if(!target)return
        const result=await opsApi.corridorQuery<CorridorPreview>(snapshot,'preview',{corridor:target})
        show(result.geometry);return
      }
      const targets=(action==='clear'?[run]:[run,...batch]).map(({id,day})=>({id,day}))
      if(action==='apply'&&!target)return
      await invoke('national_corridor_override',{snapshot,request:action==='clear'?
        {action,targets}:{action,corridor_id:target!.id,version:target!.version,targets}})
      show(null);refresh()
      setNotice(action==='clear'?'已恢复当前车次的参考径路':`已应用到 ${targets.length} 趟选中的车次`)
    }catch(e){setError(describeError(e))}finally{sending.current=false;setBusy(false)}
  }
  if(run.record!=='dated_plan')return null
  return <details className="dossier-subsection corridor-flow-card" open={open} onToggle={e=>{setOpen(e.currentTarget.open);if(!e.currentTarget.open)show(null)}}>
    <summary><span className="corridor-step-number">02</span>预览与应用</summary>
    <div className="corridor-run-chip"><strong>{run.display_code??run.code}</strong><time>{run.day}</time></div>
    <p className="corridor-hint">默认只应用到这趟车。用于回放的通道必须覆盖整趟；区间通道可独立保存。</p>
    {loading&&<p role="status" className="corridor-hint">正在读取已保存通道…</p>}
    {!loading&&open&&!options.length&&!error&&<p className="corridor-hint">还没有可选的国铁通道，先在上方编排并保存。</p>}
    <label>通道版本<select value={chosen} disabled={busy||loading} onChange={e=>{setChosen(e.target.value);show(null)}}>
      <option value="">选择已保存的国铁通道</option>
      {options.map(c=><option key={corridorKey(c)} value={corridorKey(c)}>{c.name} · v{c.version}</option>)}
    </select></label>
    <div className="ops-actions">
      <button className="secondary compact" disabled={busy||!target} onClick={()=>void perform('preview')}>预览通道</button>
      <button className="primary compact" disabled={busy||!target} onClick={()=>void perform('apply')}>应用到选中的 {1+batch.length} 趟</button>
      {'manual_corridor' in run&&<button className="secondary compact" disabled={busy} onClick={()=>void perform('clear')}>恢复原参考径路</button>}
    </div>
    <details><summary>手动加入同日其他车次（已勾选 {batch.length}）</summary>
      <label>车次搜索<input value={query} onChange={e=>setQuery(e.target.value)}
        onKeyDown={e=>{if(e.key==='Enter'&&query.trim())void perform('search')}}/></label>
      <button className="secondary compact" disabled={busy||!query.trim()} onClick={()=>void perform('search')}>搜索</button>
      <ul>{[...new Map([...batch,...items].map(x=>[x.id,x])).values()].map(x=><li key={x.id}><label>
        <input type="checkbox" checked={batch.some(v=>v.id===x.id)} disabled={busy} onChange={e=>{
          const checked=e.target.checked
          setBatch(old=>checked?[...old,x]:old.filter(v=>v.id!==x.id))
        }}/>
        {x.display_code??x.code} · {x.origin} → {x.destination}
      </label></li>)}</ul>
    </details>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="error-text">{error}</p>}
  </details>
}
