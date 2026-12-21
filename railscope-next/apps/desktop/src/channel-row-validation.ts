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
