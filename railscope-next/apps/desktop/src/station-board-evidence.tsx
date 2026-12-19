import {useEffect,useState} from 'react'
import {invoke} from '@tauri-apps/api/core'
import {externalUrl,type PlanDetail} from './research-data'

type BoardRow={
  seq:number;code:string;departure:string;gate:string;gate_conflict:boolean;observed_gates:string[];
  station_name:string;board_date:string;captured_at:string;status:string;url:string
}
export function StationBoardEvidence({run}:{run:PlanDetail}){
  const [rows,setRows]=useState<BoardRow[]>([])
  const [unavailable,setUnavailable]=useState(false)
  useEffect(()=>{
    let current=true
    setRows([]);setUnavailable(false)
    invoke<BoardRow[]>('station_board_evidence',{day:run.day,id:run.id})
      .then(data=>{if(current)setRows(data.filter(r=>run.stops.some(s=>s.seq===r.seq && s.name===r.station_name)))})
      .catch(()=>{if(current)setUnavailable(true)})
    return ()=>{current=false}
  },[run])
  if(unavailable)return <small className="atlas-provenance">当前无法读取候车旁证，计划时刻不受影响。</small>
  if(!rows.length)return null
  return <details className="station-board-evidence" open>
    <summary>候车大屏旁证 · {rows.length} 站</summary>
    {rows.map(r=><div key={r.board_date+':'+r.seq+':'+r.code}>
      <div><strong>{r.station_name}</strong> · {r.code} · {r.departure} 开</div>
      <div>{r.gate_conflict?'检票口记录不一致：'+r.observed_gates.join(' / '):r.observed_gates.length?r.gate:'检票口未公布'}{r.status?' · '+r.status:''}</div>
      <small className="atlas-provenance">
        {r.board_date} · 采集 {r.captured_at.slice(11,16)}（北京时间）
        {externalUrl(r.url)&&<> · <a href={externalUrl(r.url)} target="_blank" rel="noreferrer">12036 公开镜像</a></>}
      </small>
    </div>)}
    <small>检票口不是站台、股道或走行许可；不修改原时刻或通道。</small>
  </details>
}
