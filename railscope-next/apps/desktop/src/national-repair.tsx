import {useEffect,useMemo,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {ClipboardList,Crosshair,GitPullRequest,Search} from 'lucide-react'
import type {Geometry} from 'geojson'
import type {SeamDiagnosis} from './corridor-local'
import type {PlanDetail} from './research-data'

export type RepairLine={id:string;name:string}
type Station=[name:string,id:string|null,x:number|null,y:number|null,match:string]
type Run={id:string;code:string;day:string;origin:string;destination:string;seq:number|null;applied:boolean;revision?:number;source:[string|null,string|null,string|null]}
type Issue={key:string;reason:string;archived?:boolean;source:string;from?:string;to?:string;via?:string;from_station?:Station;to_station?:Station;via_station?:Station;evidence?:unknown;runs:Run[]}
type Board={day:string;total:number;bound:number;affected:number;applied:number;audit:string;groups:Issue[]}
type Contact={node:string;point:[number,number]}
type Section={direction:string;sequence:number;next_sequence:number;tracks:string[];reason:string;points:Contact[]}
type LineResult={id:string;name:string;track_count:number;sections:Section[]}
type Choice={id:string;name:string;point:[number,number];source:string}
type Candidates={original:Station;choices:Choice[];coincident:{id:string;name:string;entity:string|null}[]}
const request=<T,>(snapshot:string,action:string,fields:Record<string,unknown>)=>invoke<T>('national_repair',{snapshot,request:{action,...fields}})

const kind:Record<string,string>={
  pending:'待诊断',pending_pair:'断点待定位', station_unbound:'站点绑定缺失', station_port_missing:'缺车站轨道证据',
  station_identity_review:'站点身份待核实', source_time_conflict:'运营日或时刻冲突',
  direction_constraints:'方向限制', transfer_incompatible:'站端接续失败',
  turn_constraints:'转接规则拒绝', connectivity_in_scope:'范围内无连接证据',
  search_budget:'搜索达到上限', spatial_window:'搜索窗口不足',
  local_candidate:'有局部候选', multiple_complete_references:'多条参考径路待选',
  station_track_evidence_insufficient:'站端证据不足', clock_speed_or_detour:'时刻或线路走向待核',
  ordered_pair_connected:'相邻轨段可按方向接续',line_contact_unconfirmed:'断点待定位',
  override:'存在运行覆盖记录',undone:'运行覆盖已撤销', schedule_speed:'时刻与走行条件不符',
}
const matchesRun=(r:Run,q:string)=>[r.id,r.code,r.origin,r.destination].some(x=>x.toUpperCase().includes(q))
const title=(x:Issue)=>[x.from_station?.[0],x.via_station?.[0],x.to_station?.[0]].filter(Boolean).join(' → ')||kind[x.reason]||x.reason
const state=(x:Issue)=>x.archived?'历史诊断':x.reason==='override'?'已应用':x.reason==='undone'?'已撤销':x.runs.some(r=>r.revision)?'有草稿':['pending','pending_pair'].includes(x.reason)?'待诊断':'待补证据'
const xy=(s?:Station|null):[number,number]|undefined=>s&&s[2]!=null&&s[3]!=null?[s[2],s[3]]:undefined
const fmt=(s:number|null)=>s==null?'—':(s>=86400?'次日 ':'')+String(Math.floor(s/3600)%24).padStart(2,'0')+':'+String(Math.floor(s/60)%60).padStart(2,'0')

export function NationalRepair({snapshot,day,line,detail,show,focus,chooseRun,edit,openLocal,refresh,selectedTrack}:{snapshot:string;day:string;line?:RepairLine;detail?:PlanDetail|null;
  show:(geometry:Geometry|null)=>void;focus:(points:[number,number][])=>void;chooseRun:(id:string)=>void;
  edit:(run:PlanDetail,from?:string,to?:string)=>void;openLocal:(id:string,index?:number,join?:boolean)=>void;refresh:number;selectedTrack?:string}){
  const [seam,setSeam]=useState<SeamDiagnosis>()
  useEffect(()=>{
    setSeam(undefined)
    if(!detail||detail.day!==day||detail.corridor)return
    let alive=true
    void request<SeamDiagnosis>(snapshot,'local',{query:{day,run:detail.id}}).then(value=>{if(alive)setSeam(value)}).catch(()=>{})
    return ()=>{alive=false}
  },[snapshot,day,detail?.id,detail?.corridor,refresh])
  const [board,setBoard]=useState<Board>()
  const [track,setTrack]=useState<LineResult>()
  const [query,setQuery]=useState('')
  const [filter,setFilter]=useState('')
  const [status,setStatus]=useState('')
  const [tab,setTab]=useState<'groups'|'line'|'train'>(detail?'train':'groups')
  const [selection,setSelection]=useState<{key:string;id:string}>()
  const [dir,setDir]=useState('relation_forward')
  const [broken,setBroken]=useState(true)
  const [limit,setLimit]=useState(36)
  const [message,setMessage]=useState('')
  const [boardRevision,bump]=useState(0)
  const [probe,setProbe]=useState<unknown>()
  const [station,setStation]=useState<Candidates>()
  const [edges,setEdges]=useState<string[]>([])
  const [pick,setPick]=useState('')
  const [note,setNote]=useState('')
  const [source,setSource]=useState('')
  const [saving,setSaving]=useState(false)
  useEffect(()=>{
    if(!day)return
    let alive=true
    setBoard(undefined)
    void request<Board>(snapshot,'board',{day}).then(v=>{if(alive)setBoard(v)})
      .catch(e=>{if(alive)setMessage(String(e))})
    return ()=>{alive=false}
  },[snapshot,day,refresh,boardRevision])
  useEffect(()=>{
    setTrack(undefined)
    if(!line)return
    setTab('line')
    let alive=true
    void request<LineResult>(snapshot,'line',{id:line.id}).then(v=>{if(alive)setTrack(v)})
      .catch(e=>{if(alive)setMessage(String(e))})
    return ()=>{alive=false}
  },[snapshot,line?.id])
  const term=query.trim().toUpperCase()
  const match=useMemo(()=>board?.groups.filter(issue=>{
    if(filter&&issue.reason!==filter||status&&state(issue)!==status)return false
    return !term||title(issue).toUpperCase().includes(term)||issue.runs.some(r=>matchesRun(r,term))
  })??[],[board,term,filter,status])
  useEffect(()=>{
    setSelection(undefined)
    setStation(undefined)
    setProbe(undefined)
    setMessage('')
  },[snapshot,day])
  const active=board?.groups.find(x=>x.key===selection?.key)
  const run=active?.runs.find(r=>r.id===selection?.id)
  const currentForRun=useMemo(()=>board?.groups.filter(x=>x.runs.some(r=>r.id===detail?.id))
    .sort((a,b)=>(a.runs.find(r=>r.id===detail?.id)?.seq??Infinity)-(b.runs.find(r=>r.id===detail?.id)?.seq??Infinity))??[],[board,detail?.id])
  const draw=(points:[number,number][])=>{
    show(points.length?{type:'MultiPoint',coordinates:points}:null)
    if(points.length)focus(points)
  }
  const select=(issue:Issue,id:string)=>{
    setSelection({key:issue.key,id});setEdges([]);setStation(undefined);setProbe(undefined);setPick('');setNote('');setSource('');setMessage('')
    chooseRun(id)
    const current=issue.runs.find(r=>r.id===id)
    if(current?.revision)void request<{source:string;proposed:{note?:string;choice?:Choice;edges?:string[]}}|null>(snapshot,'draft',{day:current.day,id,issue:issue.key})
      .then(v=>{if(v){setNote(v.proposed.note??'');setSource(v.source);setPick(v.proposed.choice?.id??'');setEdges(v.proposed.edges??[])}}).catch(e=>setMessage(String(e)))
    draw([xy(issue.from_station),xy(issue.to_station)].filter((p):p is [number,number]=>!!p))
    if(issue.reason.startsWith('station_')&&issue.from)void request<Candidates>(snapshot,'station',{id:issue.from})
      .then(setStation).catch(e=>setMessage(String(e)))
  }
  const types=[...new Set(board?.groups.map(x=>x.reason))]
  const sections=track?.sections.filter(s=>s.direction===dir&&(!broken||s.reason!=='ordered_pair_connected'))??[]
  const save=async()=>{
    if(!active||!run||active.archived||!source.trim()||(!pick&&!note.trim()&&edges.length!==2)||saving)return
    setSaving(true);setMessage('')
    try{
      const choice=station?.choices.find(x=>x.id===pick)
      await request(snapshot,'save',{day,id:run.id,issue:active.key,expected:run.revision??0,
        kind:choice?'station':edges.length===2?'topology':active.reason==='source_time_conflict'?'timetable':'evidence',
        source:source.trim(),original:station?.original??{issue:active.reason,from:active.from,to:active.to},
        proposed:{choice,edges,note:note.trim()}})
      setMessage('已保存独立草稿。该运行实例继续列在问题中。');bump(x=>x+1)
    }catch(e){setMessage(String(e))}finally{setSaving(false)}
  }
  return <div className="repair-workbench">
    <header className="repair-head"><span className="atlas-panel-icon"><ClipboardList size={18}/></span>
      <div><strong>问题诊断与修复</strong><small>{day||'选择运营日'} · 当前快照</small></div></header>
    {board&&<div className="repair-counts">
      <span><b>{board.groups.length}</b>问题组</span><span><b>{board.affected}</b>受影响实例</span>
      <span><b>{board.applied}</b>运行覆盖</span><span><b>{board.bound} / {board.total}</b>库内参考径路</span>
    </div>}
    {board?.audit==='stale'&&<p className="repair-note">台账拓扑版本不同，历史证据仅供查阅。</p>}
    {board?.audit==='other_day'&&<p className="repair-note">此运营日没有对应台账，列表按实时计划库显示待诊断记录。</p>}
    <nav className="atlas-segmented repair-nav" aria-label="诊断入口">
      <button aria-pressed={tab==='groups'} onClick={()=>{setTab('groups');setLimit(36)}}>共用缺口</button>
      <button aria-pressed={tab==='train'} onClick={()=>setTab('train')}>按车次查</button>
      {line&&<button aria-pressed={tab==='line'} onClick={()=>setTab('line')}>按线路查</button>}
    </nav>
    {tab==='groups'&&<>
      <div className="repair-tools">
        <label className="national-search"><Search size={14}/><input aria-label="筛选问题" placeholder="车次、车站或运行实例 ID" value={query} onChange={e=>{setLimit(36);setQuery(e.target.value)}}/></label>
        <select aria-label="问题类型" value={filter} onChange={e=>{setLimit(36);setFilter(e.target.value)}}><option value="">全部类型</option>{types.map(t=><option value={t} key={t}>{kind[t]??t}</option>)}</select>
        <select aria-label="处理状态" value={status} onChange={e=>{setLimit(36);setStatus(e.target.value)}}><option value="">全部状态</option>{['待诊断','待补证据','有草稿','已应用','已撤销','历史诊断'].map(t=><option key={t}>{t}</option>)}</select>
      </div>
      <div className="repair-list">{match.slice(0,limit).map(issue=>{
        const instances=term&&!title(issue).toUpperCase().includes(term)?issue.runs.filter(r=>matchesRun(r,term)):issue.runs
        return <details key={issue.key}>
        <summary><span><b>{title(issue)}</b><small>{kind[issue.reason]??issue.reason} · {state(issue)}</small></span><strong>{issue.runs.length}</strong></summary>
        {instances.slice(0,80).map(r=><button className="repair-instance" key={r.id} onClick={()=>select(issue,r.id)}>
          <b>{r.code||'资料记录'}</b><span>{r.origin} → {r.destination}</span><time>{r.day}</time></button>)}
        {instances.length>80&&<small>输入车次或运行实例 ID 可定位同组其余实例。</small>}
      </details>})}
      {!match.length&&<p className="atlas-empty">{board?'没有匹配的问题。':'正在读取计划与诊断…'}</p>}
      </div>
      {match.length>limit&&<button className="secondary compact" onClick={()=>setLimit(x=>x+36)}>更多 · {match.length} 组</button>}
    </>}
    {tab==='line'&&<div className="repair-line">
      <h3>{line?.name}</h3><p className="repair-note">按线路关系成员顺序检查轨段。正向与反向以关系记录为准，实际上下行待资料标定。</p>
      <div className="repair-tools"><select aria-label="线路检查方向" value={dir} onChange={e=>{setDir(e.target.value);setLimit(36)}}>
        <option value="relation_forward">关系正向</option><option value="relation_reverse">关系反向</option></select>
        <label><input type="checkbox" checked={broken} onChange={e=>setBroken(e.target.checked)}/>只看需核实区段</label></div>
      {!track&&<p className="atlas-empty">正在检查线路成员…</p>}
      {track&&!sections.length&&<p className="atlas-empty">{track.track_count?'此方向未检出相邻成员问题。':'缺运营轨道成员资料。'}</p>}
      {sections.slice(0,limit).map((s,i)=><details key={i}><summary>{s.sequence+1} → {s.next_sequence+1} · {kind[s.reason]}</summary>
        <ul>{s.tracks.map((id,i)=><li key={i}><code>{id}</code></li>)}</ul>
        <button className="secondary compact" onClick={()=>draw(s.points.map(p=>p.point))}><Crosshair size={14}/>定位轨道端点</button>
        <small>{s.points.map(p=>p.node).join(' · ')}</small>
      </details>)}
      {sections.length>limit&&<button className="secondary compact" onClick={()=>setLimit(x=>x+36)}>更多区段</button>}
      <h4>跨线与站场接续</h4><p className="repair-note">按运行实例检查到达与出发股道，线路成员的相邻关系仅用于本线检查。</p>
      <button className="secondary compact" onClick={()=>{setFilter('transfer_incompatible');setTab('groups')}}>查看站端接续问题</button>
    </div>}
    {tab==='train'&&(detail?<div className="repair-train">
      <div className="repair-tools"><b>{detail.display_code??detail.code}</b><time>{detail.day}</time>
        {currentForRun.length>0&&!seam&&detail.corridor&&<button className="secondary compact" onClick={()=>select(currentForRun[0],detail.id)}>定位第一个问题</button>}</div>
      {!detail.corridor&&<button className="local-first" onClick={()=>openLocal(detail.id,seam?.first?.index,seam?.first?.target==='join')}>
        <Crosshair size={16}/><span>{seam?.first?'首个已定位卡点 · '+seam.first.station:'打开当前车次接缝诊断'}<small>{seam?.first?.reason??'按本运营日、实例和快照核验'}</small></span></button>}
      {seam?.problems.filter(p=>p.status==='failed'||p.status==='separate').map(p=><button key={p.target+p.index} className="local-problem" data-state={p.status}
        onClick={()=>openLocal(detail.id,p.index,p.target==='join')}>{p.station} · {p.reason}</button>)}
      <table><thead><tr><th>停站</th><th>到达</th><th>停车</th><th>出发</th></tr></thead><tbody>{detail.stops.map(s=><tr key={s.seq} data-issue={currentForRun.some(x=>x.runs.find(r=>r.id===detail.id)?.seq===s.seq)}>
        <td>{s.name}</td><td>{fmt(s.arrival)}</td><td>{s.arrival!=null&&s.departure!=null?Math.max(0,s.departure-s.arrival)+' 秒':'—'}</td><td>{fmt(s.departure)}</td>
      </tr>)}</tbody></table>
      {detail.identity_events?.map((e,i)=><p key={i}>{e.kind==='direction_change'?'换向':'途中变号'} · 第 {e.seq+1} 站</p>)}
      {detail.corridor&&!currentForRun.length&&<p className="repair-note">此实例已有参考径路，当前无诊断问题。</p>}
      {currentForRun.map(x=><button className="repair-instance" key={x.key} onClick={()=>select(x,detail.id)}><b>{kind[x.reason]??x.reason}</b><span>{title(x)}</span></button>)}
    </div>:<p className="atlas-empty">从左栏选择车次，或在共用缺口中展开运行实例。</p>)}
    {active&&run&&<section className="repair-detail" aria-label="问题详情">
      <h3>{run.code||'资料记录'} · {title(active)}</h3><small>{run.day} · {active.source} · {kind[active.reason]??active.reason}</small>
      <small><code>{run.id}</code>{run.source[0]&&' · '+run.source[0]}{run.source[2]&&' · '+run.source[2]}</small>
      <div className="repair-values">
        <div><b>原值</b><span>{station?station.original[0]:title(active)}</span>{station&&xy(station.original)&&<code>{xy(station.original)?.join(', ')}</code>}</div>
        <div><b>草稿值</b><span>{station?.choices.find(x=>x.id===pick)?.name||note||'尚未设置'}</span></div>
        <div><b>修改影响</b><span>当前实例 {run.code} · {run.day}</span><small>同组 {active.runs.length} 趟</small></div>
      </div>
      {station?.coincident.map(x=><p className="repair-note" key={x.id}>原坐标与 {x.name} 重合 · {x.entity??x.id}</p>)}
      {station&&!station.choices.length&&<p className="repair-note">没有同名的国铁站候选，需补站场或轨道绑定证据。</p>}
      {!!station?.choices.length&&<select aria-label="国铁站实体候选" value={pick} onChange={e=>{
        setPick(e.target.value)
        const point=station.choices.find(x=>x.id===e.target.value)?.point
        draw([xy(station.original),point].filter((p):p is [number,number]=>!!p))
      }}><option value="">选择站实体作为草稿</option>{station.choices.map(x=><option value={x.id} key={x.id}>{x.name} · {x.source}</option>)}</select>}
      {probe!=null&&<details open><summary>当前实例复检结果</summary><pre>{JSON.stringify(probe,null,2)}</pre></details>}
      <details><summary>诊断证据与限制</summary><pre>{JSON.stringify(active.evidence??{},null,2)}</pre></details>
      {!active.archived&&<>
        <div className="repair-tools">
          {run.seq!=null&&<button className="secondary compact" onClick={()=>openLocal(run.id,Math.max(0,run.seq??0))}>定位到通道断点</button>}
          <button className="secondary compact" disabled={detail?.id!==run.id||!detail.stops[0]?.rail_id||!detail.stops.at(-1)?.rail_id} onClick={()=>detail&&edit(detail)}><GitPullRequest size={14}/>打开通道编排</button>
          <button className="secondary compact" disabled={detail?.id!==run.id||!active.from_station?.[1]||!active.to_station?.[1]}
            onClick={()=>detail&&edit(detail,active.from,active.to)}>编排问题区间</button>
          <button className="secondary compact" onClick={()=>setTab('train')}>查看逐站</button>
          <button className="secondary compact" onClick={()=>{
            setMessage('正在复查当前实例的区间与站端…')
            void request(snapshot,'probe',{day:run.day,id:run.id}).then(v=>{setProbe(v);setMessage('当前实例复查完成')}).catch(e=>setMessage(String(e)))
          }}>复检当前实例</button>
        </div>
        {!station&&<details><summary>记录现有轨道作为拓扑草稿</summary>
          <button className="secondary compact" disabled={!selectedTrack||edges.includes(selectedTrack)||edges.length>=2}
            onClick={()=>selectedTrack&&setEdges(old=>[...old,selectedTrack])}>记录地图所选轨道</button>
          {edges.map(id=><button key={id} className="secondary compact" onClick={()=>setEdges(old=>old.filter(x=>x!==id))}
            title="移出草稿">{id} ×</button>)}
          <p className="repair-note">在地图选择两条现有轨道后分别记录。此操作保存证据草稿。</p>
        </details>}
        <label>草稿说明<input value={note} onChange={e=>setNote(e.target.value)}/></label>
        <label>证据来源<input value={source} onChange={e=>setSource(e.target.value)}/></label>
        <button className="secondary compact" disabled={saving||!source.trim()||(!note.trim()&&!pick&&edges.length!==2)} onClick={()=>void save()}>保存待核实草稿</button>
      </>}
    </section>}
    {message&&<p role="status" className="repair-note">{message}</p>}
  </div>
}
