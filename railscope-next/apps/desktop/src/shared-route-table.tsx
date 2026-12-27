import {useEffect,useId,useRef,useState,type ReactNode} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {mayAutoBind,resolveRowWindow,routeWindowChoiceLabel,selectRowPorts} from './channel-row-validation'
import {tracePageCount,traceWindow} from './junction-trace-window'
import type {FeatureCollection, Geometry, MultiLineString} from 'geojson'
import type {PlanDetail} from './research-data'
import type {Summary} from './api'
import type {MapLinePick} from './map-corridor-pick'
import {describeError,opsApi,type ControlStep,type Corridor,type CorridorPreview} from './operations-api'
import {downloadFile} from './presentation'

type Clip=[string,boolean,number,number]
type FacilityRadius={id:string;name:string;type:string;distance_m?:number;radius_m?:number;evidence?:'facility_radius'|'polygon_connected_track'}
type End={facility_radius_candidates?:FacilityRadius[];facility_label_evidence?:FacilityRadius['evidence'];id:string;name:string;location_hint?:string;location_pending?:boolean;line_boundary_evidence?:{name:string;basis:string;reference_leg?:number;remaining_meters?:number};yard_detail?:string;yard_evidence?:string;fractional_junction?:boolean;name_basis?:string;junction_evidence?:string;junction_evidence_source?:string;junction_context_evidence?:string;point?:[number,number];nearby?:boolean;clip?:boolean;place_id?:string;group?:boolean;entry?:string;choice_key?:string;connector?:[string,boolean][];track?:string;forward?:boolean;fraction?:number;evidence?:string;owner_evidence?:string;owner_distance_m?:number;source_ref?:string;reference?:string}
type LineEvidence='connected'|'departing'|'arriving'|'station_record'|'nearby'|'catalog'
type Line={id:string;name:string;evidence?:LineEvidence}
const evidenceLabel:Record<LineEvidence,string>={connected:'两端可接',departing:'起点可选 · 后续待核验',arriving:'终点可接 · 来向待核验',
  station_record:'原始里程标记 · 停点与方向待核验',nearby:'站附近线路 · 接轨待核验',catalog:'目录候选 · 接轨待核验'}
type Passage={arrival:End;departure:End;reason:string;clips?:Clip[];reversal?:boolean}
type Junction={status:string;incoming:{id:string;name:string};outgoing:{id:string;name:string};
  entry:End;exit:End;reason:string;clips:Clip[];connector_clips?:Clip[];anchor_group?:string|null;anchor_label?:string|null;
  internal_rows?:{from:End;to:End;diagnostics?:{index:number;from:string;to:string;reason:string}[]}[]}
type ContinuousReference={key:string;seconds:number;signed_clips?:Clip[];railway_names?:string[];contact_conflicts?:[string|null,string|null];geometry:MultiLineString;anchors:[[number,number],[number,number]]}
type ArchiveIsland=ContinuousReference&{source_candidate:string;begin_clip:number;end_clip_exclusive:number;break_before?:string|null;break_after?:string|null;
  parts?:{line_name?:string;line_id?:string;from?:End;to?:End}[]}
type ReferenceCall={name:string;station_id:string;place_id?:string;ordinal:number;role:'departure'|'arrival';edge:string;forward:boolean;fraction:number}
type Segment={clips?:Clip[];physical_line_labels?:string[];reference_calls?:ReferenceCall[];blocking_evidence?:boolean;
  operational_identity?:{id:string;name:string;coverage:number;missing_member_clips:Clip[];physical_lines:string[];evidence:string};
  terminal_lead?:{clips:Clip[];identity_pending?:boolean};terminal_lead_arrival?:{clips:Clip[];identity_pending?:boolean};
  reversal?:{arrival:Clip;departure:Clip;evidence:string};gap_windows?:Segment[];
  reference_preview?:ContinuousReference[];local_preview?:ContinuousReference[];rejected_islands?:ArchiveIsland[];from:End|null;to:End|null;junction?:Junction;internal_points?:Passage[];display_continuation?:boolean;signed_sections_pending?:boolean;signed_sections?:Clip[][];short_connector?:boolean;line_id?:string|null;line_name?:string|null;status:string;reason?:string;evidence?:string
  local_index?:number;trace?:[string,boolean][]|null;diagnostics?:{index:number;from:string;to:string;reason:string}[]}
type WholeValidation={state:'unbound';kind:string;source_reason:string;message:string;red_track_rows:number;pending_rows:number;
  diagnostics:{index:number;from?:string;to?:string;reason?:string;reported_join?:{station?:string;reason?:string}}[]}
type Readback={whole_route_validation?:WholeValidation;group?:string|null;reference_source?:string;refs:{code:string;run:string}[];rows:Segment[];
  projection?:Segment[];first:string;last:string}
type Draft={key:number;end:End|null;line:Line|null;segment?:Segment;status:string}
type BranchResult={options:{meters:number;tracks:[string,boolean,number,number][];line_runs:Line[][]}[];
  reason:string;limited:boolean;visited:number}
type LocalCheck={row:number;messages:string[];choices?:{label:string;applyLabel:string;apply:()=>void;geometry:Geometry}[]}
type SignedCheck={ok:boolean;checked:number;issues:{index:number;reason:string;edge:string}[]}
type SavedRow=Pick<Draft,"key"|"end"|"line"|"status">
type Saved={revision:number;proposed:{signature:string;order:number[];edits:SavedRow[]}}
type ApplyCheck={id:string;day:string;ok:boolean;revision:number;error?:string}
const DRAFT="shared-two-column-v1"
type Intermediate={first:End;second:End;line:Line;meters:number}
type Response<T>={options:T[];limited:boolean;direct_count?:number;crossover_count?:number;
  intermediates?:Intermediate[];intermediate_limited?:boolean;
  ownership?:{place_id:string;available:boolean;exact:{id:string;evidence:string}[];signed:{id:string}[]}}
export type RepairFocus={index?:number;join?:boolean;tracks?:string[]}
type Props={snapshot:string;day:string;run:PlanDetail;selected?:Summary;highlight?:number;
  show:(g:Geometry|null)=>void;showSelection?:(g:Geometry|null)=>void;showReference?:(g:FeatureCollection|null,fit?:boolean)=>void;locate:(p:[number,number])=>void;
  mapLinePick?:MapLinePick;accepted:(c:Corridor)=>void;applied?:()=>void;chooseRun:(id:string)=>void;renderRepair?:(focus:RepairFocus)=>ReactNode}
const query=<T,>(snapshot:string,operation:string,args:Record<string,unknown>)=>
  invoke<T>('national_repair',{snapshot,request:{action:'ports',query:{operation,...args}}})
const anchor=(e:End|null|undefined,arrival=false)=>e?.id?{id:(e.group||e.clip)&&e.place_id?e.place_id:arrival?e.entry??e.id:e.id,group:!!(e.group||(e.clip&&e.place_id))}:null
const lineCatalogAnchor=(e:End|null|undefined)=>e?.place_id&&!e.nearby?{id:e.place_id,group:true}:anchor(e)
const preciseBranchPort=(e:End|null|undefined)=>e?.track&&typeof e.forward==='boolean'&&typeof e.fraction==='number'?
  {edge:e.track,forward:e.forward,fraction:e.fraction}:null
const endpointKey=(e:End)=>JSON.stringify([e.entry??e.id,e.id,e.connector??[]])
const fixed=(label:string,group?:string|null,source?:End|null):End=>source?.id?
  {...source,name:label,place_id:group??source.place_id}:{id:group??'',name:label,place_id:group??undefined,group:!!group}
function displayRailways(names:string[]|undefined){
  if(!names?.length)return undefined
  const compact=names.filter((name,i)=>{
    const base=name.replace(/上行|下行/,'')
    return base===name||names[i-1]!==base&&names[i+1]!==base
  })
  return compact.join(' → ')
}
function initial(d:Readback,run:PlanDetail):Draft[]{
  const control=d.group?d.rows:d.projection??[]
  const a=run.stops[0]?.rail_id,z=run.stops.at(-1)?.rail_id
  if(!control.length)return [{key:0,end:fixed(d.first,a),line:null,status:'failed'},
    {key:1,end:fixed(d.last,z),line:null,status:'terminal'}]
  const rows:Draft[]=control.map((r,i)=>({key:i,end:i===0?fixed(d.first,a,r.from):r.from,
    line:r.line_id?{id:r.line_id,name:r.line_name??'已绑定线路'}:null,status:r.status,segment:r}))
  rows.push({key:rows.length,end:fixed(d.last,z,control.at(-1)?.to),line:null,status:'terminal'})
  return rows
}
export function SharedRouteTable({snapshot,day,run,highlight,show,showSelection,showReference,locate,accepted,applied,chooseRun,renderRepair,mapLinePick}:Props){
  const [data,setData]=useState<Readback>(), [rows,setRows]=useState<Draft[]>([])
  const [active,setActive]=useState<number>(),[repair,setRepair]=useState<RepairFocus>()
  const [detailsKey,setDetailsKey]=useState<number>()
  const [variant,setVariant]=useState(0)
  const [result,setResult]=useState<CorridorPreview>(),[pending,setPending]=useState(false)
  const [changed,setChanged]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
  const [localCheck,setLocalCheck]=useState<LocalCheck>()
  const [branch,setBranch]=useState<{row:number;result:BranchResult;mode:string}>()
  const [mapChoices,setMapChoices]=useState<{key:number;lines:Line[]}>()
  const handledMapPick=useRef<number|undefined>(undefined)
  const nextKey=useRef(10000)
  const [revision,setRevision]=useState(0)
  const [applySource,setApplySource]=useState('')
  const [savedCorridor,setSavedCorridor]=useState<Corridor>()
  const [undoRows,setUndoRows]=useState<Draft[][]>([])
  const base=useRef<Draft[]>([])
  const signature=useRef('')
  const repairCall=<T,>(action:string,args:Record<string,unknown>={})=>
    invoke<T>('national_repair',{snapshot,request:{action,day:run.day,id:run.id,issue:DRAFT,...args}})
  const enabled=run.day===day&&!pending
  useEffect(()=>{
    let live=true
    setRows([]);setData(undefined);setChanged(false);setPending(false);setResult(undefined);setUndoRows([])
    setActive(undefined);setRepair(undefined);setDetailsKey(undefined);setLocalCheck(undefined);setBranch(undefined);setMapChoices(undefined);setNotice('');setError('');setRevision(0);setSavedCorridor(undefined);setApplySource('');base.current=[];signature.current=''
    void Promise.all([
      invoke<Readback>('national_repair',{snapshot,request:{action:'shared',day:run.day,run:run.id}}),
      repairCall<Saved|null>('draft').catch(()=>null)
    ]).then(([d,s])=>{
      if(!live)return
      const original=initial(d,run)
      base.current=original
      function signatureOf(values:unknown){
        let hash=2166136261
        for(const c of JSON.stringify(values))hash=Math.imul(hash^c.charCodeAt(0),16777619)>>>0
        return hash.toString(16)
      }
      signature.current=signatureOf([d.group??null,original.map(r=>[r.end?.id,r.end?.track,r.end?.forward,r.end?.fraction,r.line?.id,r.status,r.segment?.local_index])])
      const legacy=d.group&&signatureOf([d.group,original.map(r=>[r.end?.id,r.line?.id,r.status])])
      setData(d);setRows(original);setRevision(s?.revision??0)
      if(s&&s.proposed.signature!==signature.current&&s.proposed.signature!==legacy&&s.proposed.edits.length){
        setNotice('区段证据已更新，上一份草稿未自动套用且仍保留。请先查看当前行再保存新草稿。')
        return
      }
      if(!s||!s.proposed.order.length||!s.proposed.edits.length||
        new Set(s.proposed.order).size!==s.proposed.order.length||
        new Set(s.proposed.edits.map(e=>e.key)).size!==s.proposed.edits.length)return
      const byKey=new Map(original.map(r=>[r.key,r]))
      const patches=new Map(s.proposed.edits.map(r=>[r.key,r]))
      const final=original.at(-1)!
      if(s.proposed.order[0]!==0||s.proposed.order.at(-1)!==final.key||s.proposed.order.length>384)return
      const restored=s.proposed.order.map(k=>{
        const raw=byKey.get(k), patch=patches.get(k)
        if(!patch)return raw
        const fixedName=k===0||k===final.key?raw?.end?.name:undefined
        return {...raw,...patch,end:fixedName&&patch.end?{...patch.end,name:fixedName}:patch.end}
      }).filter((r):r is Draft=>!!r)
      if(restored.length===s.proposed.order.length){
        nextKey.current=Math.max(10000,...s.proposed.order)+1
        setRows(restored);setChanged(true);setNotice('已载入本运营日的编排草稿，未应用到运行。')
      }
    }).catch(e=>{if(live)setError(describeError(e))})
    return ()=>{live=false}
  },[snapshot,run.id,run.day,run.manual_corridor?.id,run.manual_corridor?.version])
  useEffect(()=>{
    if(highlight==null||!data)return
    const row=rows.find(r=>r.segment?.local_index===highlight||r.segment?.diagnostics?.some(x=>x.index===highlight))
    if(row){setActive(row.key);setRepair({index:highlight});document.getElementById('shared-row-'+row.key)?.scrollIntoView({block:'nearest'})}
  },[highlight,data])
  function change(v:Draft[]){
    if(!enabled)return
    setUndoRows(history=>[...history.slice(-29),rows])
    setRows(v);setRepair(undefined);setChanged(true);setResult(undefined);setSavedCorridor(undefined);setLocalCheck(undefined);setBranch(undefined);setNotice('');setError('');show(null)
  }
  function undoEdit(){
    const previous=undoRows.at(-1);if(!enabled||!previous)return
    setRows(previous);setRepair(undefined);setUndoRows(h=>h.slice(0,-1));setChanged(true);setResult(undefined);setSavedCorridor(undefined);setLocalCheck(undefined);setBranch(undefined)
    setNotice('上一次行编辑已撤销，保存草稿后可重新打开。');setError('');show(null)
  }
  function endpoint(i:number,e:End){
    change(rows.map((v,j)=>j===i?{...v,end:e,status:j===rows.length-1?'terminal':v.status==='failed'?'failed':'pending'}:
      j===i-1?{...v,status:v.status==='failed'?'failed':'pending'}:v))
    if(e.point)locate(e.point)
    if(i>0&&i<rows.length-1&&!e.nearby&&anchor(e)&&rows[i-1]?.line&&rows[i].line
      &&rows[i-1].line?.id!==rows[i].line?.id)setDetailsKey(rows[i].key)
  }
  function insertIntermediate(i:number,candidate:Intermediate){
    if(!enabled||i<=0||i>=rows.length-1||rows.length>=384)return
    const original=rows[i]
    const other=rows[i+1]
    const second:Draft={key:nextKey.current++,end:candidate.second,line:original.line,status:'pending'}
    const next=[...rows.slice(0,i-1),pendingRow(rows[i-1]),
      {...original,end:candidate.first,line:candidate.line,status:'pending'},second,...rows.slice(i+1)]
    if(other&&next[i+2]?.key!==other.key)return
    change(next)
    setActive(original.key)
    if(candidate.first.point)locate(candidate.first.point)
    setNotice('已插入 '+candidate.line.name+' 的两个真实接轨点。只修改草稿，还需核验相邻区间和全程。')
  }
  const selectedIndex=rows.findIndex(r=>r.key===active)
  const selected=rows[selectedIndex]
  useEffect(()=>{
    if(!showSelection||!selected)return
    const here=selected.status==='pending'?undefined:selected.segment
    const before=rows[selectedIndex-1]?.status==='pending'?undefined:rows[selectedIndex-1]?.segment
    const clips=here?.junction?.clips?.length?here.junction.clips:[...(before?.clips?.slice(-2)??[]),...(here?.clips?.slice(0,2)??[])]
    if(!clips.length){showSelection(null);return}
    let live=true
    void query<Geometry>(snapshot,'trace_geometry',{clips}).then(g=>{if(live)showSelection(g)})
      .catch(e=>{if(live)setNotice('接轨位置读取失败：'+describeError(e))})
    return ()=>{live=false;showSelection(null)}
  },[snapshot,active,selected?.segment,rows[selectedIndex-1]?.segment,showSelection])
  const showRef=useRef(show)
  showRef.current=show
  useEffect(()=>{
    if(!data||data.group&&!changed||result)return
    const clips=rows.flatMap(r=>r.status==='bound'||r.status==='candidate'&&r.segment?.clips?.length
      ?[...(r.segment?.junction?.connector_clips??[]),...(r.segment?.clips??[])]:[])
    if(!clips.length)return
    let live=true
    void query<Geometry>(snapshot,'trace_geometry',{clips}).then(g=>{if(live)showRef.current(g)})
      .catch(e=>{if(live)setNotice('局部轨迹地图读取失败：'+describeError(e))})
    return ()=>{live=false}
  },[snapshot,data,rows,changed,result])
  const previewRows=rows.filter(r=>r.segment?.reference_preview?.length)
  const previewRow=selected?.segment?.reference_preview?.length?selected:
    (active==null&&previewRows.length===1?previewRows[0]:undefined)
  const variants=previewRow?.segment?.reference_preview
  const referenceVariant=variants?.[variant]??variants?.[0]
  function renderReference(value:ContinuousReference):FeatureCollection {
    // GeoJSON tiling can drop isolated sub-pixel line pieces at route overview
    // zoom. Join only coincident, already-ordered physical slice boundaries, so
    // the route is one visual stroke where possible, not a shortcut across gaps.
    const paths:MultiLineString['coordinates']=[]
    for(const slice of value.geometry.coordinates) {
      const active=paths.at(-1),last=active?.at(-1),first=slice[0]
      if(active&&last&&first&&last[0]===first[0]&&last[1]===first[1])for(const p of slice.slice(1))active.push(p)
      else paths.push([...slice])
    }
    return {type:'FeatureCollection',features:[
      {type:'Feature',properties:{role:'continuous-reference'},geometry:{type:'MultiLineString',coordinates:paths}},
      ...value.anchors.map((point,i)=>({type:'Feature' as const,
        properties:{role:value.contact_conflicts?.[i]?'conflicting-berth':'unverified-berth',endpoint:i},
        geometry:{type:'Point' as const,coordinates:point}})),
    ]}
  }
  useEffect(()=>{
    if(!showReference)return
    if(!referenceVariant||repair||previewRow?.status!=='candidate'){showReference(null);return}
    showReference(renderReference(referenceVariant))
    return ()=>showReference(null)
  },[referenceVariant,previewRow?.status,repair,showReference])
  const canInsert=enabled&&selectedIndex>=0&&rows.length<384
  const canRemove=enabled&&selectedIndex>0&&selectedIndex<rows.length-1
  const selectRow=(key:number)=>{if(active!==key){setRepair(undefined);setVariant(0);const p=rows.find(r=>r.key===key)?.end?.point;if(p)locate(p)}setActive(key);setLocalCheck(current=>current?.row===key?current:undefined)
    setMapChoices(x=>x?.key===key?x:undefined)}
  function setDraftLine(key:number,line:Line,fromMap=false){
    if(!enabled)return
    setUndoRows(history=>[...history.slice(-29),rows])
    setRows(current=>current.map((r,i)=>r.key===key&&i<current.length-1?
      {...r,line,status:r.status==='failed'?'failed':'pending'}:r))
    setChanged(true);setResult(undefined);setLocalCheck(undefined);setBranch(undefined);setMapChoices(undefined);setError('');show(null)
    setNotice(fromMap?'已填入 '+line.name+'。只改草稿，未校验或应用。':'')
  }
  useEffect(()=>{
    if(!mapLinePick||!enabled||!data||handledMapPick.current===mapLinePick.requestId)return
    handledMapPick.current=mapLinePick.requestId
    const index=selectedIndex>=0?selectedIndex:rows.length===2?0:-1
    if(index<0||index>=rows.length-1){setNotice('先选中需要填写线路的通道行，终点行不能填写。');return}
    const row=rows[index]
    let live=true
    setMapChoices(undefined)
    setNotice('正在查找地图所选轨道对应的国铁线路…')
    void query<Response<Line>>(snapshot,'draft_line_choices',{from:lineCatalogAnchor(row.end),to:anchor(rows[index+1]?.end,true),
      line_id:mapLinePick.lineId??null,edge_id:mapLinePick.edgeId??null,name:null}).then(result=>{
      if(!live)return
      if(!result.options.length){setNotice('所选对象没有可填写的运营国铁线路，原行未改。');return}
      if(result.options.length===1){setDraftLine(row.key,result.options[0],true);return}
      setMapChoices({key:row.key,lines:result.options})
      setNotice('该轨道属于多条线路，请选要填入的线路。')
    }).catch(e=>{if(live)setNotice(describeError(e))})
    return ()=>{live=false}
  },[snapshot,data,enabled,active,mapLinePick])
  function focusRow(key:number){
    selectRow(key)
    requestAnimationFrame(()=>{
      const row=document.getElementById('shared-row-'+key)
      row?.focus({preventScroll:true})
      row?.scrollIntoView({block:'nearest'})
    })
  }
  function pendingRow(r:Draft):Draft{
    return r.status==='failed'?r:{...r,status:'pending'}
  }
  function insert(side:'before'|'after') {
    if(!canInsert)return
    const at=selectedIndex+(side==='after'?1:0)
    if(at<=0||at>=rows.length)return
    const newRow:Draft={key:nextKey.current++,end:null,line:null,status:'pending'}
    // The old outgoing line stays put. Its destination changed, so do not
    // display the old validation as if it applied across the inserted row.
    const next=[...rows.slice(0,at),newRow,...rows.slice(at)]
    next[at-1]=pendingRow(next[at-1])
    change(next)
    focusRow(newRow.key)
  }
  function removeSelected(){
    if(!canRemove)return
    const next=rows.filter(r=>r.key!==selected.key)
    next[selectedIndex-1]=pendingRow(next[selectedIndex-1])
    change(next);focusRow(next[selectedIndex-1].key)
  }
  const usable=(r:Draft|undefined)=>!!r?.end?.id&&!r.end.clip&&!r.end.group&&!r.end.fractional_junction
  const nodeOnly=(id:string,line:string|null)=>({entry:id,exit:id,line,connector:[]})
  const unchanged=(r:Draft|undefined)=>{
    if(!r)return false
    const original=base.current.find(x=>x.key===r.key)
    return !!original&&JSON.stringify(original.end)===JSON.stringify(r.end)&&original.line?.id===r.line?.id
      &&r.status!=='pending'&&r.status!=='failed'
  }
  async function resolveNamedWindow(i:number){
    const lo=Math.max(0,i-1),hi=Math.min(rows.length-1,i+2)
    const window=rows.slice(lo,hi+1)
    if(window.length<2||window.slice(0,-1).some(r=>!r.line))return null
    const groupNeeded=(r:Draft)=>!usable(r)&&!!r.end?.place_id&&!r.end.track&&!r.end.nearby
    if(!window.some(groupNeeded)||window.some(r=>!usable(r)&&!groupNeeded(r)))return null
    const sets=await Promise.all(window.map(async(r,k)=>{
      if(usable(r))return {options:[r.end!],limited:false}
      const j=lo+k, place={id:r.end!.place_id!,group:true}
      const incoming=rows[j-1]?.line?.id,outgoing=r.line?.id
      const response=incoming&&outgoing&&incoming!==outgoing?
        await query<Response<End>>(snapshot,'transfer_points',{incoming,outgoing,group:place}):
        await query<Response<End>>(snapshot,'anchor_ports',{place,incoming:incoming??null,outgoing:outgoing??null})
      return selectRowPorts(response.options,response.limited,j===0||j===rows.length-1)
    }))
    let searchLimited=false,probeFailed=false
    const resolution=await resolveRowWindow(sets, async ports=>{
      try{
        const result=await query<CorridorPreview>(snapshot,'compose_channel',{name:'前后接口联合试算',steps:ports.map((e,k)=>({
          entry:k===0?e.id:e.entry??e.id,exit:k===ports.length-1?e.entry??e.id:e.id,
          line:k===ports.length-1?null:window[k].line!.id,
          connector:k===0||k===ports.length-1?[]:e.connector??[]
        }))})
        return {ports,result}
      }catch(error){
        const reason=describeError(error)
        if(reason.includes('搜索上限'))searchLimited=true
        else if(!reason.includes('未找到满足方向')&&!reason.includes('渡线')&&!reason.includes('重复轨道')&&!reason.includes('端点相同'))probeFailed=true
        return null
      }
    },16)
    const choice=({ports,result}:typeof resolution.matches[number])=>{
      const oldByKey=new Map(window.map((r,k)=>[r.key,k]))
      const label=window.flatMap((r,k)=>groupNeeded(r)?[r.end!.name+' '+(ports[k].point?.map(x=>x.toFixed(5)).join(', ')??ports[k].id)]:[]).join(' / ')
      const tentative=ports.some(p=>p.nearby)
      return {label:tentative?label+'（站台待核）':label,applyLabel:routeWindowChoiceLabel({nearby:tentative}),geometry:result.geometry,apply:()=>{
        change(rows.map(r=>{
          const k=oldByKey.get(r.key)
          if(k===undefined||!groupNeeded(r))return r
          return {...r,end:{...ports[k],name:r.end!.name,place_id:r.end!.place_id,group:false},status:r.status==='terminal'?'terminal':'pending'}
        }))
        showSelection?.(result.geometry)
      }}
    }
    if(resolution.matches.length&&mayAutoBind(resolution.matches[0].ports,resolution.kind,searchLimited,probeFailed)){
      choice(resolution.matches[0]).apply()
      return {messages:['前后接口：唯一通过试算的接轨组合已填入草稿，并在地图预览。未应用到车次。']}
    }
    if(resolution.kind==='multiple'||resolution.matches.length){
      return {messages:[resolution.matches.some(match=>match.ports.some(p=>p.nearby))?
        '前后接口：已找到通往附近真实股道的有向走法。可在地图预览并手动选为草稿端口，站台和实际用道待核。':resolution.kind==='multiple'?
        '前后接口：有多个可行接轨组合。可在地图预览后采用，原草稿未改。':
        '前后接口：已有一个可行组合，但搜索未尽。可预览后采用，原草稿未改。'],
        choices:resolution.matches.map(choice)}
    }
    if(resolution.kind==='limited'||searchLimited||probeFailed)return {messages:['前后接口：候选或搜索未完整核验，不能判定不通，草稿未改。']}
    return {messages:['前后接口：在所选车站、线路和方向内未找到可连走的接续，草稿未改。']}
  }
  async function verifySelected(){
    if(!enabled||!selected)return
    const i=selectedIndex, previous=rows[i-1], next=rows[i+1]
    const key=selected.key
    setPending(true);setLocalCheck(undefined);setError('')
    const checkLeg=async (a:Draft|undefined,b:Draft|undefined,label:string,display=false)=>{
      if(!a||!b)return label+'：无'
      if(unchanged(a)&&unchanged(b)&&a.segment?.clips?.length){
        try{
          const result=await query<SignedCheck>(snapshot,'verify_signed_clips',{clips:a.segment.clips})
          return result.ok?label+'：已存轨迹 '+result.checked+' 段有向轨道通过':
            label+'：已存轨迹未通过，第 '+((result.issues[0]?.index??0)+1)+' 段 '+(result.issues[0]?.reason??'未返回具体轨段原因')
        }catch(e){return label+'：已存轨迹未核验，'+describeError(e)}
      }
      const missing=[]
      if(!usable(a))missing.push('起端实际端口')
      if(!usable(b))missing.push('到端实际端口')
      if(!a.line)missing.push('线路')
      if(missing.length)return label+'：未核验，缺'+missing.join('、')
      const steps=[nodeOnly(a.end!.id,a.line!.id),nodeOnly(b.end!.entry??b.end!.id,null)]
      try{
        const x=await query<CorridorPreview>(snapshot,'compose_channel',{name:label,steps})
        if(display)showSelection?.(x.geometry)
        return label+'：有向拓扑通过'
      }catch(e){return label+'：未通过，'+describeError(e)}
    }
    const checkTransfer=async ()=>{
      if(!previous||!next)return '换线：首末端点无需在此换线'
      if(previous.line?.id&&previous.line.id===selected.line?.id)return '换线：相邻两段同线'
      if(unchanged(previous)&&unchanged(selected)&&previous.segment?.clips?.length&&selected.segment?.clips?.length){
        const clips=[previous.segment.clips.at(-1)!,selected.segment.clips[0]]
        try{
          const result=await query<SignedCheck>(snapshot,'verify_signed_clips',{clips})
          return result.ok?'换线：已存轨迹的有向接续通过':'换线：已存轨迹接续未通过，'+(result.issues[0]?.reason??'未返回具体轨段原因')
        }catch(e){return '换线：已存轨迹接续未核验，'+describeError(e)}
      }
      if(!previous.line||!selected.line||!usable(selected))return '换线：未核验，缺来向／去向线路或实际接轨端口'
      const e=selected.end!
      try{
        const expected=e.connector??[]
        const candidates=await query<Response<End>>(snapshot,'transfer_points',{incoming:previous.line.id,outgoing:selected.line.id,group:null})
        const found=candidates.options.some(x=>x.id===e.id&&(x.entry??x.id)===(e.entry??e.id)&&
          JSON.stringify(x.connector??[])===JSON.stringify(expected))
        if(found)return expected.length?'换线：渡线接续通过':'换线：同一端口有向接续通过'
        return candidates.limited?'换线：候选搜索受限，未能确认此接续':'换线：当前地图未验证此接轨方向'
      }catch(e){return '换线：未核验，'+describeError(e)}
    }
    try{
      showSelection?.(null)
      const resolved=await resolveNamedWindow(i)
      if(resolved){setLocalCheck({row:key,...resolved});return}
      const messages=await Promise.all([checkLeg(selected,next,'本行',true),checkLeg(previous,selected,'前接口'),
        checkTransfer(),checkLeg(next,rows[i+2],'后续区段')])
      if(next&&rows[i+2]&&selected.line&&next.line&&usable(selected)&&usable(next)&&usable(rows[i+2])){
        const e=next.end!, end=rows[i+2].end!
        const steps=[nodeOnly(selected.end!.id,selected.line.id),
          {entry:e.entry??e.id,exit:e.id,line:next.line.id,connector:e.connector??[]},
          nodeOnly(end.entry??end.id,null)]
        try{
          await query<CorridorPreview>(snapshot,'compose_channel',{name:'后接口联合核验',steps})
          messages.push('后接口：相邻两段有向接续通过')
        }catch(e){messages.push('后接口：未通过，'+describeError(e))}
      }else if(rows[i+2]){
        messages.push('后接口：未核验，缺相邻线路或实际轨端')
      }
      if(previous?.line&&next&&selected.line&&usable(previous)&&usable(selected)&&usable(next)){
        const e=selected.end!
        const steps=[nodeOnly(previous.end!.id,previous.line.id),
          {entry:e.entry??e.id,exit:e.id,line:selected.line.id,connector:e.connector??[]},
          nodeOnly(next.end!.entry??next.end!.id,null)]
        try{
          await query<CorridorPreview>(snapshot,'compose_channel',{name:'相邻两段联合核验',steps})
          messages.push('两段连走：通过')
        }catch(e){messages.push('两段连走：未通过，'+describeError(e))}
      }
      setLocalCheck({row:key,messages})
    }catch(e){setLocalCheck({row:key,messages:['本行未核验：'+describeError(e)]})}finally{setPending(false)}
  }
  async function scanBranch(mode:'ends'|'line'){
    if(!enabled||!selected)return
    const a=anchor(selected.end), b=mode==='ends'?anchor(rows[selectedIndex+1]?.end,true):null
    const l=mode==='line'?selected.line?.id:null
    if(!a||!b&&!l)return
    setPending(true);setBranch(undefined);setError('')
    try{
      const r=await query<BranchResult>(snapshot,'branch_choices',{from:a,to:b,line:l,max_meters:mode==='ends'?60000:12000,
        from_port:preciseBranchPort(selected.end),to_port:mode==='ends'?preciseBranchPort(rows[selectedIndex+1]?.end):null})
      setBranch({row:selected.key,result:r,mode:mode==='ends'?'两端点':'端点到选定线路'})
    }catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  const previewable=enabled&&changed&&rows.length>=2&&rows.length<=384&&rows.every((r,i)=>usable(r)&&(i===rows.length-1||r.line?.id))
  async function preview(){
    if(!previewable||!data)return
    setPending(true);setError('');setResult(undefined)
    try{
      const steps:ControlStep[]=rows.map(r=>({node_id:r.end!.id,line_id:r.line?.id??null,via_edge:null}))
      const name=data.first+' → '+data.last
      const value=await query<CorridorPreview>(snapshot,'compose_channel',{name,steps:rows.map((r,i)=>({
        entry:r.end!.entry??r.end!.id,exit:r.end!.id,line:steps[i].line_id,connector:r.end!.connector??[]
      }))})
      const resolved=value.corridor.edge_refs
      let cursor=0
      for(let i=0;i<rows.length-1;i++){
        const r=rows[i],o=r.segment
        if(!o?.trace?.length||o.from?.id!==r.end?.id||o.to?.id!==(rows[i+1].end?.entry??rows[i+1].end?.id)||o.line_id!==r.line?.id)continue
        const n=resolved.findIndex((_,j)=>j>=cursor&&o.trace!.every(([id,f],k)=>resolved[j+k]?.edge_id===id&&resolved[j+k]?.forward===f))
        if(n<0)throw new Error('第 '+(i+1)+' 行已核验的轨段将被改动，已阻止保存。')
        cursor=n+o.trace.length
      }
      setResult(value);show(value.geometry);setNotice(rows.some(r=>r.end?.nearby)?'轨道拓扑已通过。附近股道的站场归属和乘降仍待核验，未应用本车。':'拓扑参考已通过。另存后仍须按当天逐站和时刻验证才可应用。')
    }catch(e){setError(describeError(e));setNotice('未改原通道。')}finally{setPending(false)}
  }
  async function saveDraft(){
    if(!enabled||!data)return
    setPending(true);setError('')
    try{
      const original=new Map(base.current.map(r=>[r.key,r]))
      const edits:SavedRow[]=rows.flatMap(r=>{
        const prev=original.get(r.key)
        if(prev&&r.end===prev.end&&r.line===prev.line&&r.status===prev.status)return []
        return [{key:r.key,end:r.end,line:r.line,status:r.status}]
      })
      const out=await repairCall<{revision:number}>('save',{kind:'evidence',source:'界面手动端点和线路编排（草稿）',
        original:{},proposed:{signature:signature.current,order:rows.map(r=>r.key),edits},expected:revision})
      setRevision(out.revision);setNotice('编排草稿已保存，本车实际径路未改。')
    }catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  async function save(){
    if(!result||pending)return
    setPending(true)
    try{const c=await opsApi.saveCorridor(snapshot,result.corridor);setSavedCorridor(c);accepted(c);setNotice('共享参考已保存。可在此处验证并应用到当前车次。')}
    catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  async function applyCurrent(){
    if(!savedCorridor||!applySource.trim()||pending)return
    setPending(true);setError('');setNotice('')
    const targets=[{id:run.id,day:run.day}]
    try{
      const checked=await invoke<{reports:ApplyCheck[]}>('national_corridor_override',{snapshot,
        request:{action:'check',corridor_id:savedCorridor.id,version:savedCorridor.version,targets}})
      const report=checked.reports[0]
      if(checked.reports.length!==1||!report?.ok)throw new Error(report?.error??'当前车次整趟径路未通过验证')
      await invoke('national_corridor_override',{snapshot,request:{action:'commit',corridor_id:savedCorridor.id,
        version:savedCorridor.version,targets,expected:{[run.id]:report.revision},source:applySource.trim()}})
      setSavedCorridor(undefined);setNotice('已应用到当前运营日的这趟车。');applied?.()
    }catch(e){setError(describeError(e))}finally{setPending(false)}
  }
  function pickDiagnostic(r:Draft,index:number){
    selectRow(r.key)
    setRepair({index,tracks:r.segment?.trace?.map(x=>x[0])})
    const match=r.segment?.diagnostics?.find(q=>q.index===index)
    if(match)setNotice(match.from+' → '+match.to+' · '+match.reason)
    requestAnimationFrame(()=>document.getElementById('shared-row-'+r.key)?.scrollIntoView({block:'nearest'}))
  }
  function exportPath(){
    if(!data)return
    const record={snapshot,operating_day:run.day,run:run.id,code:run.code,
      evidence_status:data.group?'effective_reference':'partial_evidence_only',route:data,stops:run.stops}
    downloadFile(new Blob([JSON.stringify(record,null,2)],{type:'application/json;charset=utf-8'}),
      `${run.day}-${run.code.replaceAll('/','-')}-通道`,'json')
  }
  return <section className="shared-route-table" aria-label="共享走行通道">
    <header><strong>走行通道</strong>{data?.group?<small>同日 {data.refs.length>=501?'至少 501':data.refs.length} 个运行实例共用</small>:data?<small>尚未绑定整趟通道</small>:null}
      {data&&<button type="button" className="secondary compact" onClick={exportPath}>{data.group?'导出有效通道':'导出局部证据'}</button>}</header>
    {run.manual_corridor&&<p className="corridor-hint">当前运营日已应用的通道 · v{run.manual_corridor.version}</p>}
    {data?.reference_source?.includes('模拟')&&<small>当前为模拟参考，不是实车调度径路。</small>}
    {data&&<div className="shared-insert-toolbar" role="toolbar" aria-label="通道行操作">
      <small className="shared-selected-label" aria-live="polite">{selected
        ? '第 '+(selectedIndex+1)+' 行 · '+(selected.end?.name||'待选端点')
        : '先点选一行，再插入'}</small>
      <div className="shared-insert-actions">
        <button type="button" className="secondary compact" disabled={!canInsert||selectedIndex===0} onClick={()=>insert('before')}>上方加一行</button>
        <button type="button" className="secondary compact" disabled={!canInsert||selectedIndex===rows.length-1} onClick={()=>insert('after')}>下方加一行</button>
        <button type="button" className="secondary compact" disabled={!canRemove} onClick={removeSelected} title="只从当前草稿移除端点，不删除停站">删选中行</button>
      </div>
      <small className="shared-wheel-hint">下拉框聚焦后，可用滚轮逐项选择。</small>
    </div>}
    {data?<div className="shared-grid shared-heading"><span>端点</span><span>从该端点出发的线路</span></div>:
      !error&&<p className="atlas-empty">正在读取通道…</p>}
    {data&&!data.group&&<section className="corridor-hint" role="status" aria-label="整趟径路验收" data-testid="whole-route-validation"
        data-kind={data.whole_route_validation?.kind??'unverified'}>
      <strong>整趟未贯通 · 未绑定正式径路</strong>
      <p>{data.whole_route_validation?.message??'区段通过不等于整趟已通过。'}</p>
      {!!data.whole_route_validation?.diagnostics.length&&<details><summary>查看整趟核验问题（{data.whole_route_validation.diagnostics.length}）</summary>
        <ul>{data.whole_route_validation.diagnostics.map(d=><li key={d.index}>
          {[d.from,d.to].filter(Boolean).join(' → ')}{d.reason?'：'+d.reason:''}
          {d.reported_join?.reason&&<span> · {d.reported_join.station}：{d.reported_join.reason}</span>}
        </li>)}</ul>
      </details>}
    </section>}
    {rows.map((r,i)=>{
      const terminal=i===rows.length-1
      const startReference=r.key===previewRow?.key?referenceVariant:r.segment?.reference_preview?.[0]
      const previous=rows[i-1]
      const endReference=previous?.key===previewRow?.key?referenceVariant:previous?.segment?.reference_preview?.[0]
      const departureConflict=startReference?.contact_conflicts?.[0]
      const arrivalConflict=endReference?.contact_conflicts?.[1]
      const conflict=r.status==='failed'&&(r.segment?.blocking_evidence||!!r.segment?.clips?.length)
      return <div className="shared-record" id={'shared-row-'+r.key} key={r.key} data-state={r.status==='failed'&&!conflict?'candidate':r.status} data-active={active===r.key} data-departure-contact={departureConflict?"conflict":startReference?"unverified":undefined} data-arrival-contact={arrivalConflict?"conflict":endReference?"unverified":undefined}
        tabIndex={0} role="group" aria-label={'通道第 '+(i+1)+' 行'} aria-current={active===r.key||undefined}
        onClick={()=>selectRow(r.key)} onKeyDown={e=>{
          if(e.target===e.currentTarget&&(e.key==='Enter'||e.key===' ')){e.preventDefault();selectRow(r.key)}
        }}>
        {mapChoices?.key===r.key&&<div className="shared-row-tools" aria-label="地图线路候选">
          {mapChoices.lines.map(line=><button type="button" key={line.id} className="secondary compact"
            title={line.evidence?evidenceLabel[line.evidence]:undefined}
            onClick={()=>setDraftLine(r.key,line,true)}>{line.name}</button>)}
        </div>}
        <div className="shared-grid" data-testid="two-column-row">
          <div className="shared-end-contact">
          <EndpointCell snapshot={snapshot} end={r.end} locked={i===0||terminal} disabled={!enabled}
            incoming={rows[i-1]?.line} fromPlace={rows[i-1]?.end?.place_id??rows[i-1]?.end?.id} outgoing={r.line} onPick={e=>endpoint(i,e)} onIntermediate={rows.length<384?c=>insertIntermediate(i,c):undefined}/>
          {!terminal&&i>0&&r.end?.location_pending&&!r.end.name&&<small className="shared-row-label" data-tone="pending" title={r.end.location_hint}>接轨地点待核</small>}
          {r.end?.name_basis==='facility_radius'&&<small className="shared-row-label" data-tone="pending" title="根据设施范围显示名称，不改变轨端或通道验证">{r.end.facility_label_evidence==='polygon_connected_track'?'场区归属':'半径归属'}</small>}
          {(r.end?.facility_radius_candidates?.length??0)>1&&<small className="shared-row-label" data-tone="pending" title={r.end?.facility_radius_candidates?.map(c=>c.name).join('、')}>多个设施范围重叠</small>}
          {departureConflict&&<small className="shared-fault" title={departureConflict}>出向：参考停点不贴已绘站台</small>}
          {arrivalConflict&&<small className="shared-fault" title={arrivalConflict}>来向：参考停点不贴已绘站台</small>}
          </div>
          {terminal?<output aria-label="终点无后续线路"/>:
            <LineCell snapshot={snapshot} value={r.line} from={r.end} to={rows[i+1]?.end} disabled={!enabled}
              knownTrace={r.status!=='failed'&&!!(r.segment?.trace?.length||r.segment?.reference_preview?.length)} connector={r.segment?.short_connector}
              onPick={line=>setDraftLine(r.key,line)}/>}
        </div>
        {r.status==='failed'&&<small className={conflict?'shared-fault':'shared-row-label'} data-tone={conflict?undefined:'pending'}>{r.segment?.reason||'走法待核定'}</small>}
        {r.status==='bound'&&<small className="shared-row-label" data-tone="checked" title={r.segment?.evidence}>{data?.group?'库内参考':'区段拓扑已核验'}</small>}
        {!!r.segment?.operational_identity?.missing_member_clips.length&&<small className="shared-row-label" data-tone="pending">线路关系局部成员待核</small>}
        {i===0&&r.segment?.terminal_lead?.identity_pending&&<small className="shared-row-label" data-tone="pending">始发接续线路身份待核</small>}
        {terminal&&previous?.segment?.terminal_lead_arrival?.identity_pending&&<small className="shared-row-label" data-tone="pending">终到接续线路身份待核</small>}
        {r.status==='pending'&&<small className="shared-row-label" data-tone="pending">邻接待复核</small>}
        {r.status==='candidate'&&<small className="shared-row-label" data-tone="pending">{r.segment?.reason||'参考待核验'}</small>}
        {!terminal&&!r.line&&r.status==='bound'&&<small className="shared-row-label" data-tone="pending">已核验轨道，线路身份待核</small>}
        {previewRow?.key===r.key&&referenceVariant&&r.status==='candidate'&&<div className="shared-row-tools">
          <small>紫线是连续参考走法；空心标记是参考停点。紫圈待核，红圈表示当前参考停点与已绘站台有冲突；不代表当天真实用道，不参与回放。</small>
          <button type="button" className="secondary compact" onClick={()=>showReference?.(renderReference(referenceVariant),true)}>查看整段参考</button>
          <button type="button" className="secondary compact" onClick={()=>locate(referenceVariant.anchors[0])}>起站参考位置</button>
          <button type="button" className="secondary compact" onClick={()=>locate(referenceVariant.anchors[1])}>终站参考位置</button>
          {!!referenceVariant.railway_names?.length&&<small title="按实际经过的轨段顺序，可含方向分支">原始线名：{referenceVariant.railway_names.join(' → ')}</small>}
          {variants&&variants.length>1&&<select aria-label="连续参考走法" value={variant<variants.length?variant:0}
            onChange={e=>setVariant(Number(e.target.value))}>
            {variants.map((v,i)=><option key={v.key} value={i}>参考走法 {i+1} · {Math.ceil(v.seconds/60)} 分钟下限</option>)}
          </select>}
        </div>}
        {active===r.key&&<section className="shared-inline-check" aria-label="本行试算与证据">
          <div className="shared-inline-context">
            <small>上一段：{previous?.line?.name??(i?'线路待核':'始发边界')} · {previous?.status==='bound'?'有区段证据':i?'接续待核':'无前段'}</small>
            <small>后一段：{rows[i+1]?.line?.name??(i+1<rows.length-1?'线路待核':'终到边界')} · {rows[i+1]?.segment?.trace?.length||rows[i+1]?.segment?.clips?.length?'保留已有走行证据':i+1<rows.length-1?'待核':'无后段'}</small>
          </div>
          <div className="shared-inline-actions">
            <button type="button" className="primary compact" disabled={!enabled||terminal} onClick={()=>void verifySelected()}>试算并预览</button>
            <button type="button" className="secondary compact" disabled={!enabled||!changed} onClick={()=>void saveDraft()}>保存草稿</button>
          </div>
    {localCheck&&localCheck.row===active&&<div className="shared-local-check" role="status" aria-label="选中行核验结果">
      {localCheck.messages.map(msg=><div key={msg}>{msg}</div>)}
      {localCheck.choices?.map((c,i)=><div key={i}>{c.label}
        <button type="button" disabled={pending} onClick={()=>showSelection?.(c.geometry)}>地图预览 {i+1}</button>
        <button type="button" disabled={pending} onClick={()=>{c.apply();setNotice('已填入选定接轨组合，仅修改草稿。')}}>{c.applyLabel} {i+1}</button>
      </div>)}
      <small>只核对此处有向拓扑，不等于整趟径路通过。</small>
    </div>}
    {branch&&branch.row===active&&<div className="shared-local-check" role="status" aria-label="选中行分叉候选">
      <strong>{branch.mode} · {branch.result.options.length} 条候选 · 已访问 {branch.result.visited} 个状态</strong>
      {branch.result.options.map((r,i)=><div key={JSON.stringify(r.tracks)}>
        {i+1}. {(r.meters/1000).toFixed(2)} 公里，{r.tracks.length} 段轨道
        {r.line_runs.length>0?' · '+r.line_runs.map(l=>l.map(x=>x.name).join('／')).join(' → '):' · 无独立线路名'}
      </div>)}
      {branch.result.reason==='anchor_has_no_exact_port'&&<small>该站或线路所未绑定确切轨端；请从地图选实际端口，不能用附近坐标代替。</small>}
      {branch.result.reason==='no_directed_branch'&&<small>本次端口和方向的约束下未找到接续。</small>}
      {branch.result.limited&&<small>已达到本次距离、方向状态或候选上限，不等于无解。</small>}
      <small>只核实有向实体拓扑，不代表乘降、实车走行或整趟已通过。</small>
    </div>}

          {!!r.segment?.rejected_islands?.length&&<details className="shared-advanced archive-islands">
            <summary>旧走法中仍通过校验的轨段</summary>
            <small>分段证据，不跨越拒绝接点，不是已采用的实车走法。</small>
            {r.segment.rejected_islands.map(island=><div className="archive-island" key={island.source_candidate+':'+island.begin_clip}>
              <b>{displayRailways(island.parts?.flatMap(part=>part.line_name?[part.line_name]:[])||island.railway_names)||'线路身份待核'}</b>
              {island.parts?.filter((part,index)=>index>0&&part.from?.name&&!part.from.location_pending).map(part=><small key={part.from?.id}>{part.from?.name}：接入 {part.line_name??'未命名线路'}</small>)}
              {island.break_before&&<small>前端断开：{island.break_before}</small>}
              {island.break_after&&<small>后端断开：{island.break_after}</small>}
              <button type="button" className="secondary compact" onClick={()=>showReference?.(renderReference(island),true)}>地图查看此连续段</button>
            </div>)}
          </details>}
          <details className="shared-advanced">
            <summary>高级搜索与候选依据</summary>
            <div className="shared-inline-actions">
              <button type="button" className="secondary compact" disabled={!enabled||!anchor(r.end)||!anchor(rows[i+1]?.end,true)} onClick={()=>void scanBranch('ends')}>两端查分叉</button>
              <button type="button" className="secondary compact" disabled={!enabled||!anchor(r.end)||!r.line} onClick={()=>void scanBranch('line')}>端点找线路</button>
            </div>
          </details>
        </section>}
        {<div className="shared-row-tools">
          <button type="button" className="secondary compact shared-junction-button" aria-expanded={detailsKey===r.key}
            onClick={()=>setDetailsKey(k=>k===r.key?undefined:r.key)}>接轨详情</button>
          {detailsKey===r.key&&<JunctionDetails key={r.key} snapshot={snapshot} row={r}
            previous={rows[i-1]?.line??null}
            previousRow={rows[i-1]} origin={i===0} terminal={terminal} reference={terminal?endReference:startReference}
            nextEnd={rows[i+1]?.end}
            onPick={enabled?e=>endpoint(i,e):undefined}
            onDiagnostic={q=>pickDiagnostic(r,q)}/>}
        </div>}
      </div>
    })}
    {repair&&renderRepair&&<div id="inline-corridor-repair" className="shared-repair-panel"><button type="button" className="secondary compact" onClick={()=>setRepair(undefined)}>收起局部修复</button>
      {renderRepair(repair)}
    </div>}
    {data&&<div className="shared-actions">
      <button type="button" className="secondary compact" disabled={!undoRows.length||!enabled} onClick={undoEdit}>撤销上一步</button>
      <button type="button" className="secondary compact" disabled={!changed||pending} onClick={()=>{
        setRows(initial(data,run));setChanged(false);setUndoRows([]);setResult(undefined);setSavedCorridor(undefined);setLocalCheck(undefined);setActive(undefined);setRepair(undefined);setNotice('');setError('');show(null)}}>恢复原通道</button>
      {active==null&&<button type="button" className="secondary compact" disabled={!enabled||!changed&&revision===0} onClick={()=>void saveDraft()}>保存编排草稿</button>}
      <details className="shared-advanced"><summary>整趟通道版本</summary>
        <button type="button" className="secondary compact" disabled={!previewable} onClick={()=>void preview()}>校验整趟并预览</button>
        <button type="button" className="secondary compact" disabled={!result||pending||!!savedCorridor} onClick={()=>void save()}>另存共享通道</button>
      </details>
    </div>}
    {savedCorridor&&<div className="shared-actions">
      <label>当前车次的修复证据<input value={applySource} onChange={e=>setApplySource(e.target.value)} placeholder="填写可追溯的核对来源"/></label>
      <button type="button" className="primary compact" disabled={pending||!applySource.trim()} onClick={()=>void applyCurrent()}>验证并应用到本车</button>
    </div>}
    {rows.some(r=>r.end?.nearby)&&<small>已选附近股道作草稿端口；未确认它是本车的停靠股道。</small>}
    {changed&&!previewable&&<small>整趟另存需补齐所有实际接轨端点；不妨碍试算和保存局部草稿。</small>}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="error-text">{error}</p>}
    {!!data&&data.refs.length>1&&<details><summary>使用这条通道的车次</summary>
      <select value={run.id} aria-label="打开同通道车次" onChange={e=>chooseRun(e.target.value)}>
        {data.refs.map(x=><option key={x.run} value={x.run}>{x.code}</option>)}
      </select></details>}
  </section>
}
function readableEvidence(raw:string){
  try{
    const x=JSON.parse(raw)
    if(!x||typeof x!=='object'||Array.isArray(x))return raw
    const text=[x.label??x.owner_name,x.note].filter((v):v is string=>typeof v==='string'&&!!v.trim())
    const refs=[x.osm,x.source,...(Array.isArray(x.raw_sources)?x.raw_sources:[])]
      .filter((v):v is string=>typeof v==='string'&&/^osm:(node|way|relation):\d+$/.test(v))
    if(!text.length)text.push('已核对原始轨道节点与所属对象')
    if(refs.length)text.push('来源 '+[...new Set(refs)].slice(0,4).join('、'))
    return [...new Set(text)].join(' · ')
  }catch{return raw}
}
type TraceStep={edge:string;from:string;to:string;from_source:string;to_source:string;way:string;name?:string;class?:string;lines?:Line[];forward:boolean;start:number;end:number;rejection?:string}
function JunctionDetails({snapshot,row,previous,previousRow,nextEnd,origin,terminal,reference,onPick,onDiagnostic}:{
  snapshot:string;row:Draft;previous:Line|null;previousRow?:Draft;nextEnd?:End|null;origin:boolean;terminal:boolean;reference?:ContinuousReference;onPick?:(e:End)=>void;onDiagnostic?:(i:number)=>void
}){
  const segment=row.segment, j=segment?.junction
  const stable=row.status==='bound'||row.status==='candidate'
  const verified=!!j&&stable&&row.line?.id===j.outgoing.id&&previous?.id===j.incoming.id&&row.end?.id===segment?.from?.id
  const matches=(r:Draft|undefined)=>!!r?.segment&&(r.status==='bound'||r.status==='candidate'||r.status==='failed'&&r.segment.status==='failed')&&
    r.line?.id===(r.segment.line_id??undefined)&&r.end?.id===r.segment.from?.id&&
    r.end?.track===r.segment.from?.track&&r.end?.fraction===r.segment.from?.fraction&&r.end?.forward===r.segment.from?.forward
  const passages=matches(row)?segment?.internal_points??[]:[]
  const source=terminal?previousRow:row
  const sourceClips=matches(source)?source?.segment?.clips:undefined
  const alternateClips=matches(source)?reference?.signed_clips:undefined
  const missingKeys=new Set(segment?.operational_identity?.missing_member_clips.map(c=>JSON.stringify(c))??[])
  const missingGroups:Clip[][]=[]
  let group:Clip[]|undefined
  for(const c of segment?.clips??[]){
    if(!missingKeys.has(JSON.stringify(c))){group=undefined;continue}
    if(!group){group=[];missingGroups.push(group)}group.push(c)
  }
  const groups=[
    ...missingGroups.map((clips,i)=>({name:'线路关系未收录的实际轨道 '+(i+1),clips})),
    ...(origin&&source?.segment?.terminal_lead?.clips.length?[{name:'始发到发线接续',clips:source.segment.terminal_lead.clips}]:[]),
    ...(terminal&&source?.segment?.terminal_lead_arrival?.clips.length?[{name:'终到正线与到发线接续',clips:source.segment.terminal_lead_arrival.clips}]:[]),
    ...(verified&&j.clips.length?[{name:'来线→接续→去线',clips:j.clips}]:[]),
    ...passages.filter(p=>p.clips?.length).map((p,i)=>({name:(p.reversal?'同线折返':'同线接续')+' '+(p.arrival.name||p.departure.name||'地点待核')+' · '+(i+1),clips:p.clips!})),
    ...(segment?.reversal?[{name:'折返候选 · 来向和去向',clips:[segment.reversal.arrival,segment.reversal.departure]}]:[]),
    ...(sourceClips?.length?[{name:terminal?'终站来向 · 上一区段完整轨迹':(row.status==='failed'?'原参考轨迹 · 含未通过证据':'本行去向 · 完整轨迹'),clips:sourceClips}]:[]),
    ...(alternateClips?.length?[{name:'连续参考走法 · 完整轨迹（停点待核）',clips:alternateClips}]:[])
  ]
  const [index,setIndex]=useState(0),[page,setPage]=useState(()=>terminal?Math.max(0,tracePageCount(groups[0]?.clips.length??0)-1):0), [trace,setTrace]=useState<TraceStep[]>()
  const [traceProblem,setTraceProblem]=useState(''), [lookup,setLookup]=useState('')
  const [choices,setChoices]=useState<End[]>([])
  const [branch,setBranch]=useState<BranchResult>()
  const [searchScope,setSearchScope]=useState<'auto'|'site'|'all'>('auto')
  const clips=groups[Math.min(index,Math.max(0,groups.length-1))]?.clips
  const firstClip=clips?.[0],lastClip=clips?.at(-1)
  const calls=matches(source)?source?.segment?.reference_calls??[]:[]
  const fromPort=terminal?source?.segment?.from:segment?.from
  const toPort=terminal?source?.segment?.to:segment?.to
  const window=traceWindow(clips??[],page)
  const clipKey=JSON.stringify(window.request)
  const overlap=window.overlap
  useEffect(()=>{
    let active=true
    setTrace(undefined);setTraceProblem('')
    const requested=JSON.parse(clipKey) as Clip[]
    if(requested.length)void query<TraceStep[]>(snapshot,'junction_trace',{clips:requested}).then(r=>{
      if(active)setTrace(r.slice(overlap))
    }).catch(e=>{if(active)setTraceProblem(describeError(e))})
    return ()=>{active=false}
  },[snapshot,clipKey,overlap])
  const incoming=previous?.id, outgoing=terminal?undefined:row.line?.id
  const site=verified?j.anchor_group:row.end?.place_id
  const from=site?{id:site,group:true}:row.end?.nearby?null:anchor(row.end,true)
  const nextAnchor=anchor(nextEnd,true)
  const precise=preciseBranchPort(row.end)
  const exactSearch=JSON.stringify({from,incoming,outgoing,nextAnchor,precise,verified,searchScope})
  useEffect(()=>{
    let active=true
    setChoices([]);setLookup('');setBranch(undefined)
    const keys=JSON.parse(exactSearch) as {from:ReturnType<typeof anchor>;incoming?:string;outgoing?:string;nextAnchor:ReturnType<typeof anchor>;precise:ReturnType<typeof preciseBranchPort>;verified:boolean;searchScope:string}
    const explicit=keys.searchScope!=='auto'
    if(!explicit&&(keys.verified||!keys.from||!keys.incoming||!keys.outgoing||keys.incoming===keys.outgoing))return
    if(!keys.from&&keys.searchScope!=='all'||!keys.incoming&&!keys.outgoing)return
    const timer=setTimeout(()=>{
      setLookup('正在按站场与来／去方向查真实接轨…')
      const request=keys.incoming&&keys.outgoing&&keys.incoming!==keys.outgoing?
        query<Response<End>>(snapshot,'transfer_points',{incoming:keys.incoming,outgoing:keys.outgoing,group:keys.searchScope==='all'?null:keys.from}):
        query<Response<End>>(snapshot,'anchor_ports',{place:keys.from,incoming:keys.incoming??null,outgoing:keys.outgoing??null})
      void request.then(async r=>{
        if(!active)return
        const options=r.options.filter(e=>!e.nearby)
        setChoices(options)
        if(options.length){setLookup('以下为当前图包的有向接续候选，选中后仅写草稿。');return}
        setLookup(r.limited?'搜索达到本次限额，不能断定无解。':'本次范围内没有找到符合所设线路与方向的实体轨端。')
        if(keys.nextAnchor&&keys.from&&keys.outgoing){
          const tail=await query<BranchResult>(snapshot,'branch_choices',{from:keys.from,to:keys.nextAnchor,line:keys.outgoing,max_meters:12000,
            from_port:keys.from.group?null:keys.precise,to_port:null})
          if(active)setBranch(tail)
        }
      }).catch(e=>{if(active)setLookup(describeError(e))})
    },120)
    return ()=>{active=false;clearTimeout(timer)}
  },[snapshot,exactSearch])
  const incomingName=verified?j.incoming.name:previous?.name??displayRailways(previousRow?.segment?.physical_line_labels)
  const outgoingName=terminal?undefined:verified?j.outgoing.name:row.line?.name??displayRailways(segment?.physical_line_labels)
  const label=j?.anchor_label||row.end?.name||'接轨地点待核'
  const traceLines=trace?.map(t=>{
    const local=t.class==='crossover'?'渡线':t.class==='siding'?'股道':t.class==='yard'?'站场轨道':undefined
    if(local)return {id:t.name||t.lines?.[0]?.id||local,name:t.name||local+(t.lines?.length===1?' · '+t.lines[0].id:' · 名称待核')}
    if(t.name)return {id:t.name,name:t.name}
    return t.lines?.length===1?t.lines[0]:{id:'unnamed',name:'线路身份待核'}
  })??[]
  const traceNames=traceLines.filter((l,i)=>i===0||l.id!==traceLines[i-1].id)
  return <div className="shared-junction-detail" role="region" aria-label="接轨详情">
    <div><strong>{terminal?(incomingName??'来向线路未定')+' → '+label+' · 终到':
      (origin?'始发':incomingName??'来向线路未定')+' → '+label+' → '+(outgoingName??'去向线路未定')}</strong></div>
    {verified?<small>{j.reason}</small>:row.status==='failed'?<small className={segment?.blocking_evidence||segment?.clips?.length?'shared-fault':'shared-row-label'}>{segment?.reason??'缺少已核验的接续'}</small>:
      groups.length?<small>以下是有向轨段和端口证据。实际乘降股道、联锁许可仍按各自核验结果为准。</small>:
        <small>尚无已验证的两线接续。请先设定真实端点和前后线路。</small>}
    {verified&&[j.entry,j.exit].flatMap(e=>e.junction_context_evidence?[e.junction_context_evidence]:[])
      .filter((r,i,a)=>a.indexOf(r)===i&&r!==row.end?.junction_context_evidence)
      .map(e=><small key={e}>线路位置参考：{readableEvidence(e)}</small>)}
    {row.end?.junction_context_evidence&&<small>线路位置参考：{readableEvidence(row.end.junction_context_evidence)}</small>}
    {row.end?.location_hint&&<small>位置线索：{row.end.location_hint}</small>}
    {row.end?.line_boundary_evidence&&<small>{row.end.line_boundary_evidence.name} · {row.end.line_boundary_evidence.reference_leg!=null?'匹配已存运行区间和同一有向轨道上的实际停点':'源站所与接轨节点关系'}。</small>}
    {segment?.operational_identity&&<div><small>{segment.operational_identity.evidence}。</small>
      <small>运营线路 {segment.operational_identity.name} · 原线路关系覆盖 {(segment.operational_identity.coverage*100).toFixed(1)}%</small>
      <small>实际轨道线名 {segment.operational_identity.physical_lines.join(' → ')}</small>
      {!!segment.operational_identity.missing_member_clips.length&&<small>{segment.operational_identity.missing_member_clips.length} 段已核验实体轨道缺少该线路关系成员记录。</small>}
    </div>}
    {segment?.reversal&&<small>{segment.reversal.evidence} · 到达 {segment.reversal.arrival[1]?'图正向':'图反向'}，出发 {segment.reversal.departure[1]?'图正向':'图反向'}</small>}
    {passages.filter(p=>p.reversal).map((p,i)=><small key={i}>{p.reason} · 到达 {p.arrival.forward?'图正向':'图反向'}，出发 {p.departure.forward?'图正向':'图反向'}</small>)}
    {!!row.end?.facility_radius_candidates?.length&&<details className="shared-port-evidence">
      <summary>设施范围 · {row.end.facility_radius_candidates.length} 处</summary>
      {row.end.facility_radius_candidates.map(c=><div key={c.id}>{c.name} · {c.evidence==='polygon_connected_track'?'地块内有相接国铁股道':'距中心 '+Math.round(c.distance_m??0)+' 米 · 半径 '+Math.round(c.radius_m??0)+' 米'}</div>)}
      <small>这是空间归属提示，不改变端点、停靠位置或列车走行验证。</small>
    </details>}
    {row.end?.junction_evidence&&<small>站所归属：{readableEvidence(row.end.junction_evidence)}</small>}
    {[row.end,j?.entry,j?.exit].filter((x,i,all)=>x?.yard_detail&&all.findIndex(a=>a?.yard_detail===x.yard_detail)===i)
      .map(e=><small key={e?.yard_detail}>场区参考（不作为站所）：{e?.yard_detail}{e?.yard_evidence?' · '+readableEvidence(e.yard_evidence):''}</small>)}
    {firstClip&&lastClip&&<details className="shared-port-evidence"><summary>查看本轨迹两端的稳定端口</summary>
      {[{p:fromPort,t:firstClip,f:firstClip[2],label:'起端'},{p:toPort,t:lastClip,f:lastClip[3],label:'终端'}].map((v,i)=><div key={i}>
        <b>{v.label}</b> <code>{v.t[0]}</code> · {v.t[1]?'图正向':'图反向'} · {(100*v.f).toFixed(3)}%
        {v.p?.track===v.t[0]&&v.p.id&&<small>轨道图节点 <code>{v.p.id}</code>{v.p.clip?'（裁剪点在轨段内部）':''}</small>}
      </div>)}
    </details>}
    {!!calls.length&&<details><summary>时刻表参考停靠 · {new Set(calls.map(c=>c.ordinal)).size} 站</summary>
      {calls.map(c=><div key={c.ordinal+':'+c.role}>
        <b>{c.name}</b> · {c.role==='arrival'?'进站/来向':'出站/去向'} · {c.forward?'图正向':'图反向'} · {(100*c.fraction).toFixed(3)}%
        <small>原参考停点 <code>{c.edge}</code> · 站点 <code>{c.place_id??c.station_id}</code></small>
      </div>)}
      <small>匹配本运营日与保存的有向径路；并非对当天实际乘降或发车进路的证明。</small>
    </details>}
    {!!segment?.gap_windows?.length&&<details><summary>待核区段（{segment.gap_windows.length}）</summary>
      {segment.gap_windows.map((part,i)=><div key={i}>{part.from?.name||'接轨地点待核'} → {part.to?.name||'接轨地点待核'}<small>{part.reason}</small></div>)}
    </details>}
    {!!groups.length&&<label>精确轨迹 <select aria-label="选择接轨轨迹" value={String(Math.min(index,groups.length-1))} onChange={e=>{const i=Number(e.target.value);setIndex(i);setPage(terminal?Math.max(0,tracePageCount(groups[i]?.clips.length??0)-1):0)}}>
      {groups.map((x,i)=><option key={i} value={i}>{x.name}</option>)}</select></label>}
    {window.total>1&&<div className="shared-junction-pages" aria-label="轨段明细分页">
      <button type="button" className="secondary compact" disabled={window.index===0} onClick={()=>setPage(window.index-1)}>上一页</button>
      <small>{window.start+1}–{window.end} / {clips?.length} · 第 {window.index+1} / {window.total} 页</small>
      <button type="button" className="secondary compact" disabled={window.index+1>=window.total} onClick={()=>setPage(window.index+1)}>下一页</button>
    </div>}
    {clips?.length&&!trace&&!traceProblem&&<small role="status">正在读取有向轨段…</small>}
    {traceProblem&&<small role="alert">{traceProblem}</small>}
    {!!traceNames.length&&<small>接续线路与股道：{traceNames.map(x=>x.name||x.id).join(' → ')}</small>}
    {trace&&<details><summary>原始有向轨段明细（{trace.length}）</summary><ol aria-label="有向轨段明细">{trace.map((x,i)=><li key={i}>
      <span>{x.forward?'图正向':'图反向'} · {x.name|| (x.class==='crossover'?'未命名渡线':x.class==='siding'?'未命名股道':x.way||'原始轨标未知')} · {Math.round(x.start*1000)/10}% → {Math.round(x.end*1000)/10}%</span>
      <small>来节点 {x.from_source||x.from} → 去节点 {x.to_source||x.to}</small>
      {x.lines?.length?<small>线路关系 {x.lines.map(l=>l.name+' · '+l.id).join(' / ')}</small>:null}
      <small>稳定轨段 {x.edge} · 节点 {x.from} → {x.to}</small>
      {x.rejection&&<small className="shared-fault">{x.rejection}</small>}
    </li>)}</ol></details>}
    {from&&(incoming||outgoing)&&<button type="button" className="secondary compact" onClick={()=>setSearchScope('site')}>搜索本站或接轨点的候选走法</button>}
    {incoming&&outgoing&&incoming!==outgoing&&<button type="button" className="secondary compact" onClick={()=>setSearchScope('all')}>查两线其他实际接轨点</button>}
    {lookup&&<small role="status">{lookup}</small>}
    {branch&&<small>去向侧局部搜索：{branch.options.length} 条候选{branch.limited?'（已达本次预算）':''}；不等于已接通两条线。</small>}
    {choices.slice(0,12).map((c,i)=><button type="button" key={endpointKey(c)} className="secondary compact" disabled={!onPick}
      onClick={()=>onPick?.({...c,name:origin||terminal?row.end?.name??'':c.place_id?c.name:'',location_pending:!origin&&!terminal&&!c.place_id,place_id:origin||terminal?row.end?.place_id:c.place_id})}>采用局部候选 {i+1} · {c.name||'接轨地点待核'}</button>)}
    {(segment?.diagnostics??[]).map((q,i)=><div key={q.index+'-'+i}>
      {onDiagnostic?<button type="button" className="secondary compact" onClick={()=>onDiagnostic(q.index)}>{q.from} → {q.to}</button>:<small>{q.from} → {q.to}</small>}
      {q.reason&&<small>{q.reason}</small>}
    </div>)}
  </div>
}
type Option={key:string;label:string;pick:()=>void;keepOpen?:boolean;resetFilter?:boolean;action?:boolean;hint?:string}
function CellPicker({label,value,placeholder,disabled,readOnly,options,notice,filter,onFilter,open,onOpen}:{
  label:string;value?:Option;placeholder:string;disabled:boolean;readOnly?:boolean;options:Option[];notice:string
  filter:string;onFilter:(s:string)=>void;open:boolean;onOpen:(v:boolean)=>void
}){
  const input=useRef<HTMLInputElement>(null)
  const list=useId()
  const [typing,setTyping]=useState(false)
  const [cursor,setCursor]=useState<string>()
  const current=options.some(x=>x.key===cursor)?cursor:value?.key
  function pick(item:Option,wheel=false){
    setCursor(item.key);setTyping(false);item.pick()
    if(!wheel&&(item.resetFilter||!item.keepOpen))onFilter('')
    if(!wheel&&!item.keepOpen)onOpen(false)
  }
  function step(direction:number){
    const selectable=options.filter(x=>!x.action)
    if(!selectable.length)return
    const i=selectable.findIndex(x=>x.key===current)
    const target=i<0?(direction>0?0:selectable.length-1):i+direction
    if(target<0||target>=selectable.length)return
    pick(selectable[target],true)
  }
  useEffect(()=>{
    const field=input.current
    if(!field||disabled)return
    const handle=(e:WheelEvent)=>{
      if(document.activeElement!==field||!e.deltaY||e.ctrlKey)return
      e.preventDefault();e.stopPropagation()
      if(!open)onOpen(true)
      step(Math.sign(e.deltaY))
    }
    field.addEventListener('wheel',handle,{passive:false})
    return ()=>field.removeEventListener('wheel',handle)
  })
  useEffect(()=>{
    if(!open||!current)return
    const menu=document.getElementById(list)
    const choice=menu?.querySelector('[aria-selected=true]')
    if(!menu||!choice)return
    const a=choice.getBoundingClientRect(),b=menu.getBoundingClientRect()
    if(a.bottom>b.bottom)menu.scrollTop+=a.bottom-b.bottom
    if(a.top<b.top)menu.scrollTop-=b.top-a.top
  },[current,list,open])
  function close(){onOpen(false);setTyping(false);setCursor(undefined);onFilter('')}
  return <div className="one-cell-picker">
    <input ref={input} role="combobox" type="text" aria-label={label}
      aria-expanded={open&&!disabled} aria-controls={list} aria-autocomplete="list"
      aria-activedescendant={open&&options.some(x=>x.key===current)?list+'-'+options.findIndex(x=>x.key===current):undefined}
      autoComplete="off" disabled={disabled} readOnly={readOnly} placeholder={placeholder}
      value={typing?filter:value?.label??''} title={value?.label} onFocus={e=>{onOpen(true);e.currentTarget.select()}}
      onClick={()=>{if(!open)onOpen(true)}} onBlur={close}
      onChange={e=>{setTyping(true);setCursor(undefined);onOpen(true);onFilter(e.target.value)}}
      onKeyDown={e=>{
        if(e.key==='Escape'){e.preventDefault();close();return}
        if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();onOpen(true);step(e.key==='ArrowDown'?1:-1);return}
        if(e.key==='Enter'&&open){e.preventDefault();const item=options.find(x=>x.key===current)??options[0]
          if(item)pick(item)}
      }}/>
    {open&&!disabled&&<div className="one-cell-popup" onMouseDown={e=>e.preventDefault()}>
      <div id={list} role="listbox" aria-label={label+'选项'} className="one-cell-menu">
        {options.map((x,i)=><button type="button" key={x.key} id={list+'-'+i} role="option"
          tabIndex={-1} aria-selected={x.key===current} data-choice={x.key} data-action={x.action||undefined} data-evidence={x.hint} aria-label={x.hint?x.label+'，'+x.hint:undefined} title={x.hint?x.label+' · '+x.hint:x.label}
          onClick={()=>pick(x)}>{x.label}</button>)}
      </div>
      {notice&&<small role="status">{notice}</small>}
    </div>}
  </div>
}
function LineCell({snapshot,value,from,to,disabled,onPick,knownTrace,connector}:{snapshot:string;value:Line|null;from?:End|null;to?:End|null;disabled:boolean;knownTrace?:boolean;connector?:boolean;onPick:(l:Line)=>void}){
  const [open,setOpen]=useState(false), [name,setName]=useState(''),[busy,setBusy]=useState(false)
  const [results,setResults]=useState<Line[]>([]),[note,setNote]=useState('')
  const left=lineCatalogAnchor(from),right=lineCatalogAnchor(to)
  useEffect(()=>{
    if(!open)return
    let current=true
    setBusy(true);setNote('');setResults([])
    const timer=setTimeout(()=>void query<Response<Line>>(snapshot,'draft_line_choices',{from:left,to:right,name})
      .then(r=>{if(current){setResults(r.options);setNote(r.limited?'候选达到搜索上限；可输入线路名缩小范围。':'' )}})
      .catch(e=>{if(current)setNote(describeError(e))}).finally(()=>{if(current)setBusy(false)}),name?120:0)
    return ()=>{current=false;clearTimeout(timer)}
  },[snapshot,open,name,left?.id,left?.group,right?.id,right?.group])
  const options:Option[]=busy?[]:results.filter(x=>!name.trim()||x.name.includes(name.trim())).map(x=>({
    key:x.id,label:x.name,hint:x.evidence?evidenceLabel[x.evidence]:undefined,pick:()=>onPick(x)}))
  const notice=busy?'正在查找候选线路…':note||(!open?'':!options.length
    ?'未找到运营国铁线路。可输入线路名称，或从地图选线。'
    :options.some(x=>x.hint===evidenceLabel.nearby)?'附近线路可以先填；接轨需另行核验。':'')
  return <CellPicker label="选择驶向下一端点的线路" placeholder={connector?'接续线路待核':knownTrace?'线路身份待核':'选择或输入线路'} value={value?{key:value.id,label:value.name,pick:()=>{}}:undefined}
    disabled={disabled} open={open} onOpen={setOpen}
    filter={name} onFilter={setName} options={options} notice={notice}/>
}
function EndpointCell({snapshot,end,locked,incoming,fromPlace,outgoing,disabled,onPick,onIntermediate}:{
  snapshot:string;end:End|null;locked:boolean;incoming?:Line|null;fromPlace?:string;outgoing?:Line|null;disabled:boolean;onPick:(e:End)=>void;onIntermediate?:(c:Intermediate)=>void
}){
  const [open,setOpen]=useState(false),[name,setName]=useState('')
  const [intermediates,setIntermediates]=useState<Intermediate[]>([])
  const [places,setPlaces]=useState<(End&{kind:string})[]>([]),[choices,setChoices]=useState<End[]>([])
  const [linePlaces,setLinePlaces]=useState<(End&{kind:string;evidence?:string})[]>([]),[lineMessage,setLineMessage]=useState('')
  const [lineLoading,setLineLoading]=useState(false)
  const [notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[searching,setSearching]=useState(false),[outside,setOutside]=useState(false)
  const g=outside?undefined:(end?.place_id??(end?.group?end.id:undefined))
  const pair=!!incoming&&!!outgoing
  const shouldFind=!!g||pair
  const typed=(!locked&&name.trim())||''
  // When both lines are set, actual transfer ports take priority over the
  // one-line catalogue. Typing still lets the user propose a named location.
  const useLine=!locked&&!!incoming&&(!!typed||!end&&!pair)
  useEffect(()=>{
    if(!open||!useLine){setLinePlaces([]);setLineMessage('');setLineLoading(false);return}
    let live=true
    setLineLoading(true);setLineMessage('')
    void query<Response<End&{kind:string;evidence?:string}>>(snapshot,'line_places',
      {line:incoming!.id,from:fromPlace??null,name:typed||null})
      .then(r=>{if(live){setLinePlaces(r.options);setLineMessage(r.limited?'候选较多；可输入沿线站名或线路所。':'')}})
      .catch(e=>{if(live){setLinePlaces([]);setLineMessage(describeError(e))}})
      .finally(()=>{if(live)setLineLoading(false)})
    return ()=>{live=false}
  },[open,useLine,snapshot,incoming?.id,fromPlace,typed])
  useEffect(()=>{
    if(!open||!shouldFind){setChoices([]);setIntermediates([]);setBusy(false);return}
    let current=true;setChoices([]);setIntermediates([]);setBusy(true);setNotice('')
    const args=g?{place:{id:g,group:true},incoming:incoming?.id??null,outgoing:outgoing?.id??null}:
      {incoming:incoming!.id,outgoing:outgoing!.id,group:null}
    void query<Response<End>>(snapshot,g?'anchor_ports':'transfer_points',args)
      .then(r=>{if(current){setChoices(r.options);setIntermediates(r.intermediates??[]);
        const owner=r.ownership
        const ownerNote=owner&&!owner.available?'当前快照尚无站所端点归属层。':
          owner&&(owner.exact.length||owner.signed.length)?
            '已归属 '+owner.exact.length+' 个站所轨端；另有 '+owner.signed.length+' 条按方向限定的接轨证据。':''
        setNotice(r.limited?'候选较多；请指定站或线路所缩小范围。':
        r.direct_count===0&&r.crossover_count?'以下为实际渡线，进入和离开端口不同。':
        r.intermediates?.length?'两线无已核实的直接接轨。可选择中间线路，插入实际接入与接出端点。':
        r.intermediate_limited?'未在限定范围内找到可证接轨，不能判定线路不通。':ownerNote)}})
      .catch(e=>{if(current)setNotice(describeError(e))}).finally(()=>{if(current)setBusy(false)})
    return ()=>{current=false}
  },[open,shouldFind,snapshot,g,incoming?.id,outgoing?.id])
  useEffect(()=>{
    if(!open||!typed){setPlaces([]);setSearching(false);return}
    let current=true;setPlaces([]);setSearching(true)
    const timer=setTimeout(()=>void query<(End&{kind:string})[]>(snapshot,'search_places',{name:typed})
      .then(r=>{if(current)setPlaces(r)}).catch(e=>{if(current)setNotice(describeError(e))})
      .finally(()=>{if(current)setSearching(false)}),160)
    return ()=>{current=false;clearTimeout(timer)}
  },[snapshot,open,typed,useLine])
  const names=useLine?[...linePlaces,...places.filter(p=>!linePlaces.some(l=>l.id===p.id))]:places
  const placeChoices:Option[]=names.map(e=>({key:'place:'+e.id,label:e.name+' · '+(e.kind==='station'?'车站':'线路所'),
      hint:useLine&&linePlaces.some(l=>l.id===e.id)?'沿'+incoming!.name+' · 具体轨端待核验':useLine?'站所名称匹配 · 来向接续待查':undefined,
      pick:()=>{setOutside(false);onPick({...e,group:true,place_id:e.id})},keepOpen:true,resetFilter:true}))
  const options:Option[]=(typed||useLine)?placeChoices:
    choices.map((e,i)=>({key:endpointKey(e),label:(e.place_id||e.name_basis==='facility_radius'?e.name:'接轨地点待核')+(choices.some((x,j)=>j!==i&&x.name===e.name)?' · 接轨 '+(i+1):''),
      hint:e.name_basis==='facility_radius'?'设施范围归属，不改变轨端':e.nearby?'实际股道 · 站场归属待核验':e.connector?.length?'实际渡线 · 有向拓扑通过':
        e.owner_evidence==='same_source_ref'?'同源站所轨端':e.owner_evidence==='stop_area_member'?'站区成员轨端':
        e.owner_evidence==='auto_nearby_line_office'?'线路所自动归属 · '+Math.round(e.owner_distance_m??0)+' 米':
        pair?'共享轨端 · 有向接续通过':undefined,pick:()=>onPick({...e,name:locked||g?end!.name:e.place_id||e.name_basis==='facility_radius'?e.name:'',location_pending:!locked&&!g&&!e.place_id,place_id:g??e.place_id,group:false})}))
  if(!typed&&!locked&&pair&&onIntermediate)intermediates.forEach(c=>{
    const describe=(p:End)=>[p.name,p.evidence,p.reference].filter(Boolean).join(' · ')
    options.push({key:'via:'+JSON.stringify([c.line.id,c.first.id,c.second.id]),label:'经 '+c.line.name+' · '+Math.round(c.meters)+' 米',
      hint:describe(c.first)+' → '+describe(c.second)+'（有向拓扑候选）',
      pick:()=>onIntermediate(c)})
  })
  if(!typed&&!locked&&g&&pair&&!busy&&!choices.length){
    options.push({key:'all-transfer-points',action:true,label:'查两线其他实际接轨端点',pick:()=>setOutside(true),keepOpen:true})
  }
  // The scoped owner registry and signed seam run in the backend. An empty
  // name is missing ownership evidence, not a missing stable physical port.
  // Keep an explicit locator in the same picker without naming a guessed station.
  const source=end?.source_ref?.match(/^osm:(node|way|relation):(\d+)$/)
  const locator=source?'OSM '+source[1]+' '+source[2]:end?.point?.map(x=>x.toFixed(5)).join(', ')
    ??(end?.track?'轨段 '+end.track.slice(0,8):end?.id?'端口 '+end.id.slice(0,8):'')
  const current=end?{key:end.group?'place:'+end.id:endpointKey(end),label:end.name||('接轨点待核'+(locator?' · '+locator:'')),pick:()=>{}}:undefined
  return <CellPicker label={locked?'首末站端点（固定）':'选择端点'} placeholder="输入站名、线路所名或下拉" value={current}
    disabled={disabled} readOnly={locked} open={open} onOpen={setOpen} filter={name} onFilter={setName} options={options}
    notice={searching||busy||lineLoading?'正在筛选…':lineMessage||notice||(open&&!options.length?
      useLine?'该线路没有匹配的已知车站或线路所。可先确定两条线路再找实际接轨点。':typed?'没有匹配的站或线路所。':locked?'固定站暂缺可关联的实际端口。':pair?'没有已证接轨选项。':'输入站名或先选相邻两条线路。':'')}/>
}
