import {useRef,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {describeError,type ControlPoint} from './operations-api'

type Place={id:string;name:string;kind:'station'|'junction';point:[number,number]}
type Port=ControlPoint&{nearby:boolean;line_matches:boolean;edges:number}
type PortList={place:string;options:Port[];preferred:Port|null}
const search=<T,>(snapshot:string,query:Record<string,unknown>)=>
  invoke<T>('national_repair',{snapshot,request:{action:'ports',query}})

/** The human chooses a place. Only that place's eligible ports are then read. */
export function NamedPortPicker({snapshot,line,role,initial,placeId,onPick}:{
  snapshot:string;line?:string|null;role:'departure'|'arrival';initial?:string;placeId?:string|null;onPick:(c:ControlPoint)=>void
}){
  const [name,setName]=useState(initial??'')
  const [places,setPlaces]=useState<Place[]>([])
  const [ports,setPorts]=useState<PortList>()
  const [busy,setBusy]=useState(false)
  const [expanded,setExpanded]=useState(false)
  const [status,setStatus]=useState('')
  const serial=useRef(0)
  async function find(){
    const q=name.trim();if(!q)return
    const n=++serial.current
    setBusy(true);setStatus('');setPorts(undefined);setPlaces([])
    try{
      const list=await search<Place[]>(snapshot,{operation:'search_places',name:q})
      if(n!==serial.current)return
      setPlaces(list);if(!list.length)setStatus('没找到符合名称的铁路车站或线路所，请缩短名称重试。')
    }catch(e){if(n===serial.current)setStatus(describeError(e))}
    finally{if(n===serial.current)setBusy(false)}
  }
  async function load(id:string){
    const n=++serial.current
    setBusy(true);setStatus('');setPorts(undefined);setExpanded(false)
    try{
      const list=await search<PortList>(snapshot,{operation:'place_ports',id,departure:role==='departure',line:line||null})
      if(n!==serial.current)return
      setPorts(list)
      if(list.preferred){
        onPick(list.preferred)
        setStatus('已匹配一个来源明确的端口；仍需校验接续和时刻。')
      }else if(!list.options.length){
        setStatus('该处没有可用轨道端口。请展开手动走行节点，或在地图上选择确切股道。')
      }else setStatus('有 '+list.options.length+' 个内部端口，请展开确认。')
    }catch(e){if(n===serial.current)setStatus(describeError(e))}
    finally{if(n===serial.current)setBusy(false)}
  }
  return <div className="named-port-picker">
    <div className="ops-inline">
      <input aria-label="按名称找车站或线路所" placeholder="输入车站或线路所名称" value={name} onChange={e=>{
        serial.current++;setBusy(false);setName(e.target.value);setPlaces([]);setPorts(undefined);setStatus('')
      }} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();void find()}}}/>
      <button type="button" className="secondary compact" disabled={busy||!name.trim()} onClick={()=>void find()}>查名称</button>
      {placeId&&<button type="button" className="secondary compact" disabled={busy} onClick={()=>void load(placeId)}>匹配 {initial||'本车停站'} 端口</button>}
    </div>
    {!!places.length&&<select aria-label="选择车站或线路所" value="" onChange={e=>{if(e.target.value)void load(e.target.value)}}>
      <option value="">选择车站／线路所</option>
      {places.map(p=><option key={p.id} value={p.id}>{p.name}{p.kind==='station'?' · 车站':' · 线路所'}</option>)}
    </select>}
    {busy&&<small role="status">正在核对所选对象…</small>}
    {status&&<small role="status">{status}</small>}
    {!!ports?.options.length&&<details open={expanded} onToggle={e=>setExpanded(e.currentTarget.open)}>
      <summary>{ports.place} · 内部股道与方向候选（{ports.options.length}）</summary>
      <select aria-label="选择站内或线路所端口" value="" onChange={e=>{
        const hit=ports.options.find(p=>p.id===e.target.value);if(hit)onPick(hit)
      }}><option value="">选择内部端口</option>
        {ports.options.map((p,i)=><option key={p.id} value={p.id}>
          端口 {i+1} · {p.line_matches?'可接所选线路 · ':''}{p.nearby?'附近轨道，待核验':'有来源关联'}{p.meters!=null?' · '+Math.round(p.meters)+' m':''}
        </option>)}
      </select>
      <small>不靠编号猜股道；仍须预览地图库的接续结果。</small>
    </details>}
  </div>
}
