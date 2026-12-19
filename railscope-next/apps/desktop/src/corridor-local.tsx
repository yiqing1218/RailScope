import {useEffect,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {Crosshair,GitPullRequest} from 'lucide-react'
import type {Feature,Geometry} from 'geojson'
import type {MapController} from './map'
import {corridorKey,describeError,opsApi,type ControlPoint,type Corridor} from './operations-api'
import type {PlanDetail} from './research-data'
import type {RepairLine} from './national-repair'
import {PortCorridor,type PortStep} from './port-corridor'

type Track=[string,boolean]
type Patch={index:number;from:string;to:string;line:string;tracks:Track[];candidate?:string|null;controls?:PortStep[];map_scope?:string}
type Candidate={key:string;lines:string[];seconds:number;rejected:string|null;within_time:boolean;from_upstream:boolean;to_downstream:boolean;
  left_matches:number|null;right_matches:number|null;edge_count:number;track_ids:string[];departure:[string,boolean,number];arrival:[string,boolean,number];points:[number,number][]}
type Problem={index:number;target:'row'|'join';station:string;status:string;reason:string;kind:string}
export type SeamDiagnosis={first?:Problem;problems:Problem[];day:string;run:string;snapshot:string}
type Row=Patch&{status:string;reason:string;from_name:string;to_name:string;from_station:string|null;to_station:string|null;
  control_error?:string;port_edited?:boolean;candidate_options?:Candidate[];selected_candidate?:string;display_tracks:Track[];points:[number,number][];geometry:Geometry;original:Omit<Patch,'index'>;candidates:Track[][]}
type Join={index:number;station?:string;location?:string;kind?:string;left_count?:number;right_count?:number;local_pairs?:number;upstream_pairs?:number;pair_choices?:{left:string;right:string;upstream:boolean;downstream:boolean}[];rejected_reasons?:string[];status:string;reason:string|null;arrival?:string;departure?:string;points?:([number,number]|null)[]}
type Result=SeamDiagnosis&{name:string;graph_scope:string;draft_source:string;replay_revision:number;chain_complete:boolean;whole_verified:boolean;passenger_verified:boolean;search_limited:boolean;rows:Row[];joins:Join[];failed:number;clock_conflict:boolean;revision:number;
  changed:number[];edits:Patch[];ready:boolean;reference?:{id:string;version?:number;source:string;verification:string};publish_error?:string;published?:Corridor}
type Gap={from_id:string;to_id:string;from:string;to:string;profile:string;affected:number;runs:{id:string;code:string;index:number}[]}
type Library={corridors:Pick<Corridor,'id'|'version'|'name'>[];gaps:Gap[];published:{id:string;code:string;origin:string;destination:string;corridor:string}[]}
const profileNames:Record<string,string>={classic:'普速',mixed:'动车／城际',fast:'高速'}
const states:Record<string,string>={bound:'已接通',ok:'物理校验通过',failed:'未接通',unknown:'待核实',candidate:'参考候选',unverified:'尚未验证',separate:'时刻冲突'}
const query=<T,>(snapshot:string,args:Record<string,unknown>)=>invoke<T>('national_repair',{snapshot,request:{action:'local',query:args}})
const idPart=(x:string)=>x.slice(0,8)
const span=(a:number,b:number)=>a===b?'第 '+(a+1)+' 行':'第 '+(a+1)+'–'+(b+1)+' 行'
const routeRow=(row:Row)=>[row.from_name||idPart(row.from)||'起点',row.to_name||idPart(row.to)||'终点'].join(' → ')
const textTracks=(tracks:Track[])=>tracks.map(([id,dir])=>id+' '+(dir?'+':'−')).join('\n')

type Props={snapshot:string;day:string;line?:RepairLine;run?:PlanDetail|null;focus?:{run:string;index?:number;join?:boolean;tracks?:string[]};embedded?:boolean;
  chooseRun:(id:string,index?:number)=>void;map?:MapController;selectedTrack?:string;accepted:(corridor:Corridor)=>void}
export function LocalCorridorRepair({snapshot,day,line,run,focus,embedded,chooseRun,map,selectedTrack,accepted}:Props){
  const [library,setLibrary]=useState<Library>()
  const [version,setVersion]=useState('')
  const [result,setResult]=useState<Result>()
  const [edits,setEdits]=useState<Patch[]>([])
  const [windowRows,setWindow]=useState<[number,number]>()
  const [active,setActive]=useState<number>()
  const [source,setSource]=useState('')
  const [pending,setPending]=useState(false)
  const [stale,setStale]=useState(false)
  const [status,setStatus]=useState('')
  const [filterTrack,setFilterTrack]=useState(false)
  const [fold,setFold]=useState(true)
  const [activeJoin,setActiveJoin]=useState<number>()
  const [raw,setRaw]=useState<Record<number,string>>({})
  const activeRun=run&&run.day===day?run.id:undefined
  const origin=version||(activeRun&&run?.manual_corridor?corridorKey(run.manual_corridor):'')
  const showRows=(data:Result,index:number,join?:Join,selection=data.edits)=>{
    map?.setSeamPreview(null)
    if(join) {
      const left=data.rows[index],right=data.rows[index+1]
      const features:Feature[]=[]
      for(const [row,role] of [[left,'arrival'],[right,'departure']] as const) {
        const selected=selection.find(x=>x.index===row.index)?.candidate
        const candidates=row.candidate_options??[]
        for(const c of candidates.filter(c=>!c.rejected).slice(0,12)){
          if(c.points.length<2)continue
          const contact=role==='arrival'?c.points.at(-1)!:c.points[0]
          features.push({type:'Feature',properties:{role:selected&&selected!==c.key?'alternative':role},geometry:{type:'LineString',coordinates:c.points}})
          features.push({type:'Feature',properties:{role},geometry:{type:'Point',coordinates:contact}})
        }
      }
      map?.setCorridorPath(null)
      map?.setSeamPreview({type:'FeatureCollection',features})
    }
    const shapes=data.rows.slice(Math.max(0,index-1),index+2).flatMap(row=>
      row.geometry.type==='MultiLineString'?row.geometry.coordinates.map(coordinates=>({type:'LineString',coordinates} as Geometry)):[])
    if(!join&&shapes.length)map?.setCorridorPath({type:'GeometryCollection',geometries:shapes})
    else map?.setCorridorPath(null)
    const points=join?.points?.filter((p):p is [number,number]=>!!p)??data.rows[index]?.points??[]
    const fallback=run?.stops.slice(index,index+2).filter(s=>s.x!=null&&s.y!=null).map(s=>[s.x!,s.y!] as [number,number])??[]
    const markers=points.length?points:fallback
    map?.setExact(markers.length?{type:'MultiPoint',coordinates:markers}:null)
    if(markers.length){
      const x=markers.map(p=>p[0]),y=markers.map(p=>p[1])
      map?.fit([Math.min(...x),Math.min(...y),Math.max(...x),Math.max(...y)],join?.location==='station_only'?11.8:14)
    }
  }
  useEffect(()=>()=>{map?.setCorridorPath(null);map?.setExact(null);map?.setSeamPreview(null)},[map])
  useEffect(()=>{
    setVersion('');setLibrary(undefined);setResult(undefined);setActive(undefined)
    if(!line||!day)return
    let live=true
    void query<Library>(snapshot,{day,line:line.id}).then(x=>{if(live)setLibrary(x)})
      .catch(e=>{if(live)setStatus(describeError(e))})
    return ()=>{live=false}
  },[day,line?.id,snapshot])
  function args(){
    if(origin){
      const i=origin.lastIndexOf(':')
      return {day,line:line?.id,run:activeRun,origin:origin.slice(0,i),version:Number(origin.slice(i+1))}
    }
    return {day,line:line?.id,run:activeRun}
  }
  useEffect(()=>{
    setResult(undefined);setWindow(undefined);setActive(undefined);setEdits([]);setRaw({});setStale(false);setStatus('');setActiveJoin(undefined);setSource('')
    if(!day||(!origin&&!activeRun))return
    let live=true
    void query<Result>(snapshot,args()).then(data=>{
      if(!live)return
      setResult(data);setEdits(data.edits);setSource(data.draft_source??'');setFold(true)
      if(!embedded&&data.first){
        const idx=data.first.index,join=data.first.target==='join'?data.joins[idx]:undefined
        setActive(idx);setActiveJoin(join?.index);showRows(data,idx,join)
        if(join)setWindow([idx,idx+1])
      }
    }).catch(e=>{if(live)setStatus(describeError(e))})
    return ()=>{live=false}
  },[snapshot,day,origin,activeRun])
  useEffect(()=>{
    if(!result||focus?.run!==activeRun)return
    const edges=new Set(focus?.tracks??[])
    const matches=edges.size?result.rows.filter(row=>row.display_tracks.some(([id])=>edges.has(id))):[]
    const index=focus?.index??matches[0]?.index??result.first?.index??0
    if(!result.rows[index])return
    const join=focus?.join?result.joins[index]:undefined
    setActive(index);setActiveJoin(join?.index);setWindow(join&&result.rows[index+1]?[index,index+1]:[index,index])
    showRows(result,index,join)
  },[result?.run,focus?.index,focus?.join,focus?.tracks,activeRun])
  useEffect(()=>{
    if(active!=null){
      const row=document.getElementById('local-row-'+active),list=row?.closest('.local-rows')
      if(row&&list)list.scrollTop+=row.getBoundingClientRect().top-list.getBoundingClientRect().top
    }
  },[active,activeJoin,result?.run])
  function openRow(index:number,join?:Join){
    if(!result)return
    setActive(index);setActiveJoin(join?.index);setWindow(join?[index,index+1]:[index,index]);showRows(result,index,join)
  }
  function adjust(index:number, update:Partial<Patch>){
    if(!result||!windowRows||index<windowRows[0]||index>windowRows[1])return
    setEdits(old=>[...old.filter(x=>x.index!==index),{
      index,...result.rows[index].original,...old.find(x=>x.index===index),controls:undefined,map_scope:undefined,...update,
    }].sort((a,b)=>a.index-b.index))
    setStale(true)
  }
  async function preview(action:'preview'|'draft'|'publish', nextEdits=edits){
    if(!result||pending)return
    setPending(true);setStatus('')
    try {
      const next=await query<Result>(snapshot,{...args(),edits:nextEdits,expected:result.revision,expected_replay:result.replay_revision,source:source.trim()||(action==='draft'?'用户保存的未核验通道草稿':undefined),
        save:action==='draft',publish:action==='publish'})
      setResult(next);setEdits(next.edits);setStale(false)
      if(active!=null)showRows(next,active,activeJoin!=null?next.joins[activeJoin]:undefined)
      setStatus(action==='draft'?'已保存独立草稿，可继续修改其他断点。':action==='publish'?'已保存完整通道版本。应用前须核验本运营日整趟。':'预览完成')
      if(next.published)accepted(next.published)
    }catch(e){setStatus(describeError(e))}finally{setPending(false)}
  }
  return <section className={"local-corridor"+(embedded?" local-corridor-embedded":"")} aria-label="走行接缝诊断与局部修复">
    <h3><GitPullRequest size={18}/>{embedded?"修这一段":"走行接缝诊断与局部修复"}</h3>
    {line&&<div className="local-library"><b>{line.name} · {day}</b>
      <label>通道版本<select aria-label="通道版本选择" value={version} onChange={e=>{
        if(!stale||window.confirm('放弃当前未预览编辑并切换通道版本？'))setVersion(e.target.value)
      }}><option value="">选择通道版本或下方车次</option>
        {library?.corridors.map(item=><option key={corridorKey(item)} value={corridorKey(item)}>{item.name} · v{item.version}</option>)}
      </select></label>
      {library?.published.length?<details className="dossier-subsection">
        <summary>已接通车次 · {library.published.length}{library.published.length===60?'+':''}</summary>
        <div className="local-gap-list">
          {library.published.map(item=><button className="secondary compact" key={item.id} title={item.corridor} onClick={()=>{
            if(stale&&!window.confirm('放弃当前未预览编辑并切换实例？'))return
            setVersion('');chooseRun(item.id)
          }}>{item.code} · {item.origin} → {item.destination}</button>)}
        </div>
      </details>:null}
      <div className="local-gap-list">
        {library?.gaps.map(gap=><details key={gap.profile+gap.from_id+gap.to_id}>
          <summary><strong>待核实</strong><span>{gap.from} → {gap.to} · {profileNames[gap.profile]} · {gap.affected} 趟</span></summary>
          <small>当前计划缺同方向区间候选 · 两站均为线路成员 · 实际断点待核实</small>
          {gap.runs.map(r=><button key={r.id} className="secondary compact" onClick={()=>{
            if(stale&&!window.confirm('放弃当前未预览编辑并切换实例？'))return
            setVersion('');chooseRun(r.id,r.index)
          }}>{r.code} · 第 {r.index+1} 行</button>)}
        </details>)}
        {library&&!library.gaps.length&&<small>该日没有两端均为本线成员的缺候选区间。</small>}
      </div>
    </div>}
    {!result&&(activeRun||origin)&&<p>正在读取原走行顺序与现有区间证据…</p>}
    {result&&<>
      <div className="local-overview"><b>{result.name}</b><span>{result.failed?result.failed+' 处已定位异常':'暂无已定位失败'} · {result.rows.filter(r=>['unknown','candidate','unverified'].includes(r.status)).length} 行需核验</span></div>
      {!embedded&&result.first&&<button className="local-first" onClick={()=>openRow(result.first!.index,result.first!.target==='join'?result.joins[result.first!.index]:undefined)}>
        <Crosshair size={17}/><span><b>首个已定位卡点 · {result.first.station}</b><small>{result.first.reason}</small></span>
      </button>}
      {!embedded&&!!result.problems?.length&&<details className="dossier-subsection"><summary>问题列表 · {result.problems.length}</summary>
        {result.problems.map(p=><button key={p.target+p.index} className="local-problem" data-state={p.status}
          onClick={()=>openRow(p.index,p.target==='join'?result.joins[p.index]:undefined)}>{p.station} · {p.reason}</button>)}
      </details>}
      {!embedded&&result.first?.target==='join'&&<div className="local-legend"><span>蓝 · 到达候选</span><span>橙 · 出发候选</span><span>紫 · 其他待选</span><small>虚线是候选轨道走法。具体使用股道仍待核验。</small></div>}
      {result.reference&&<small title={result.reference.id}>{result.reference.version?('通道 v'+result.reference.version):'已入库参考径路'}
        {' · '+result.reference.source}</small>}
      {result.clock_conflict&&<p className="local-clock">此实例存在时刻或来源冲突。时刻需要单独核对。</p>}
      {!embedded&&<label className="local-fold"><input type="checkbox" checked={fold} onChange={e=>setFold(e.target.checked)}/>折叠待核验的非当前行</label>}
      <div className="local-rows">
        {result.rows.map((row,i)=>{
          const join=result.joins[i]
          const patch=edits.find(e=>e.index===i)
          const input=patch??{index:i,...row.original}
          const editing=!!windowRows&&i>=windowRows[0]&&i<=windowRows[1]
          if(embedded&&!editing)return null
          if(fold&&!editing&&active!==i&&!['failed','bound','ok','separate','candidate'].includes(row.status)&&join?.status!=='failed')return null
          return <div key={i} id={'local-row-'+i}>
            <button className="local-row" data-state={row.status} aria-current={active===i?'true':undefined} onClick={()=>openRow(i)}>
              <b>{i+1}</b><span>{routeRow(row)}<small>{row.reason}</small></span><strong>{states[row.status]}</strong>
            </button>
            {row.status==='bound'&&active===i&&<details className="dossier-subsection">
              <summary>当前参考轨道 · {row.display_tracks.length} 段</summary>
              <ol>{row.display_tracks.map(([id,forward],seq)=><li key={seq}><code>{id}</code> {forward?'+':'−'}</li>)}</ol>
            </details>}
            {editing&&<div className="local-edit" aria-label={'编辑第 '+(i+1)+' 行'}>
              <b>编辑 {span(i,i)}</b>
              {!!row.candidate_options?.length&&<CandidateSelector candidates={row.candidate_options} value={input.candidate??''}
                selectedTrack={selectedTrack} filterTrack={filterTrack} setFilterTrack={setFilterTrack}
                choose={c=>{
                  const edit={index:i,candidate:c.key,from:'',to:'',line:'',tracks:[]}
                  adjust(i,edit)
                  const joinIndex=activeJoin??i
                  const join=result.joins[joinIndex]
                  if(join&&activeJoin!=null)showRows(result,joinIndex,join,[...edits.filter(e=>e.index!==i),edit])
                  else map?.setSeamPreview({type:'FeatureCollection',features:[{type:'Feature',properties:{role:'alternative'},geometry:{type:'LineString',coordinates:c.points}}]})
                }}/>}
              <PortCorridor key={i} snapshot={snapshot} from={row.original.from} to={row.original.to} fromStation={row.from_station} toStation={row.to_station} fromName={row.from_name} toName={row.to_name} expanded={embedded&&!(row.candidate_options?.some(c=>!c.rejected&&c.within_time))}
                controls={input.controls} tracks={input.tracks} selectedTrack={selectedTrack} map={map} day={day} run={activeRun} index={i}
                previous={result.rows[i-1]?.status==='ok'&&result.rows[i-1]?.to===row.original.from?result.rows[i-1]?.tracks.at(-1):undefined}
                next={result.rows[i+1]?.status==='ok'&&result.rows[i+1]?.from===row.original.to?result.rows[i+1]?.tracks[0]:undefined}
                onEdit={(controls,tracks)=>adjust(i,{controls,tracks,map_scope:result.graph_scope,candidate:null,line:''})}/>
              {row.control_error&&<p className="port-conflict" role="alert">{row.control_error}</p>}
              <details className="dossier-subsection"><summary>高级 · 端点、轨道与方向</summary>
              <div className="local-inputs">
                <NodeField label="起点／出站节点" station={row.from_station} snapshot={snapshot} value={input.from}
                  change={from=>adjust(i,{from,candidate:null})}/>
                <NodeField label="终点／进站节点" station={row.to_station} snapshot={snapshot} value={input.to}
                  change={to=>adjust(i,{to,candidate:null})}/>
              </div>
              <label>经由线路 ID<input value={input.line} placeholder={line?.name??'线路稳定 ID'} onChange={e=>adjust(i,{line:e.target.value,candidate:null})}/></label>
              {line&&<button className="secondary compact" onClick={()=>adjust(i,{line:line.id,candidate:null})}>用当前线路 · {line.name}</button>}
              <div className="local-end-track"><small>出站股道 {input.tracks[0]?.[0]??'未指定'}</small><small>进站股道 {input.tracks.at(-1)?.[0]??'未指定'}</small></div>
              <label>实际走行轨道与方向<textarea rows={3} aria-label="实际走行轨道与方向" value={raw[i]??textTracks(input.tracks)}
                onChange={e=>{
                  const value=e.target.value
                  setRaw(old=>({...old,[i]:value}))
                  const tracks:Track[]=value.split('\n').map(s=>s.trim()).filter(Boolean).map(row=>{
                    const [id,dir]=row.split(/\s+/)
                    return [id??'',dir==='+'||dir==='true']
                  })
                  adjust(i,{tracks,candidate:null})
                }}/></label>
              <small>每行写稳定轨道 ID 和 + / −，首末轨道分别约束出站与进站。交界处前一行控制进站，后一行控制出站。</small>
              {selectedTrack&&<div className="local-actions">
                {[true,false].map(dir=><button className="secondary compact" key={String(dir)} onClick={()=>{
                  const tracks:Track[]=[...input.tracks,[selectedTrack,dir]]
                  setRaw(old=>({...old,[i]:textTracks(tracks)}));adjust(i,{tracks,candidate:null})
                }}>追加地图轨道 {dir?'+':'−'}</button>)}
              </div>}
              {!!row.candidates.length&&<div className="local-actions">{row.candidates.map((candidate,k)=><button
                className="secondary compact" key={k} onClick={()=>{
                  setRaw(old=>({...old,[i]:textTracks(candidate)}));adjust(i,{tracks:candidate,candidate:null})
                }}>选已存候选 {k+1} · {candidate.length} 轨段</button>)}</div>}
              </details>
              <button className="secondary compact" onClick={()=>{
                setRaw(old=>({...old,[i]:textTracks(row.original.tracks)}))
                setEdits(old=>old.filter(x=>x.index!==i));setStale(true)
              }}>此行恢复原值</button>
            </div>}
            {join?.status==='failed'&&<button className="local-join" onClick={()=>openRow(i,join)}>
              <Crosshair size={15}/>修复{join.station??row.to_name}接续 · 第 {i+1}/{i+2} 行 <small>{join.reason}</small>
              {join.local_pairs!=null&&<small>到达 {join.left_count} · 出发 {join.right_count} · 局部可接 {join.local_pairs} · 上游可达接续 {join.upstream_pairs}</small>}
              <small>{join.location==='station_only'?'站级定位 · 具体股道待核验':''}</small>
            </button>}
            {activeJoin===i&&join&&!!join.pair_choices?.length&&<div className="local-edit">
              <b>可接续的候选对</b>
              {join.pair_choices.map((pair,k)=><button key={pair.left+pair.right} className="secondary compact" onClick={()=>{
                adjust(i,{candidate:pair.left,from:'',to:'',line:'',tracks:[]})
                adjust(i+1,{candidate:pair.right,from:'',to:'',line:'',tracks:[]})
                showRows(result,i,join,[...edits.filter(e=>e.index!==i&&e.index!==i+1),{index:i,candidate:pair.left,from:'',to:'',line:'',tracks:[]},
                  {index:i+1,candidate:pair.right,from:'',to:'',line:'',tracks:[]}])
              }}>组合 {k+1} · {pair.upstream?'上游可达':'上游未贯通'} · {pair.downstream?'可接下游':'下游未贯通'}</button>)}
              {!!join.rejected_reasons?.length&&<small>{join.rejected_reasons.join('；')}</small>}
            </div>}
          </div>
        })}
      </div>
      {windowRows&&<div className="local-actions">
        <b>修改范围 {span(...windowRows)}</b>
        <button className="secondary compact" disabled={windowRows[0]===0} onClick={()=>setWindow([windowRows[0]-1,windowRows[1]])}>加入上一行</button>
        <button className="secondary compact" disabled={windowRows[1]+1>=result.rows.length} onClick={()=>setWindow([windowRows[0],windowRows[1]+1])}>加入下一行</button>
      </div>}
      {(edits.length>0||windowRows)&&<div className="local-preview">
        <b>预览与应用</b>
        <div className="local-validation"><span>局部两行 · {activeJoin==null?'请选择站端':(result.joins[activeJoin]?.local_pairs??0)>0?'存在连续候选接法':displayJoin(result.joins[activeJoin])}</span>
          <span>全程候选链 · {result.chain_complete?'贯通':'未贯通或待验证'}</span>
          <span>整趟正式校验 · {result.whole_verified?'通过':'待通过'}</span>
          <span>乘降站台 · {result.passenger_verified?'已核实':'待核验'}</span>
          <span>时刻 · {result.clock_conflict?'存在冲突':'来源时序无冲突'}</span></div>
        <span>{stale?'草稿待预览':result.changed.length?'已预览修改第 '+result.changed.map(i=>i+1).join('、')+' 行':'当前为原走行'}</span>
        {windowRows&&!stale&&<small>前端接口 {displayJoin(result.joins[windowRows[0]-1])} · 后端接口 {displayJoin(result.joins[windowRows[1]])}</small>}
        {result.publish_error&&<span role="alert">{result.publish_error}</span>}
        <label>证据来源<input aria-label="局部修复证据来源" placeholder="保存草稿可留空；发布完整通道必须填写" value={source} onChange={e=>setSource(e.target.value)}/></label>
        <div className="local-actions">
          <button className="secondary compact" disabled={pending} onClick={()=>void preview('preview')}>校验并预览局部修改</button>
          <button className="secondary compact" disabled={pending||!edits.length} onClick={()=>void preview('draft')}>保存修复草稿</button>
          <button className="secondary compact" disabled={pending||!source.trim()} onClick={()=>void preview('draft',[])}>清除已保存草稿</button>
          <button className="primary compact" disabled={pending||stale||!result.ready||!source.trim()} onClick={()=>void preview('publish')}>保存完整通道版本</button>
        </div>
      </div>}
    </>}
    {status&&<p role="status">{status}</p>}
  </section>
}

function CandidateSelector({candidates,value,selectedTrack,filterTrack,setFilterTrack,choose}:{
  candidates:Candidate[];value:string;selectedTrack?:string;filterTrack:boolean;setFilterTrack:(v:boolean)=>void;choose:(v:Candidate)=>void
}){
  const [line,setLine]=useState('')
  const lines=[...new Set(candidates.flatMap(c=>c.lines))]
  const filtered=candidates.filter(c=>(!line||c.lines.includes(line))&&(!filterTrack||!selectedTrack||c.track_ids.includes(selectedTrack)))
  const selected=candidates.find(c=>c.key===value)
  const label=(c:Candidate)=>'候选 '+(candidates.indexOf(c)+1)+' · '+(c.lines.join(' / ')||'线路名称待核验')
  const summary=(c:Candidate)=>c.rejected??(!c.within_time?'时窗或站点依据不足':
    (c.from_upstream?'上游可达':'上游未贯通')+' · 前接 '+(c.left_matches??'边界')+' · 后接 '+(c.right_matches??'边界')+' · '+(c.to_downstream?'下游可达':'下游未贯通'))
  return <div className="local-candidates">
    <label>经由线路<select value={line} onChange={e=>setLine(e.target.value)}>
      <option value="">全部候选线路</option>{lines.map(name=><option key={name}>{name}</option>)}
    </select></label>
    {selectedTrack&&<label className="local-fold"><input type="checkbox" checked={filterTrack} onChange={e=>setFilterTrack(e.target.checked)}/>筛选包含地图选中轨道的候选</label>}
    <label>进出站走法<select aria-label="选择走行候选" value={filtered.some(c=>c.key===value)?value:''} onChange={e=>{
      const choice=candidates.find(c=>c.key===e.target.value);if(choice)choose(choice)
    }}>
      <option value="">选择有轨道证据的走法</option>
      {filtered.map(c=><option key={c.key} value={c.key} disabled={!!c.rejected||!c.within_time}>{label(c)} · {summary(c)}</option>)}
    </select></label>
    {selected&&<div className="local-selected"><b>{label(selected)}</b><small>{summary(selected)}</small></div>}
    <details className="dossier-subsection"><summary>比较 {filtered.length} 个候选 · 股道号待核实</summary>
      {filtered.map(c=><button className="local-candidate" key={c.key} data-selected={value===c.key} disabled={!!c.rejected||!c.within_time} onClick={()=>choose(c)}>
        <b>{label(c)}</b><small>{c.edge_count} 轨段 · 轨道存储{c.departure?.[1]?'正向':'反向'}出站 · {c.arrival?.[1]?'正向':'反向'}进站</small>
        <span>{summary(c)}</span>
      </button>)}
    </details>
  </div>
}

function displayJoin(value?:Join) { return !value?'通道边界':['ok','bound'].includes(value.status)?'已接通':value.status==='failed'?'未接通':value.status==='candidate'?'候选可接':'待核实' }

function NodeField({label,station,snapshot,value,change}:{label:string;station:string|null;snapshot:string;value:string;change:(id:string)=>void}){
  const [options,setOptions]=useState<ControlPoint[]>()
  return <div className="local-node">
    <label>{label}<input value={value} onChange={e=>change(e.target.value)} placeholder="稳定轨道节点 ID"/></label>
    {station&&<button className="secondary compact" onClick={()=>void opsApi.corridorQuery<ControlPoint[]>(snapshot,'controls',{id:station})
      .then(x=>setOptions(x.filter(c=>c.evidence!=='nearby_track_reference'))).catch(()=>setOptions([]))}>读取已关联端点</button>}
    {options&&<select aria-label={label+'候选'} value={options.some(c=>c.id===value)?value:''} onChange={e=>change(e.target.value)}>
      <option value="">{options.length?'选择有来源的端点':'无来源端点'}</option>
      {options.map(c=><option key={c.id} value={c.id}>{c.name} · {idPart(c.id)}</option>)}
    </select>}
  </div>
}
