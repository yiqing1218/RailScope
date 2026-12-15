import {useEffect,useState} from 'react'
import {CalendarDays,ChevronLeft,ChevronRight} from 'lucide-react'
import {research,type PlanDate,type StationDay} from './research-data'

function clock(seconds:number|null){
  if(seconds==null)return '—'
  const day=Math.floor(seconds/86400)
  const minute=Math.floor((seconds-day*86400)/60)
  const time=String(Math.floor(minute/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0')
  return day<0?'前日 '+time:day>0?'次日 '+time:time
}

export function StationDepartures({id,openRun}:{id:string;openRun:(id:string)=>void}){
  const [days,setDays]=useState<PlanDate[]>()
  const [day,setDay]=useState('')
  const [page,setPage]=useState<StationDay|null>()
  const [offset,setOffset]=useState(0)
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    let active=true
    void research.status().then(status=>{
      if(!active)return
      const dates=status?.days??[]
      setDays(dates)
      setDay(dates[Math.floor(dates.length/2)]?.day??'')
    }).catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false}
  },[])
  useEffect(()=>{
    if(!day)return
    let active=true
    setPage(undefined)
    setFailed(false)
    void research.stationDay(id,day,offset).then(value=>{if(active)setPage(value)})
      .catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false}
  },[id,day,offset])
  if(failed)return <p className="atlas-empty" role="alert">未能读取到发计划</p>
  if(days&&!days.length)return <p className="atlas-empty">本机未安装国铁时刻资料。</p>
  return <section className="station-departures">
    <label><CalendarDays size={15}/>计划日期
      <select value={day} aria-label="车站到发日期" onChange={e=>{setDay(e.target.value);setOffset(0)}}>
        {days?.map(item=><option key={item.day}>{item.day}</option>)}
      </select>
    </label>
    <small>按本站到发时间显示，使用本地计划快照。</small>
    {page?.items.length?<table>
      <thead><tr><th>车次 / 去向</th><th>到时</th><th>发时</th></tr></thead>
      <tbody>{page.items.map((item,index)=><tr key={item.id+'/'+index}>
        <td><button className="station-link" onClick={()=>openRun(item.id)}>{item.code}</button><small>往 {item.destination}</small></td>
        <td>{clock(item.arrival)}</td><td>{clock(item.departure)}</td>
      </tr>)}</tbody>
    </table>:<p className="atlas-empty" role="status">{page===undefined?'正在读取…':'这一天暂无已关联的到发记录。'}</p>}
    {page&&(offset>0||page.next!=null)&&<footer>
      <button className="secondary compact" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-24))}><ChevronLeft size={14}/>上一页</button>
      <button className="secondary compact" disabled={page.next==null} onClick={()=>setOffset(page.next??offset)}>下一页<ChevronRight size={14}/></button>
    </footer>}
  </section>
}
