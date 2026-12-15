import type {Geometry, LineString} from 'geojson'

// Screen approximations of the operator's Shanghai system map (D202501).
export const shanghaiColorSource='https://tjj.sh.gov.cn/assets2021/img/shgl2025.pdf#page=29'
const shanghaiColors: Record<string,string>={
  '1':'#e4002b','2':'#8cc220','3':'#fcd600','4':'#461d84','5':'#944d9a','6':'#d40068',
  '7':'#ed6f00','8':'#0094d8','9':'#87caed','10':'#c6afd4','11':'#871c2b','12':'#007a60',
  '13':'#e999c0','14':'#827a04','15':'#bca886','16':'#33b4ab','17':'#b85a4c','18':'#c4984f',
}
export function lineDisplayColor(name:string, city?:string){
  const scoped=city==='上海'||/^上海(?:[市地轨 ·]|$)/.test(name)
  const number=name.match(/(?:^|[ ·轨交铁通])([1-9]\d?)号线(?:$|[（( ：:])/)
  return scoped&&number?shanghaiColors[number[1]]:undefined
}

// Presentation-only. Drop a track when the full length is already represented
// by close, parallel track geometry. Actual divergences and gaps are retained.
export function singleTrack<T>(items:T[],shape:(item:T)=>Geometry){
  const first=items.find(item=>shape(item).type==='LineString')
  if(!first)return items
  const origin=(shape(first) as LineString).coordinates[0]
  if(!origin)return items
  const meterX=111195*Math.cos(origin[1]*Math.PI/180)
  const toMeters=([x,y]:number[])=>[(x-origin[0])*meterX,(y-origin[1])*111195]
  const cell=24
  type Sample={x:number;y:number;dx:number;dy:number}
  const grid=new Map<string,Sample[]>()
  const bucket=(x:number,y:number)=>Math.floor(x/cell)+','+Math.floor(y/cell)
  const ordered=items.map((item,index)=>{
    const geom=shape(item)
    const points=geom.type==='LineString'?geom.coordinates.map(toMeters):[]
    let meters=0
    const segments: {x:number;y:number;dx:number;dy:number;length:number}[]=[]
    for(let i=1;i<points.length;i++){
      const [x,y]=points[i-1],dx=points[i][0]-x,dy=points[i][1]-y
      const length=Math.hypot(dx,dy)
      if(length>0){meters+=length;segments.push({x,y,dx,dy,length})}
    }
    return {index,item,meters,segments}
  }).sort((a,b)=>b.meters-a.meters||a.index-b.index)
  const keep=new Set<number>()
  for(const {index,meters,segments} of ordered){
    const samples:Sample[]=[]
    for(const {x,y,dx,dy,length} of segments){
      const count=Math.ceil(length/12)
      for(let i=0;i<count;i++){
        const at=(i+.5)/count
        samples.push({x:x+dx*at,y:y+dy*at,dx:dx/length,dy:dy/length})
      }
    }
    const covered=(p:Sample)=>{
      for(let ix=-1;ix<=1;ix++)for(let iy=-1;iy<=1;iy++){
        for(const q of grid.get(bucket(p.x+ix*cell,p.y+iy*cell))??[]){
          if(Math.abs(p.dx*q.dx+p.dy*q.dy)>.978&&Math.hypot(p.x-q.x,p.y-q.y)<=16)return true
        }
      }
      return false
    }
    if(meters>=20&&samples.every(covered))continue
    keep.add(index)
    for(const sample of samples){
      const key=bucket(sample.x,sample.y)
      const list=grid.get(key)
      if(list)list.push(sample)
      else grid.set(key,[sample])
    }
  }
  return items.filter((_,index)=>keep.has(index))
}
