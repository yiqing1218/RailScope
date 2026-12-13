import {useEffect,useState} from 'react'
import {TrainTrack} from 'lucide-react'
import {api,type Summary} from './api'

const stations=['上海虹桥','苏州北','北京南','天津西','济南西','徐州东','南京南','杭州东','郑州东','武汉',
  '宁波','天津','丹东','太仓','重庆北','重庆西','肥东','桐庐东','长沙','太原','滨海西','福田','南京北','西丽']

export function YardPicker({snapshot,local,open}:{snapshot:string;local:boolean;open:(station:Summary)=>void}){
  const [expanded,setExpanded]=useState(false)
  const [search,setSearch]=useState('')
  const [matches,setMatches]=useState<Summary[]>([])
  const [loading,setLoading]=useState(false)
  const [error,setError]=useState('')
  const query=search.trim()
  function lookup(name:string){
    return api.page(snapshot,{kind:'station',classes:['rail_station'],query:name.replace(/站$/,'')})
  }
  useEffect(()=>{
    setMatches([])
    if(!expanded||!query)return
    let active=true
    setLoading(true);setError('')
    const timer=window.setTimeout(()=>{
      void lookup(query).then(page=>{if(active)setMatches(page.items)})
        .catch(cause=>{if(active)setError(String(cause))}).finally(()=>{if(active)setLoading(false)})
    },180)
    return ()=>{active=false;window.clearTimeout(timer)}
  },[snapshot,expanded,query])
  async function featured(name:string){
    setLoading(true);setError('')
    try{
      const {items}=await lookup(name)
      const station=items.find(item=>item.name.replace(/站$/,'')===name)
      if(station){setExpanded(false);open(station)}
      else setError('当前快照没有该铁路站的站场资料。')
    }catch(cause){setError(String(cause))}
    finally{setLoading(false)}
  }
  return <details className="view-settings yard-picker" open={expanded} onToggle={event=>setExpanded(event.currentTarget.open)}>
    <summary><TrainTrack size={14}/>站场图</summary>
    <div>
      <input aria-label="搜索国铁车站" placeholder="搜索国铁车站" value={search} onChange={e=>setSearch(e.target.value)}/>
      {!query?<div className="yard-quick-grid">
        {(local?['上海虹桥','上海','上海南','上海松江']:stations).map(name=>
          <button className="secondary compact" key={name} disabled={loading} onClick={()=>void featured(name)}>{name}</button>)}
      </div>:matches.map(station=><button className="station-link" key={station.id}
        onClick={()=>{setExpanded(false);open(station)}}>{station.name}</button>)}
      {loading&&<small role="status">正在查找铁路站…</small>}
      {!loading&&query&&!matches.length&&!error&&<small>没有匹配的铁路站。</small>}
      {error&&<small role="alert">{error}</small>}
    </div>
  </details>
}
