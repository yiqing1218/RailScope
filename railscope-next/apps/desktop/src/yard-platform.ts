import type {DrawingPoint as P} from './rail-drawing.ts'

// Diagram glyph only. Keep each recorded footprint's longitudinal extent,
// but use the middle section so ramps and tapered ends cannot bend a platform.
export function platformBox(ring:P[],tracks:P[][],zoom:number){
  if(ring.length<3)return
  let left=Infinity,right=-Infinity
  for(const [x] of ring){left=Math.min(left,x);right=Math.max(right,x)}
  if(right-left<.1)return
  const x=(left+right)/2
  function cuts(path:P[],at:number){
    const ys:number[]=[]
    for(let i=1;i<path.length;i++){
      const [u,v]=path[i-1],[a,b]=path[i]
      if((u<=at&&a>at)||(a<=at&&u>at))ys.push(v+(b-v)*(at-u)/(a-u))
    }
    return ys
  }
  const middle=cuts(ring,x)
  const ys=middle.length>=2?middle:ring.map(p=>p[1])
  const low=Math.min(...ys),high=Math.max(...ys)
  const center=(low+high)/2
  if(high<=low)return
  const inset=1.7*zoom
  let top=low,bottom=high
  const rails=tracks.flatMap(track=>cuts(track,x))
  for(const y of rails){
    if(y<center)top=Math.max(top,y+inset)
    else bottom=Math.min(bottom,y-inset)
  }
  const segments=tracks.flatMap(track=>track.slice(1).flatMap((b,i)=>{
    const a=track[i]
    return Math.max(a[0],b[0])>=left&&Math.min(a[0],b[0])<=right&&
      Math.max(a[1],b[1])>=low-inset&&Math.min(a[1],b[1])<=high+inset?[[a,b]]:[]
  }))
  // Clip the occupied intervals in the entire candidate band. A diagonal
  // through the platform splits the band, including when it crosses its centre.
  for(const [y0,y1] of [[top,bottom],[low+(high-low)*.25,high-(high-low)*.25],[low,high]]){
    if(y1-y0<zoom*.45)continue
    let available:[number,number][]=[[left,right]]
    for(const [[u,v],[a,b]] of segments){
      if(Math.max(v,b)<=y0-inset+1e-8||Math.min(v,b)>=y1+inset-1e-8)continue
      const xs=[u,a].filter((_,j)=>[v,b][j]>=y0-inset&&[v,b][j]<=y1+inset)
      if(v!==b)for(const y of [y0-inset,y1+inset]){
        if((v-y)*(b-y)<=0)xs.push(u+(a-u)*(y-v)/(b-v))
      }
      if(!xs.length)continue
      const begin=Math.min(...xs)-inset,end=Math.max(...xs)+inset
      available=available.flatMap(([l,r]):[number,number][]=>{
        if(end<=l||begin>=r)return [[l,r]]
        return [[l,Math.min(r,begin)],[Math.max(l,end),r]].filter(([a,b])=>b-a>zoom) as [number,number][]
      })
    }
    available.sort(([a,b],[c,d])=>(d-c)-(b-a)||Math.abs((a+b)/2-x)-Math.abs((c+d)/2-x))
    const best=available[0]
    if(best&&best[1]-best[0]>=zoom)return {
      x:best[0],y:y0,width:best[1]-best[0],height:y1-y0,center:[(best[0]+best[1])/2,(y0+y1)/2] as P,
    }
  }
}
