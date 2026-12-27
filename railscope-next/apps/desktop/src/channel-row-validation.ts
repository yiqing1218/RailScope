type CandidateSet<T>={options:T[];limited:boolean}
type WindowResult<R>={kind:'unique'|'multiple'|'none'|'limited';matches:R[]}

export async function resolveRowWindow<T,R>(
  ports:CandidateSet<T>[], verify:(ports:T[])=>Promise<R|null>, budget=36
):Promise<WindowResult<R>>{
  if(ports.some(p=>!p.options.length))return {kind:ports.some(p=>p.limited)?'limited':'none',matches:[]}
  const indices=ports.map(()=>0),matches:R[]=[]
  let tried=0, exhausted=false
  while(tried<budget){
    const value=await verify(ports.map((p,i)=>p.options[indices[i]]))
    if(value!==null)matches.push(value)
    if(matches.length===2)return {kind:'multiple',matches}
    tried++
    let i=ports.length-1
    while(i>=0&&++indices[i]===ports[i].options.length){indices[i]=0;i--}
    if(i<0){exhausted=true;break}
  }
  if(!exhausted||ports.some(p=>p.limited))return {kind:'limited',matches}
  return {kind:matches.length?'unique':'none',matches}
}


type RawRowPort={id:string;entry?:string;connector?:unknown;nearby?:boolean;clip?:boolean;group?:boolean;fractional_junction?:boolean}

// A nearby physical node is only a draft candidate at a fixed first or last
// station, never a substitute for a validated internal line transfer.
export function selectRowPorts<T extends RawRowPort>(ports:T[],limited:boolean,fixedTerminal:boolean):CandidateSet<T>{
  const resolved=ports.filter(p=>!p.clip&&!p.group&&!p.fractional_junction)
  const exact=resolved.filter(p=>!p.nearby)
  const raw=exact.length||!fixedTerminal?exact:resolved.filter(p=>p.nearby)
  const distinct=[...new Map(raw.map(p=>[JSON.stringify([p.entry??p.id,p.id,p.connector??[]]),p])).values()]
  return {options:distinct.slice(0,6),limited:limited||distinct.length>6}
}

export function mayAutoBind(ports:{nearby?:boolean}[],kind:WindowResult<unknown>['kind'],searchLimited:boolean,probeFailed:boolean){
  return kind==='unique'&&!searchLimited&&!probeFailed&&!ports.some(p=>p.nearby)
}

export function routeWindowChoiceLabel(port:{name?:string;nearby?:boolean}){
  return port.nearby?'用作草稿端口':'采用'
}
