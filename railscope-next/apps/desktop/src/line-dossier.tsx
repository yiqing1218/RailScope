import {useEffect,useMemo,useState} from 'react'
import {ArrowUpRight,CalendarDays,Milestone,Route,TrainTrack} from 'lucide-react'
import {api,type LineHistory} from './api'
import {archiveColor,externalUrl,research,type ArchiveEvent,type ArchiveLine} from './research-data'
import {t} from './i18n'

const status:Record<string,string>={operating:'运营',construction:'在建',planned:'规划',disused:'停用',unknown:'资料待补'}
const empty:ArchiveEvent[]=[]

export function LineDossier({id,snapshot,title,classification,tint,preview,locate,close}:{id:string;snapshot:string;
  title:string;classification?:string;tint?:string|null;preview:(id:string|undefined,city:string|undefined,name:string,date?:string)=>void;
  locate?:(point:[number,number])=>void;close?:()=>void}){
  const [line,setLine]=useState<ArchiveLine|null>()
  const [existing,setExisting]=useState<LineHistory|null>()
  const [expanded,setExpanded]=useState(false)
  useEffect(()=>{
    let active=true
    void research.line(id).then(result=>{if(active)setLine(result)}).catch(()=>{if(active)setLine(null)})
    if(!id.startsWith('rail:')&&!id.startsWith('urban:')){
      void api.lineHistory(snapshot,id).then(result=>{if(active)setExisting(result)}).catch(()=>{if(active)setExisting(null)})
    }
    return ()=>{active=false}
  },[snapshot,id])
  const name=line?.name??title
  const events=useMemo(()=>{
    if(line?.events.length)return line.events
    return existing?.events?.map<ArchiveEvent>(event=>({
      date:event.date,precision:'day',kind:status[event.status]??event.status,status:event.status,forecast:false,
      label:event.name,locator:'',section:null,section_name:'',origin:'',destination:'',geometry:null,geometry_source:'',
      source:(event.source??existing.source)?.reference??'',url:(event.source??existing.source)?.reference??'',
      version:(event.source??existing.source)?.version??'',
    }))??empty
  },[line,existing])
  const opening=events.find(event=>event.status==='operating'&&!event.forecast&&event.date)
  const work=events.find(event=>event.status==='construction'&&!event.forecast&&event.date)
  const recent=events.filter(event=>event.date&&!event.forecast&&event.status).at(-1)
  const displayed=expanded?events:events.slice(-8)
  const current=line?.status&&line.status!=='unknown'?status[line.status]:recent?.status?status[recent.status]:undefined
  const accent=archiveColor(tint)??archiveColor(line?.color)??'#0f7580'

  return <section className="line-dossier" aria-label="线路档案" style={{'--line-accent':accent} as React.CSSProperties}>
    <header className="line-dossier-title"><div className="line-dossier-kicker"><TrainTrack size={16}/>
      <span>{line?.class||classification||'线路档案'}</span>{current&&<b>{current}</b>}</div>
      <h2>{name}</h2>
      {(line?.city&&line.city!=='全国'||line?.operator)&&<p>{[line?.city==='全国'?'':line?.city,line?.operator].filter(Boolean).join(' · ')}</p>}
      {close&&<button className="icon framed dossier-close" aria-label="关闭线路档案" onClick={close}>×</button>}
      {(line?.origin||line?.destination)&&<div className="line-terminal"><span>{line.origin||'—'}</span><i/><span>{line.destination||'—'}</span></div>}
    </header>
    <div className="line-dossier-facts">
      <div><span>有据开工</span><strong>{work?.date??'—'}</strong></div>
      <div><span>有据开通</span><strong>{opening?.date??'—'}</strong></div>
      <div><span>分期记录</span><strong>{line?.sections?.length??events.length}</strong></div>
    </div>
    <div className="dossier-section-heading"><CalendarDays size={15}/><h3>建设与开通</h3>
      <button className="secondary compact" disabled={!events.some(event=>!!event.date&&!event.forecast)}
        onClick={()=>preview(line?.id,line?.city,name)}><Milestone size={13}/>时间轴</button></div>
    {displayed.length?<ol className="dossier-timeline">{displayed.map((event,index)=>{
      const url=externalUrl(event.url)
      return <li key={index} data-status={event.forecast?'planned':event.status??'unknown'}>
        <div className="dossier-event-date"><time>{event.date??'日期未详'}</time>
          <span>{event.forecast?'预计 · ':''}{event.kind}</span></div>
        {(event.section_name||event.origin||event.destination)&&<strong>{event.section_name||
          [event.origin,event.destination].filter(Boolean).join(' → ')}</strong>}
        {event.section_name&&event.origin&&event.destination&&
          <div className="dossier-event-route"><span>{event.origin}</span><i/><span>{event.destination}</span></div>}
        {event.label&&event.label!==event.section_name&&<p>{event.label}</p>}
        <div className="dossier-event-links">
          {url&&<a href={url} target="_blank" rel="noreferrer" title={event.locator||event.source}>来源 <ArrowUpRight size={12}/></a>}
          {event.date&&!event.forecast&&<button className="station-link"
            onClick={()=>preview(line?.id,line?.city,name,event.date??undefined)}>查看节点</button>}
        </div>
      </li>
    })}</ol>:<p className="atlas-empty">{line===undefined?'正在读取线路资料…':'该线路暂无可显示的建设节点。'}</p>}
    {events.length>8&&<button className="dossier-more" onClick={()=>setExpanded(!expanded)} aria-expanded={expanded}>
      {expanded?'收起早期记录':`查看全部 ${events.length} 个建设节点`}</button>}
    {!!line?.stations?.length&&<details className="dossier-subsection" open>
      <summary><Route size={14}/>分期站序 <small>{line.stations.length} 条站点资料</small></summary>
      <ol className="dossier-stations">{line.stations.map((station,index)=><li key={index}>
        {locate&&station.x!=null&&station.y!=null?<button className="station-link" onClick={()=>locate([station.x!,station.y!])}>{station.name}</button>:<span>{station.name}</span>}
        <small>{station.section}{station.current?' · 现状参考':''}</small></li>)}</ol>
    </details>}
    {!!line?.profile?.length&&<details className="dossier-subsection">
      <summary>{t('技术资料')} <small>{line.profile.length} 项</small></summary>
      <dl className="dossier-specs">{line.profile.map((item,index)=><div key={index}><dt>{item.label}</dt>
        <dd>{item.value}{item.date&&<small> · {item.date}</small>}</dd></div>)}</dl>
    </details>}
  </section>
}
