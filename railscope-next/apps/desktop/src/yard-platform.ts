import type {DrawingPoint as P} from './rail-drawing.ts'

// Diagram glyph only. Keep each recorded footprint's longitudinal extent,
// but use the middle section so ramps and tapered ends cannot bend a platform.
export function platformBox(ring:P[],tracks:P[][],zoom:number){
  if(ring.length<3)return
  let left=Infinity,right=-Infinity
  for(const [x] of ring){left=Math.min(left,x);right=Math.max(right,x)}
  if(right-left<.1)return
  const x=(left+right)/2,span=right-left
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
  if(bottom-top<zoom){top=low;bottom=high}
  const y=(top+bottom)/2
  // Shorten only the glyph at a converging throat. Never move a switch.
  for(const path of tracks)for(let i=1;i<path.length;i++){
    const [u,v]=path[i-1],[a,b]=path[i]
    if(Math.max(u,a)<left||Math.min(u,a)>right||Math.max(v,b)<top-inset||Math.min(v,b)>bottom+inset)continue
    const xs=[u,a].filter((_,j)=>[v,b][j]>=top-inset&&[v,b][j]<=bottom+inset)
    for(const h of [top-inset,bottom+inset]){
      if(v!==b&&(v-h)*(b-h)<=0)xs.push(u+(a-u)*(h-v)/(b-v))
    }
    for(const hit of xs){
      if(hit<x)left=Math.max(left,hit+inset)
      else right=Math.min(right,hit-inset)
    }
  }
  if(right-left<span*.32){
    left=x-span*.16
    right=x+span*.16
  }
  return {x:left,y:top,width:right-left,height:bottom-top,center:[(left+right)/2,y] as P}
}
