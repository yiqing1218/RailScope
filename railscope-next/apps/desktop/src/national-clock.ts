export const DAY_MS=86400000
const SHIFT=28800000
export const rates=[1,2,5,10,30,60,120] as const
export const spans=[6,24,48,72] as const
export type ClockMode='live'|'paused'|'replay'
export type ClockState={mode:ClockMode;anchor:number;monotonic:number;speed:number}
type Reading={instant:number;monotonic:number}
export type ClockAction={type:'live'|'toggle'}|{type:'seek';instant:number}|{type:'speed';speed:number}
export const readClock=():Reading=>({instant:Date.now(),monotonic:performance.now()})
export function observe(state:ClockState, reading:Reading){
 return state.mode==='live'?reading.instant:state.anchor+(state.mode==='replay'?Math.max(0,reading.monotonic-state.monotonic)*state.speed:0)
}
export function transition(state:ClockState, action:ClockAction, reading:Reading):ClockState{
 const instant=observe(state,reading)
 const next=(mode:ClockMode,anchor=instant,speed=state.speed):ClockState=>({mode,anchor,monotonic:reading.monotonic,speed})
 switch(action.type){
  case 'live':return next('live',reading.instant,1)
  case 'toggle':return next(state.mode==='paused'?'replay':'paused')
  case 'seek':return Number.isFinite(action.instant)?next('paused',action.instant):state
  case 'speed':return rates.some(rate=>rate===action.speed)?next(state.mode==='live'&&action.speed!==1?'replay':state.mode,instant,action.speed):state
 }
}
export function beijing(instant:number){
 const value=new Date(instant+SHIFT).toISOString()
 const midnight=Math.floor((instant+SHIFT)/DAY_MS)*DAY_MS-SHIFT
 return {date:value.slice(0,10),time:value.slice(11,19),midnight,second:Math.floor((instant-midnight)/1000)}
}
export function parseBeijing(date:string,time='00:00:00'){
 if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!/^\d{2}:\d{2}(?::\d{2})?$/.test(time))return NaN
 const instant=Date.parse(date+'T'+time+'+08:00')
 return Number.isFinite(instant)&&beijing(instant).date===date?instant:NaN
}
export function axisWindow(instant:number,hours:number,previous?:number){
 const extent=hours*3600000
 if(previous!=null&&instant>=previous&&instant<previous+extent)return previous
 return hours===6?Math.floor((instant+SHIFT)/extent)*extent-SHIFT:beijing(instant).midnight
}
let session:ClockState={mode:'live',anchor:Date.now(),monotonic:performance.now(),speed:1}
export function sessionClock(){return session}
export function updateSessionClock(action:ClockAction,reading:Reading){return session=transition(session,action,reading)}
