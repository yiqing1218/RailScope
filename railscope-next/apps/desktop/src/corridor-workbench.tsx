import { t } from './i18n'
import { useEffect, useRef, useState, type SelectHTMLAttributes } from 'react'
import type { Geometry } from 'geojson'
import { api, type Entity, type Summary } from './api'
import { replaceAnchor, replaceLine } from './corridor-draft'
import { corridorKey, describeError, opsApi, type ControlPoint, type ControlStep, type Corridor, type CorridorPreview } from './operations-api'

type Props={
  snapshot:string; mode:'rail'|'metro'; corridors:Corridor[]; selection?:Entity; prefill?:{start?:Summary;end?:Summary}; current?:Corridor;
  setCurrent:(corridor?:Corridor)=>void; execute:(task:()=>Promise<unknown>,message?:string,refresh?:boolean)=>Promise<void>;
  busy:boolean; dirty:(value:boolean)=>void; show:(shape:Geometry|null)=>void; locate:(point:[number,number])=>void;
  isDirty:boolean; onUseSaved?:(value:Corridor)=>void;
}
type Choice = {id:string;name:string}
const row=():ControlStep=>({node_id:'',line_id:null,via_edge:null})

export function ControlCorridorEditor({snapshot,mode,corridors,selection,prefill,current,setCurrent,execute,busy,dirty,show,locate,isDirty,onUseSaved}:Props){
  const [name,setName]=useState('')
  const [catalogQuery,setCatalogQuery]=useState('')
  const [strict,setStrict]=useState(false)
  const [steps,setSteps]=useState<ControlStep[]>(()=>[row(),row()])
  const [labels,setLabels]=useState<Record<string,string>>({})
  const [source,setSource]=useState<Partial<Record<number,Summary>>>({})
  const [preview,setPreview]=useState<CorridorPreview>()

  const invalidate=()=>{setPreview(undefined);show(null);dirty(true)}
  const setStep=(i:number,value:Partial<ControlStep>)=>{
    setSteps(old=>old.map((step,index)=>index===i?{...step,...value}:step));invalidate()
  }
  const choosePoint=(i:number,point:ControlPoint)=>{
    setLabels(old=>({...old,[point.id]:point.name}))
    if(steps[i].node_id===point.id)return
    setSteps(old=>replaceAnchor(old,i,point.id))
    setSource(old=>Object.fromEntries(Object.entries(old).filter(([index])=>Number(index)!==i)))
    invalidate()
    locate(point.point)
  }
  const chooseLine=(i:number,id:string)=>{
    if((steps[i].line_id??'')===id)return
    setSteps(old=>replaceLine(old,i,id))
    invalidate()
  }
  const changeRows=(next:ControlStep[])=>{
    setSource({});setSteps(next.map((step,i)=>i===next.length-1?{...step,line_id:null,via_edge:null}:step));invalidate()
  }
  function usePreview(value:CorridorPreview, existing?:Corridor){
    const plan=existing?.id?{...value.corridor,id:existing.id,version:existing.version,current_version:existing.current_version}:value.corridor
    setCurrent(plan);setPreview({...value,corridor:plan});setName(plan.name);show(value.geometry)
  }
  function reset(){setName('');setSteps([row(),row()]);setSource({});setPreview(undefined);setCurrent(undefined);show(null);dirty(false)}

  useEffect(()=>{
    if(!prefill)return
    reset()
    const start=prefill.start
    setSource({...(start&&{0:start}),...(prefill.end&&{1:prefill.end})})
    if(start)setName(t("{0}出发", start.name))
    dirty(false)
  },[prefill])

  useEffect(()=>{if(current?.id&&!prefill)load(corridorKey(current))},[])

  function load(key:string){
    if(isDirty&&!window.confirm(t("以所选对象替换通道草稿？")))return
    const found=corridors.find(item=>corridorKey(item)===key)??(current&&corridorKey(current)===key?current:undefined)
    if(!found){reset();return}
    void execute(async()=>{
      const value=await opsApi.corridorQuery<CorridorPreview>(snapshot,'preview',{corridor:found})
      setSteps(found.intent?.length?found.intent:[row(),row()]);setSource({});usePreview(value,found)
      setStrict(found.resolution_mode==='strict_unique');dirty(false)
    },undefined,false)
  }

  function save(){
    if(!preview)return
    void execute(async()=>{
      const saved=await opsApi.saveCorridor(snapshot,{...preview.corridor,name})
      setCurrent(saved);setPreview({...preview,corridor:saved});dirty(false)
    },t("已保存通道版本"))
  }

  function download(){
    if(!current?.id)return
    const href=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)],{type:'application/json'}))
    const a=document.createElement('a');a.href=href;a.download='railscope-corridor.json';a.click();window.setTimeout(()=>URL.revokeObjectURL(href),1000)
  }

  const work=<div className="ops-pane corridor-form">
    <div className="corridor-work-title">
      <strong>{t("端点与线路编排")}</strong>
      <span>{current?.source_id.startsWith('legacy-import:')?current.source_id.slice(14):t("连续有向物理轨道")}</span>
    </div>
    <div className="ops-actions">
      <button className="secondary compact" onClick={()=>{if(window.confirm(t("清除当前通道草稿？")))reset()}}>{t("新建／清空草稿")}</button>
      <button className="secondary compact" disabled={!preview||busy} onClick={()=>{
        if(!preview)return
        usePreview({...preview,corridor:{...preview.corridor,id:'',version:0,current_version:undefined,name:t("{0} · 副本", name)}});dirty(true)
      }}>{t("复制")}</button>
      <button className="secondary compact" disabled={!preview||busy} onClick={()=>void execute(async()=>{
        const value=await opsApi.corridorQuery<CorridorPreview>(snapshot,'reverse',{corridor:preview!.corridor})
        setSteps(value.corridor.intent?.length?value.corridor.intent:[row(),row()]);setSource({});usePreview(value);dirty(true)
      },t("反向候选通过方向与连通性校验"),false)}>{t("反向候选")}</button>
    </div>
    {onUseSaved&&<div className="corridor-flow corridor-flow--engine">
      <span>01 · 编排</span><span>02 · 校验并保存</span><span>03 · 返回车次</span>
    </div>}
    <label>{t("通道名称")}<input value={name} onChange={e=>{setName(e.target.value);dirty(true)}}/></label>
    <div className="ops-fields two">
      <label>{t("解析方式")}<select value={strict?'strict':'reference'} onChange={e=>{setStrict(e.target.value==='strict');invalidate()}}>
        <option value="reference">{t("自动参考")}</option><option value="strict">{t("严格唯一")}</option>
      </select></label>
    </div>
    <p className="muted">{t("下一行自动使用上一行的终点。鼠标滚轮可在已聚焦的线路或端点列表中切换。")}</p>
    <div className="corridor-columns"><span>{t("起点／换线端点")}</span><span>{t("接轨线路")}</span><span>{t("沿线可达端点")}</span></div>
    {steps.map((step,i)=><fieldset key={i} className="control-step"><legend>{i===0?t("起点"):i===steps.length-1?t("终点"):t("途经控制点 {0}", i)}</legend>
      <div className="control-table-row"><div className="control-endpoint">
        {i===0||(!step.node_id&&!!source[i])?<ControlPicker key={snapshot} snapshot={snapshot} pointId={step.node_id}
          name={labels[step.node_id]} initial={source[i]} selection={selection} onPick={point=>choosePoint(i,point)}/>:
          <strong className="control-selected" title={step.node_id}>
            {step.node_id?labels[step.node_id]??step.node_id:t("等待上一行选择端点")}
          </strong>}
      </div>
      {i<steps.length-1&&<LegPicker snapshot={snapshot} mode={mode} step={step} next={steps[i+1]}
        nextName={labels[steps[i+1].node_id]} setLine={id=>chooseLine(i,id)}
        choose={point=>choosePoint(i+1,point)} setVia={value=>setStep(i,{via_edge:value||null})}/>}
      </div>
      <details className="control-advanced"><summary>{t("调整此行")}</summary>
        {i>0&&<ControlPicker snapshot={snapshot} pointId={step.node_id} name={labels[step.node_id]}
          selection={selection} onPick={point=>choosePoint(i,point)}/>}
        <div className="ops-actions">
          <button className="secondary compact" disabled={steps.length>=18||i===steps.length-1} onClick={()=>{
            const next=[...steps.slice(0,i+1),row(),...steps.slice(i+1)]
            next[i]={...next[i],via_edge:null}
            changeRows(next)
          }}>{t("在后插入")}</button>
          <button className="secondary compact" disabled={steps.length<=2||i===0||i===steps.length-1} onClick={()=>{
            const next=steps.filter((_,n)=>n!==i)
            next[i-1]={...next[i-1],line_id:null,via_edge:null}
            changeRows(next)
          }}>{t("移除此行")}</button>
        </div>
      </details>
    </fieldset>)}
    <button className="secondary compact" disabled={steps.length>=18} onClick={()=>changeRows([...steps,row()])}>{t("添加下一段")}</button>
    <div className="ops-actions">
      <button className="secondary" disabled={busy||!name.trim()||steps.some((step,i)=>!step.node_id||i<steps.length-1&&!step.line_id)} onClick={()=>void execute(async()=>{
        const value=await opsApi.corridorQuery<CorridorPreview>(snapshot,'resolve',{name,mode,steps,strict})
        usePreview(value,current);dirty(true)
      },t("已显示校验通过的拓扑参考路径"),false)}>{t("校验并预览")}</button>
      <button className="primary" disabled={!preview||busy||!name.trim()||current?.current_version===false} onClick={save}>{t("保存通道版本")}</button>
      <button className="secondary compact" disabled={!current?.id||busy||current.current_version===false} onClick={()=>{
        if(current?.id&&window.confirm(t("归档此通道？已引用它的车次将保留现有版本。")))void execute(async()=>{await opsApi.archiveCorridor(snapshot,current.id);reset()},t("已归档通道"))
      }}>{t("归档")}</button>
    </div>
    {onUseSaved&&current?.id&&!isDirty&&preview&&<div className="corridor-flow-next">
      <p>已保存 · v{current.version}。返回车次后由你决定是否应用。</p>
      <button className="primary compact" disabled={busy} onClick={()=>onUseSaved(current)}>返回车次，查看应用选项</button>
    </div>}
    <details><summary>{t("通道文件")}</summary><div className="ops-actions">
      <button className="secondary compact" disabled={!current?.id} onClick={download}>{t("导出通道")}</button>
      <input aria-label={t("导入通道 JSON")} type="file" accept=".json" onChange={e=>{
        const file=e.target.files?.[0];e.target.value='';if(!file)return
        void execute(async()=>{
          if(file.size>4*1024*1024)throw new Error(t("通道文件超过 4 MiB"))
          const input=JSON.parse(await file.text())
          const value=await opsApi.corridorQuery<CorridorPreview>(snapshot,'preview',{corridor:{...input,id:'',version:0}})
          setSteps(input.intent?.length?input.intent:[row(),row()]);setSource({});usePreview(value);dirty(true)
        },t("导入草稿已校验，请确认后保存"),false)
      }}/>
    </div></details>
  </div>
  return <div className="ops-pane corridor-library">
    <label>{t("检索共享通道")}<input value={catalogQuery} onChange={e=>setCatalogQuery(e.target.value)} placeholder={t("名称、端点或通道 ID")}/></label>
    <label>{t("当前通道")}<select value={current?.id?corridorKey(current):''} onChange={e=>load(e.target.value)}>
      <option value="">{t("新建通道")}</option>{corridors.filter(item=>item.id===current?.id||
        [item.name,item.id,item.origin_node_id,item.destination_node_id,item.source_id].some(value=>value.toLowerCase().includes(catalogQuery.trim().toLowerCase())))
        .map(item=><option key={corridorKey(item)} value={corridorKey(item)}>{item.name} · v{item.version}</option>)}
    </select></label>
    {work}
  </div>
}

function ControlPicker({snapshot,pointId,name,initial,selection,onPick}:{snapshot:string;pointId:string;name?:string;initial?:Summary;selection?:Summary;onPick:(point:ControlPoint)=>void}){
  const [term,setTerm]=useState('')
  const [matches,setMatches]=useState<Summary[]>([])
  const [controls,setControls]=useState<ControlPoint[]>([])
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [label,setLabel]=useState('')
  async function pick(item:Summary){
    setLabel(item.name);setError('');setControls([]);setBusy(true)
    try {
      const reply=await opsApi.corridorQuery<ControlPoint[]>(snapshot,'controls',{id:item.id})
      setControls(reply)
      if(!reply.length)setError(t("该对象缺少可确认的轨道控制端点。可在地图中选取明确的物理边。"))
    }catch(error){setError(describeError(error))}finally{setBusy(false)}
  }
  useEffect(()=>{if(initial)void pick(initial)},[initial?.id])
  return <>
    <small className="control-selected" title={pointId}>{pointId?name??pointId:label||t("尚未指定物理控制端点")}</small>
    <div className="ops-inline"><input aria-label={t("搜索控制端点")} placeholder={t("车站、线路所或稳定 ID")} value={term} onChange={e=>setTerm(e.target.value)}
      onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();void search()}}}/>
      <button className="secondary compact" disabled={!term.trim()||busy} onClick={()=>void search()}>{t("查找")}</button></div>
    {matches.length>0&&<select aria-label={t("匹配对象")} value="" onChange={e=>{
      const found=matches.find(item=>item.id===e.target.value);if(found)void pick(found)
    }}><option value="">{t("选择来源对象…")}</option>{matches.map(item=><option value={item.id} key={item.id}>{item.name} · {item.bounds.slice(0,2).map(n=>n.toFixed(2)).join(', ')} · {item.id.slice(0,8)}</option>)}</select>}
    <button className="secondary compact" disabled={busy||!selection||!['rail','metro','station','facility'].includes(selection.kind)}
      onClick={()=>{if(selection)void pick(selection)}}>{t("从地图读取选中对象")}</button>
    {!!controls.length&&<select aria-label={t("明确路径锚点")} value={controls.some(item=>item.id===pointId)?pointId:''} onChange={e=>{
      const found=controls.find(item=>item.id===e.target.value);if(found)onPick(found)
    }}><option value="">{t("选择明确路径锚点…")}</option>{controls.map(item=><option key={item.id} value={item.id}>{item.name} · {item.evidence==='nearby_track_reference'?t("邻近轨道参考 {0} m",item.meters?.toFixed(0)):item.point.map(n=>n.toFixed(4)).join(', ')}</option>)}</select>}
    {error&&<p className="error-text" role="alert">{error}</p>}
  </>

  async function search(){
    setBusy(true);setError('')
    try {
      const query=term.trim()
      if(/^[a-f\d-]{36}$/i.test(query)){
        const reply=await opsApi.corridorQuery<ControlPoint[]>(snapshot,'controls',{id:query})
        setMatches([]);setControls(reply)
        if(!reply.length)setError(t("找不到当前快照的控制端点"))
      }else{
        const reply=await api.page(snapshot,{query})
        const items=reply.items.filter(item=>['rail','metro','station','facility'].includes(item.kind))
        setMatches(items)
        if(!items.length)setError(t("找不到匹配的车站或轨道对象"))
      }
    }catch(error){setError(describeError(error))}finally{setBusy(false)}
  }
}

function WheelSelect({value,onValue,...props}:Omit<SelectHTMLAttributes<HTMLSelectElement>,'onChange'> & {
  onValue:(value:string)=>void
}){
  const ref=useRef<HTMLSelectElement>(null)
  useEffect(()=>{
    const select=ref.current
    if(!select)return
    const wheel=(event:WheelEvent)=>{
      if(document.activeElement!==select||select.disabled||!event.deltaY)return
      const direction=Math.sign(event.deltaY)
      const options=Array.from(select.options)
      for(let index=select.selectedIndex+direction;index>=0&&index<options.length;index+=direction){
        const option=options[index]
        if(!option.disabled&&option.value){
          event.preventDefault()
          onValue(option.value)
          break
        }
      }
    }
    select.addEventListener('wheel',wheel,{passive:false})
    return ()=>select.removeEventListener('wheel',wheel)
  },[onValue])
  return <select {...props} value={value} ref={ref} onChange={event=>onValue(event.target.value)}/>
}

function LegPicker({snapshot,mode,step,next,nextName,setLine,choose,setVia}:{
  snapshot:string;mode:string;step:ControlStep;next:ControlStep;nextName?:string
  setLine:(id:string)=>void;choose:(point:ControlPoint)=>void;setVia:(id:string)=>void
}){
  const [lines,setLines]=useState<Choice[]>()
  const [ends,setEnds]=useState<ControlPoint[]>()
  const [lineError,setLineError]=useState('')
  const [endError,setEndError]=useState('')
  const [query,setQuery]=useState('')
  useEffect(()=>{
    let stale=false
    setLines(undefined);setLineError('')
    if(step.node_id)void opsApi.corridorQuery<Choice[]>(snapshot,'lines',{node:step.node_id,mode}).then(list=>{
      if(!stale)setLines(list)
    }).catch(error=>{if(!stale)setLineError(describeError(error))})
    return ()=>{stale=true}
  },[snapshot,mode,step.node_id])
  useEffect(()=>{
    let stale=false
    setEnds(undefined);setEndError('');setQuery('')
    if(step.node_id&&step.line_id)void opsApi.corridorQuery<ControlPoint[]>(snapshot,'destinations',{
      node:step.node_id,line:step.line_id,mode,
    }).then(list=>{if(!stale)setEnds(list)}).catch(error=>{if(!stale)setEndError(describeError(error))})
    return ()=>{stale=true}
  },[snapshot,mode,step.node_id,step.line_id])
  const matches=ends?.filter(item=>`${item.name} ${item.id}`.toLowerCase().includes(query.toLowerCase()))??[]
  const lineStatus=lineError||(!step.node_id?'':!lines?t("正在查询接轨线路…"):!lines.length?t("该方向没有可用接轨线路"):'')
  const endStatus=endError||(!step.line_id?'':!ends?t("正在查询可达端点…"):!ends.length?t("该线路没有可达的下一控制端点"):'')
  return <>
    <div className="control-line">
      <WheelSelect aria-label={t("驶向下一端点的线路")} value={step.line_id??''} disabled={!step.node_id||!lines?.length} onValue={setLine}>
        <option value="">{t("选择接轨线路")}</option>
        {step.line_id&&!lines?.some(item=>item.id===step.line_id)&&<option value={step.line_id}>{step.line_id}</option>}
        {lines?.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
      </WheelSelect>
      {lineStatus&&<small role={lineError?'alert':'status'}>{lineStatus}</small>}
      <details><summary>{t("指定物理区段")}</summary><label>{t("区段 ID")}<input value={step.via_edge??''} onChange={e=>setVia(e.target.value.trim())}/></label></details>
    </div>
    <div className="control-next">
      <WheelSelect aria-label={t("可达的下一端点")} value={next.node_id} disabled={!step.line_id||!ends?.length} onValue={id=>{
        const found=ends?.find(item=>item.id===id);if(found)choose(found)
      }}>
        <option value="">{t("选择下一端点")}</option>
        {next.node_id&&!matches.some(item=>item.id===next.node_id)&&<option value={next.node_id}>{nextName??next.node_id}</option>}
        {matches.map(item=><option key={item.id} value={item.id}>{item.name} · {((item.meters??0)/1000).toFixed(2)} km</option>)}
      </WheelSelect>
      {!!ends?.length&&<input aria-label={t("筛选可达端点")} placeholder={t("筛选 {0} 个可达端点",ends.length)} value={query} onChange={e=>setQuery(e.target.value)}/>}
      {endStatus&&<small role={endError?'alert':'status'}>{endStatus}</small>}
    </div>
  </>
}
