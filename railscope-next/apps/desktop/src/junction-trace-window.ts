// Keep the native 128-clip request bound. Every page after the first
// includes the prior clip to check the cross-page physical junction.
export const TRACE_PAGE_SIZE=96

export function tracePageCount(length:number){
  return Math.ceil(length/TRACE_PAGE_SIZE)
}

export function traceWindow<T>(clips:readonly T[],page:number){
  const total=tracePageCount(clips.length)
  const index=Math.max(0,Math.min(Math.trunc(page)||0,Math.max(0,total-1)))
  const start=index*TRACE_PAGE_SIZE
  const end=Math.min(clips.length,start+TRACE_PAGE_SIZE)
  const overlap=start>0?1:0
  return {index,total,start,end,overlap,request:clips.slice(start-overlap,end)}
}

export function* traceWindows<T>(clips:readonly T[]){
  for(let i=0;i<tracePageCount(clips.length);i++)yield traceWindow(clips,i)
}
