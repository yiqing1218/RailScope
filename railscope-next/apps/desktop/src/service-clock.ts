/** Relative to the date the train first departs. */
export function formatServiceClock(seconds:number|null|undefined):string {
  if(seconds==null||!Number.isFinite(seconds))return '—'
  const day=Math.floor(seconds/86400)
  const minute=Math.floor((seconds-day*86400)/60)
  const time=String(Math.floor(minute/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0')
  const prefix=day===0?'':day===1?'次日 ':day===2?'第三日 ':day===-1?'前日 ':day<0?day+'日 ':'+'+day+'日 '
  return prefix+time
}
