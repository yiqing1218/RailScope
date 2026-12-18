import {useEffect,useRef,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import type {Geometry} from 'geojson'
import {corridorKey,describeError,opsApi,type Corridor,type CorridorPreview} from './operations-api'
import {research,type PlanRun} from './research-data'

type Check={id:string;day:string;ok:boolean;revision:number;name?:string;error?:string;checks?:string[]}

export function NationalCorridorApply({snapshot,run,show,refresh,initialCorridor}:{snapshot:string;run:PlanRun;initialCorridor:string;
  show:(shape:Geometry|null)=>void;refresh:()=>void}){
  const [open,setOpen]=useState(!!initialCorridor)
  const [loading,setLoading]=useState(false)
  const sending=useRef(false)
  const [options,setOptions]=useState<Corridor[]>([])
  const [chosen,setChosen]=useState(initialCorridor)
  const [checks,setChecks]=useState<Check[]>([])
  const [source,setSource]=useState('')
  const [confirmed,setConfirmed]=useState(false)
  const [query,setQuery]=useState('')
  const [items,setItems]=useState<PlanRun[]>([])
  const [batch,setBatch]=useState<PlanRun[]>([])
  const [busy,setBusy]=useState(false)
  const [notice,setNotice]=useState('')
  const [error,setError]=useState('')
  const reviewRevision=('manual_corridor' in run)?(run as PlanRun&{manual_corridor?:{review_revision?:number}}).manual_corridor?.review_revision:undefined
  const target=options.find(x=>corridorKey(x)===chosen)
  const datedSeam=target?.source_id==='national-seam-repair'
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
  useEffect(()=>{setChecks([]);setConfirmed(false)},[chosen,batch])
  useEffect(()=>{if(datedSeam)setBatch([])},[datedSeam])
  async function perform(action:'apply'|'clear'|'preview'|'search'|'check'){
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
      if(!target&&action!=='clear')return
      if(action==='check'){
        const result=await invoke<{reports:Check[]}>('national_corridor_override',{snapshot,
          request:{action:'check',targets,corridor_id:target!.id,version:target!.version}})
        setChecks(result.reports);setConfirmed(false)
        return
      }
      if(action==='apply'&&(!confirmed||checks.length!==targets.length||checks.some(r=>!r.ok)||!source.trim()))return
      await invoke('national_corridor_override',{snapshot,request:action==='clear'?
        reviewRevision?{action:'undo',targets,expected:{[run.id]:reviewRevision}}:{action,targets}:{action:'commit',corridor_id:target!.id,version:target!.version,targets,
          expected:Object.fromEntries(checks.map(r=>[r.id,r.revision])),source:source.trim()}})
      setChecks([]);setConfirmed(false)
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
      {'manual_corridor' in run&&<button className="secondary compact" disabled={busy} onClick={()=>void perform('clear')} >撤销运行覆盖</button>}
    </div>
    {datedSeam?<p className="corridor-hint">此接缝修订限定当前运行实例和运营日。</p>:<details><summary>手动加入同日其他车次（已勾选 {batch.length}）</summary>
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
    </details>}
    <div className="repair-values">
      <div><b>原值</b><span>{run.corridor??'缺完整径路'}</span></div>
      <div><b>草稿值</b><span>{target?target.name+' · v'+target.version:'尚未选通道'}</span></div>
      <div><b>修改影响</b><span>{run.day} · {1+batch.length} 个实例</span></div>
    </div>
    <label>修复证据<input value={source} onChange={e=>setSource(e.target.value)}/></label>
    <button className="secondary compact" disabled={busy||!target} onClick={()=>void perform('check')}>
      {batch.length?'预检手动勾选的实例':'验证本车整趟径路'}
    </button>
    {!!checks.length&&<div><b>验证通过 {checks.filter(x=>x.ok).length} / {checks.length}</b>
      {checks.map(x=><p key={x.id}><code>{x.id}</code> · {x.ok?'通过未应用':x.error}
        {x.ok&&<small>{x.checks?.join(' · ')}</small>}</p>)}
      <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>确认对勾选实例应用</label>
    </div>}
    <button className="primary compact" disabled={busy||!target||!source.trim()||!confirmed||checks.length!==1+batch.length||checks.some(x=>!x.ok)}
      onClick={()=>void perform('apply')}>应用已通过验证的径路</button>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="error-text">{error}</p>}
  </details>
}
