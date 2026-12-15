import {useEffect,useState} from 'react'
import {CalendarDays,ChevronLeft,ChevronRight,TrainFront} from 'lucide-react'
import {research,type StationDay} from './research-data'
import {opsApi} from './operations-api'

export type TimetableMode='rail'|'metro'
export type TimetableLine={id:string;name:string}
type Props={
  id:string
  snapshot:string
  mode:TimetableMode
  lines?:TimetableLine[]
  fixedLine?:TimetableLine
  initialLine?:string
  openRun:(id:string,mode:TimetableMode)=>void
}

function clock(seconds:number|null){
  if(seconds==null)return '—'
  const day=Math.floor(seconds/86400)
  const minute=Math.floor((seconds-day*86400)/60)
  const time=String(Math.floor(minute/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0')
  return day<0?'前日 '+time:day>0?'次日 '+time:time
}

export function StationDepartures({id,snapshot,mode,lines,fixedLine,initialLine='',openRun}:Props){
  const [dates,setDates]=useState<string[]>()
  const [day,setDay]=useState('')
  const [line,setLine]=useState(initialLine)
  const lineId=fixedLine?.id??line
  const [page,setPage]=useState<StationDay|null>()
  const [offset,setOffset]=useState(0)
  const [failed,setFailed]=useState(false)

  useEffect(()=>{
    let active=true
    setDates(undefined)
    setDay('')
    setFailed(false)
    const request=mode==='rail'
      ?research.status().then(value=>value?.days.map(item=>item.day)??[])
      :opsApi.stationTimetableDates(snapshot)
    void request.then(values=>{
      if(!active)return
      setDates(values)
      setDay((mode==='rail'?values[Math.floor(values.length/2)]:values[0])??'')
    }).catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false}
  },[mode,snapshot])

  useEffect(()=>{
    if(!day)return
    let active=true
    setPage(undefined)
    setFailed(false)
    const request=mode==='rail'
      ?research.stationDay(id,day,offset,snapshot,lineId||undefined)
      :opsApi.stationTimetable(snapshot,id,day,offset,lineId||undefined)
    void request.then(value=>{if(active)setPage(value)})
      .catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false}
  },[snapshot,mode,id,day,offset,lineId])

  const empty=mode==='metro'
    ?lineId?'本站暂无已关联这条线路的班次。需要班次停站与线路的记录。':'本站暂无已关联的班次。'
    :lineId?'这一天暂无可确认经由本站和该线路的车次。可到车站时刻表查看全部到发。':'这一天暂无与本站匹配的到发记录。'

  return <section className="station-departures">
    <div className="station-board-heading"><TrainFront size={16}/><strong>{fixedLine?.name??'本站时刻表'}</strong>
      <span>{mode==='rail'?'国铁计划':'城轨计划'}</span>
    </div>
    {!fixedLine&&!!lines?.length&&<label>线路
      <select value={line} aria-label="车站时刻表线路" onChange={e=>{setLine(e.target.value);setOffset(0)}}>
        <option value="">全部到发</option>
        {lines.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>}
    {!!dates?.length&&<label><CalendarDays size={15}/>到发日期
      <select value={day} aria-label="车站到发日期" onChange={e=>{setDay(e.target.value);setOffset(0)}}>
        {dates.map(date=><option key={date}>{date}</option>)}
      </select>
    </label>}
    {failed&&<p className="atlas-empty" role="alert">未能读取到发计划。</p>}
    {!failed&&dates?.length===0&&<p className="atlas-empty">
      {mode==='rail'?'本机尚未安装国铁时刻资料。':'当前快照尚未录入城轨班次。录入后可按线路和日期查看。'}
    </p>}
    {!failed&&day&&<>
      <small>{lineId?(mode==='rail'?'按本站接入区段的参考径路筛选。':'按本站停站记录关联的线路筛选。'):'按本站到发时间显示，含前一运行日的跨夜车次。'}</small>
      {page?.items.length?<table>
        <thead><tr><th>车次 / 去向</th><th>到时</th><th>发时</th></tr></thead>
        <tbody>{page.items.map((item,index)=><tr key={item.id+'/'+index}>
          <td><button className="station-link" onClick={()=>openRun(item.id,mode)}>{item.code||'查看班次'}</button>
            {item.destination&&<small>往 {item.destination}</small>}</td>
          <td>{clock(item.arrival)}</td><td>{clock(item.departure)}</td>
        </tr>)}</tbody>
      </table>:<p className="atlas-empty" role="status">{page===undefined?'正在读取…':empty}</p>}
      {page&&(offset>0||page.next!=null)&&<footer>
        <button className="secondary compact" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-24))}><ChevronLeft size={14}/>上一页</button>
        <button className="secondary compact" disabled={page.next==null} onClick={()=>setOffset(page.next??offset)}>下一页<ChevronRight size={14}/></button>
      </footer>}
    </>}
  </section>
}
