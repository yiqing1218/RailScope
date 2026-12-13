// Keep a recognizable family hue, with stable variations even for adjacent numbers.
export const families:Record<string,number>={G:350,D:211,C:167,Z:275,T:25,K:51,S:108}
export function trainColor(code:string){
  const key=code.trim().toUpperCase()
  let hash=2166136261
  for(const ch of key)hash=Math.imul(hash^ch.charCodeAt(0),16777619)
  hash=(hash^(hash>>>16))>>>0
  const hue=(families[key[0]]??310)+hash%29-14
  // MapLibre's data-driven paints also need a portable, unambiguous color.
  const light=(33+(hash>>>18)%16)/100
  const amplitude=(65+(hash>>>10)%26)/100*Math.min(light,1-light)
  return '#'+[0,8,4].map(n=>{
    const k=(n+12+hue/30)%12
    const channel=light-amplitude*Math.max(-1,Math.min(k-3,9-k,1))
    return Math.round(255*channel).toString(16).padStart(2,'0')
  }).join('')
}
