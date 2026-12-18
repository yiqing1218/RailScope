import {useEffect,useRef,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import type {FeatureCollection} from 'geojson'
import type {MapController} from './map'
import {describeError,opsApi} from './operations-api'

type Track=[string,boolean]
export type PortStep={node:string;line?:string;via?:Track;label?:string;offset?:number}
type Pt=[number,number]
type Choice={id:string;name:string;point:Pt;kind:string;source:string}
type RailLine={id:string;name:string}
type TrackInfo={id:string;name:string;source:string;tags:Record<string,unknown>;class:string;status:string;
  from:string;to:string;from_point?:Pt;to_point?:Pt;forward:boolean;reverse:boolean;lines:RailLine[];geometry:Pt[]}
type Candidate={tracks?:Track[];geometry:FeatureCollection;conflicts:{track:TrackInfo;forward:boolean}[]}
type Preview={direction:string;physical:string;scope:string;whole:string;use_evidence:string;
  alternative_search_limited?:boolean;variants:Candidate[];diagnostic?:Candidate}
const query=<T,>(snapshot:string,args:Record<string,unknown>)=>invoke<T>('national_repair',{snapshot,request:{action:'ports',query:args}})
const outcome:Record<string,string>={matched:'图包允许的走向（不等同于调度进路）', direction_conflict:'方向标签限制',classification_conflict:'轨道分类或生命周期限制',search_limit:'达到搜索预算，不能断定不通',unknown:'待核实'}
const state:Record<string,string>={connected:'有实体连通候选',no_shared_path:'未找到符合这些端点与转接约束的路径',unknown:'未判定'}
const idLabel=(t:PortStep)=>t.label??(t.node?t.node.slice(0,8):'未选')

export function PortCorridor({snapshot,from,to,controls,tracks,selectedTrack,map,previous,next,day,run,index,onEdit}:{
  snapshot:string;from:string;to:string;controls?:PortStep[];tracks:Track[];selectedTrack?:string;map?:MapController;
  day:string;run?:string;index:number;
  previous?:Track;next?:Track;onEdit:(controls:PortStep[],tracks:Track[])=>void
}){
  const [rail,setRail]=useState<TrackInfo>()
  const [nodes,setNodes]=useState<Choice[]>([])
  const [lines,setLines]=useState<RailLine[]>([])
  const [name,setName]=useState('')
  const [slot,setSlot]=useState(0)
  const [offset,setOffset]=useState('50')
  const [result,setResult]=useState<Preview>()
  const [shown,setShown]=useState(-1)
  const [message,setMessage]=useState('')
  const [pending,setPending]=useState(false)
  const [evidence,setEvidence]=useState('')
  const [effective,setEffective]=useState(day)
  const drafting=useRef(false)
  const generation=useRef(0)
  const draft=controls??[{node:from,label:from?'当前起点':undefined},{node:to,label:to?'当前终点':undefined}]
  const at=Math.min(slot,draft.length-1)

  useEffect(()=>{
    setRail(undefined)
    if(!selectedTrack)return
    let alive=true
    void query<TrackInfo>(snapshot,{operation:'track',id:selectedTrack})
       .then(t=>{if(alive)setRail(t)})
       .catch(e=>{if(alive)setMessage(describeError(e))})
    return ()=>{alive=false}
  },[snapshot,selectedTrack])

  useEffect(()=>{
    setLines([])
    const node=draft[at]?.node
    if(!node)return
    let alive=true
    void opsApi.corridorQuery<RailLine[]>(snapshot,'lines',{node,mode:'rail'}).then(v=>{if(alive)setLines(v)})
      .catch(()=>{if(alive)setLines([])})
    return ()=>{alive=false}
  },[snapshot,draft[at]?.node])

  function change(v:PortStep[]){
    generation.current++;setPending(false);setResult(undefined);setShown(-1);setMessage('')
    onEdit(v,[])
  }
  function update(step:PortStep,point?:Pt){
    change(draft.map((v,i)=>i===at?step:v))
    if(point){map?.setExact({type:'Point',coordinates:point});map?.fit([...point,...point],15)}
  }
  function show(candidate:Candidate,k:number){
    setShown(k);map?.setCorridorPath(null);map?.setSeamPreview(candidate.geometry)
    const pts=candidate.geometry.features.flatMap(item=>item.geometry.type==='LineString'&&item.properties?.role!=='context'?item.geometry.coordinates:[])
    if(pts.length){const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);map?.fit([Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)],15)}
  }
  async function lookup(){
    if(!name.trim())return
    setMessage('')
    try {
      const v=await query<Choice[]>(snapshot,{operation:'search_nodes',name});setNodes(v)
      if(!v.length)setMessage('没有与轨道共用真实节点的同名对象。可在地图选择股道后指定实际端口；系统不会按距离吸附线路所。')
    }catch(e){setMessage(describeError(e))}
  }
  async function preview(){
    if(draft.some(s=>!s.node)||pending)return
    const serial=++generation.current
    setPending(true);setMessage('')
    try{
      const v=await query<Preview>(snapshot,{operation:'preview',controls:draft,
        previous:draft[0].node===from?previous:undefined,next:draft.at(-1)?.node===to?next:undefined})
      if(serial!==generation.current)return
      setResult(v)
      if(v.diagnostic)show(v.diagnostic,-1)
      else if(v.variants[0])show(v.variants[0],0)
    }catch(e){if(serial===generation.current)setMessage(describeError(e))}
    finally{if(serial===generation.current)setPending(false)}
  }
  async function saveInfrastructure(){
    if(!result?.diagnostic?.conflicts.length||!run||!evidence.trim()||drafting.current)return
    drafting.current=true
    const issue='directed-port:'+index
    try {
      const old=await invoke<{revision:number}|null>('national_repair',{snapshot,request:{action:'draft',day,id:run,issue}})
      const conflicts=result.diagnostic.conflicts.map(({track,forward})=>({id:track.id,source:track.source,name:track.name,
        tags:track.tags,from:track.from,to:track.to,forward:track.forward,reverse:track.reverse,requested_direction:forward}))
      await invoke('national_repair',{snapshot,request:{action:'save',day,id:run,issue,kind:'evidence',source:evidence.trim(),
        expected:old?.revision??0,original:{conflicts},proposed:{scope:result.scope,controls:draft,effective_from:effective,
          state:'requires_independent_operating_evidence_and_impact_review',changes_graph:false}}})
      setMessage('独立的基础设施证据草稿已保存。未更改方向、未更新通道；后续仍需核查历史影响。')
    }catch(e){setMessage(describeError(e))}finally{drafting.current=false}
  }
  const groups=new Map<string, {track:TrackInfo;forward:boolean;fragments:string[]}>()
  for(const c of result?.diagnostic?.conflicts??[]){
    const key=JSON.stringify([c.track.source,c.forward,c.track.status,c.track.class,c.track.tags.oneway])
    const previous=groups.get(key)
    if(previous)previous.fragments.push(c.track.id)
    else groups.set(key,{...c,fragments:[c.track.id]})
  }
  return <details className="dossier-subsection port-corridor">
    <summary>有向端口编排 · 可在站内插入节点和线路</summary>
    <ol className="port-steps" aria-label="通道控制端点">
      {draft.map((s,i)=><li key={i}><button type="button" aria-current={i===at} className="secondary compact" onClick={()=>setSlot(i)}>
        {i+1}. {idLabel(s)}{s.via?(s.via[1]?' · 顺向出发':' · 逆源方向出发'):''}{s.line?' · 已限线路':''}{s.offset!=null?' · 轨内 '+Math.round(s.offset*100)+'%':''}
      </button>{i>0&&i<draft.length-1&&<button type="button" className="secondary compact" onClick={()=>{change(draft.filter((_,j)=>i!==j));setSlot(i-1)}}>移除此端点</button>}</li>)}
    </ol>
    <div className="local-actions">
      <button type="button" className="secondary compact" disabled={draft.length>=18} onClick={()=>{
        const insert=Math.min(at+1,draft.length-1);change([...draft.slice(0,insert),{node:''},...draft.slice(insert)]);setSlot(insert)
      }}>在此插入端点</button>
      <input aria-label="搜索实际图节点" value={name} onChange={e=>setName(e.target.value)} placeholder="线路所、站场或道岔名"/>
      <button type="button" className="secondary compact" onClick={()=>void lookup()}>查询图节点</button>
    </div>
    {!!nodes.length&&<label>第 {at+1} 个端点的搜索结果<select value="" onChange={e=>{
      const c=nodes.find(n=>n.id===e.target.value);if(c)update({node:c.id,label:c.name||c.kind},c.point)
    }}><option value="">选择已接轨的节点</option>{nodes.map(n=><option value={n.id} key={n.id}>{n.name||n.kind} · {n.source}</option>)}</select></label>}
    {rail&&<div className="port-track">
      <b>{rail.name||'未命名轨道'} · {rail.source}</b>
      <small>{rail.status} / {rail.class} · {rail.forward?'顺源方向可用':'顺源方向禁用'} · {rail.reverse?'逆源方向可用':'逆源方向禁用'}</small>
      <div className="local-actions">
        <button type="button" className="secondary compact" onClick={()=>update({node:rail.from,label:(rail.name||'轨道')+' · 源起端'},rail.from_point)}>用地图股道的源起端</button>
        <button type="button" className="secondary compact" onClick={()=>update({node:rail.to,label:(rail.name||'轨道')+' · 源终端'},rail.to_point)}>用地图股道的源终端</button>
        {at<draft.length-1&&[true,false].map(f=><button type="button" className="secondary compact" key={String(f)} onClick={()=>{
          const line=draft[at].line
          update({node:f?rail.from:rail.to,label:(rail.name||'轨道')+' · 出发端',line,via:[rail.id,f]},f?rail.from_point:rail.to_point)
        }}>固定此股道{f?'顺':'逆'}源方向</button>)}
      </div>
      {at>0&&at<draft.length-1&&<div className="local-actions">
        <label>源轨道内定位比例（%）<input type="number" min="1" max="99" value={offset} onChange={e=>setOffset(e.target.value)}/></label>
        {[true,false].map(f=><button type="button" className="secondary compact" key={String(f)}
          disabled={!(Number(offset)>0&&Number(offset)<100)} onClick={()=>{
          update({node:f?rail.from:rail.to,label:(rail.name||'轨道')+' · 定位点',
            line:draft[at-1].line,via:[rail.id,f],offset:Number(offset)/100},
            interiorPoint(rail.geometry,Number(offset)/100))
        }}>插入同轨定位点{f?'（顺源）':'（逆源）'}</button>)}
        <small>定位点只记录这条轨上的位置，不新建道岔、不改正式路径边界。</small>
      </div>}
      <small>方向与源轨道存储方向对应。禁用方向只做诊断，不会获得运营许可。</small>
    </div>}
    {at<draft.length-1&&<label>第 {at+1} 个端点驶向下一端点的线路<select value={draft[at].line??''} onChange={e=>update({...draft[at],line:e.target.value||undefined})}>
      <option value="">不限线路，仅使用真实有向拓扑</option>
      {[...new Map([...lines,...(rail?.lines??[])].map(l=>[l.id,l])).values()].map(l=><option value={l.id} key={l.id}>{l.name}</option>)}
    </select></label>}
    <div className="local-actions"><button type="button" className="secondary compact" disabled={pending||draft.some(s=>!s.node)} onClick={()=>void preview()}>
      {pending?'正在沿真实节点查找…':'查找并预览端口径路'}</button>
      {tracks.length>0&&controls&&<small>本行已经选取 {tracks.length} 段，仍须全程预览</small>}
    </div>
    {result&&<div className="local-preview" aria-label="端口校验结果">
      <div className="local-validation"><span>物理拓扑：{state[result.physical]}</span><span>方向/进路：{outcome[result.direction]}</span>
        <span>本车实际采用：未证实</span><span>整趟校验：请返回“预览并应用”</span></div>
      {result.alternative_search_limited&&<small>候选枚举有限，不保证已找出全部走法。</small>}
      {[...groups.values()].map(c=><details className="port-conflict" key={c.track.id}><summary>
        {c.track.name||'未命名轨道'} · {c.track.source} · 请求{c.forward?'顺':'逆'}源方向
        {c.track.tags.oneway!=null?' · oneway='+String(c.track.tags.oneway):''}
        {' · '+c.track.status+' / '+c.track.class}{c.fragments.length>1?' · '+c.fragments.length+' 个图包轨段':''}。仅诊断，不可选为正式候选。</summary>
        <ul>{c.fragments.map(e=><li key={e}><code>{e}</code></li>)}</ul>
      </details>)}
      {!!result.diagnostic?.conflicts.length&&run&&<details className="dossier-subsection">
        <summary>另存基础设施证据草稿 · 不更改轨道或径路</summary>
        <label>拟适用起日<input type="date" value={effective} onChange={e=>setEffective(e.target.value)}/></label>
        <label>证据或需核实的问题<input maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></label>
        <button type="button" className="secondary compact" disabled={!evidence.trim()||!effective} onClick={()=>void saveInfrastructure()}>提交为待核草稿</button>
      </details>}
      {result.variants.map((c,i)=><div className="local-actions" key={i}><button type="button" className="secondary compact" aria-pressed={i===shown} onClick={()=>show(c,i)}>在地图查看方案 {i+1}</button>
        <button type="button" className="secondary compact" onClick={()=>{if(c.tracks){onEdit(draft,c.tracks);show(c,i)}}}>选为本行草稿 · {c.tracks?.length} 段</button></div>)}
    </div>}
    {message&&<p role="status">{message}</p>}
  </details>
}


function interiorPoint(p:Pt[],offset:number):Pt|undefined {
  const lengths=p.slice(1).map((b,i)=>Math.hypot((b[0]-p[i][0])*Math.cos(b[1]*Math.PI/180),b[1]-p[i][1]))
  let remain=offset*lengths.reduce((a,b)=>a+b,0)
  for(let i=0;i<lengths.length;i++){
    const d=lengths[i]
    if(!d)continue
    if(remain<=d){const r=remain/d;return [p[i][0]+r*(p[i+1][0]-p[i][0]),p[i][1]+r*(p[i+1][1]-p[i][1])]}
    remain-=d
  }
  return p.at(-1)
}
