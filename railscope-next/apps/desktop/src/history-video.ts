import type { Boundary } from './api'
import type { Position } from 'geojson'
import { t } from './i18n'
import { dateAt, historyScene, lifecycleKeys, lifecycleNames, type CountScope, type HistoryLine, type Lifecycle, type Timing } from './history-model'

export type PictureOptions={
  title:string; dark:boolean; showLabels:boolean; showDate:boolean; showCredits:boolean; showLegend:boolean;
  showFuture:boolean; highlight:boolean; count:CountScope; visible:Record<Lifecycle,boolean>
}

const palette=['#d64e58','#2eaa89','#a37ade','#e09528','#348acb','#c45b9e']
const dash:Record<Lifecycle,number[]>={operating:[],construction:[7,4],planned:[2,5],disused:[4,6],unknown:[2,6]}

export function historyColor(color:string|null|undefined,index:number) {
  return color&&/^#[\da-f]{6}$/i.test(color)?color:palette[index%palette.length]
}

function parts(geometry:HistoryLine['history']['edges'][string]):Position[][] {
  switch(geometry.type){
    case 'LineString':return [geometry.coordinates]
    case 'MultiLineString':return geometry.coordinates
    default:return []
  }
}

export function picture(canvas:HTMLCanvasElement, lines:HistoryLine[], boundary:Boundary|undefined, options:PictureOptions) {
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error(t("视频画布不可用"))
  const width=canvas.width, height=canvas.height
  const unit=Math.min(width,height)/720
  const pad=36*unit, top=(options.title||options.showDate||options.count!=='none'?133:42)*unit
  const bottom=height-(options.showCredits||options.showLegend?92:42)*unit
  const colors=options.dark
    ? {background:'#081a2a',ink:'#f4f9ff',subtle:'#aabed1',grid:'#193247',ghost:'#385165',outline:'#22445b',land:'#0b2537'}
    : {background:'#f5f8fb',ink:'#19334e',subtle:'#4d687e',grid:'#dce5ee',ghost:'#bdcbd6',outline:'#b4c8d7',land:'#ebf2f6'}
  let west=Infinity,east=-Infinity,south=Infinity,north=-Infinity
  for(const {history} of lines)for(const shape of Object.values(history.edges)){
    for(const line of parts(shape))for(const [lon,lat] of line){
      west=Math.min(west,lon);east=Math.max(east,lon);south=Math.min(south,lat);north=Math.max(north,lat)
    }
  }
  if(!Number.isFinite(west)){west=121.16;east=121.79;south=30.91;north=31.49}
  const aspect=Math.cos((south+north)*Math.PI/360)
  const zoom=Math.min((width-pad*3)/Math.max(.015,(east-west)*aspect),(bottom-top-2*pad)/Math.max(.015,north-south))
  const project=([lon,lat]:Position)=>[width/2+(lon-(west+east)/2)*zoom*aspect,(top+bottom)/2-(lat-(south+north)/2)*zoom]
  const path=(positions:Position[][],closed=false)=>{
    const path=new Path2D()
    for(const points of positions){
      points.forEach((point,index)=>{
        const [x,y]=project(point)
        if(index===0)path.moveTo(x,y)
        else path.lineTo(x,y)
      })
      if(closed)path.closePath()
    }
    return path
  }
  const ringPaths=boundary?(boundary.geometry.type==='Polygon'?[boundary.geometry.coordinates]:boundary.geometry.coordinates).map(rings=>path(rings,true)):[]
  const plots=lines.map(({history,color},index)=>{
    const paths=new Map(Object.entries(history.edges).map(([key,geometry])=>{
      const lines=parts(geometry)
      const longest=lines.reduce<Position[]>((best,part)=>part.length>best.length?part:best,[])
      return [key,{path:path(lines),points:longest}]
    }))
    return {history,color:color??historyColor(history.color,index),paths}
  })

  let lastDate=''
  let scene:ReturnType<typeof historyScene>
  return (date:string,progress:number)=>{
    if(date!==lastDate||!scene){scene=historyScene(lines,date,options.visible,options.count);lastDate=date}
    ctx.fillStyle=colors.background;ctx.fillRect(0,0,width,height)
    ctx.save()
    ctx.beginPath();ctx.rect(pad,top,width-2*pad,bottom-top);ctx.clip()
    for(const boundary of ringPaths){
      ctx.fillStyle=colors.land;ctx.fill(boundary,'evenodd')
      ctx.strokeStyle=colors.outline;ctx.lineWidth=unit;ctx.stroke(boundary)
    }
    ctx.lineWidth=unit;ctx.strokeStyle=colors.grid
    ctx.beginPath()
    for(let x=pad;x<=width-pad;x+=44*unit){ctx.moveTo(x,top);ctx.lineTo(x,bottom)}
    for(let y=top;y<=bottom;y+=44*unit){ctx.moveTo(pad,y);ctx.lineTo(width-pad,y)}
    ctx.stroke()
    ctx.lineJoin='round';ctx.lineCap='round'
    for(const [index,plot] of plots.entries()){
      const states=scene.states[index].edges
      if(options.showFuture){
        ctx.strokeStyle=colors.ghost;ctx.lineWidth=1.5*unit;ctx.setLineDash([2*unit,5*unit])
        for(const [id,edge] of plot.paths)if(!states.has(id))ctx.stroke(edge.path)
      }
      let visible:Position[]=[]
      for(const [id,event] of states){
        const type=lifecycleKeys.includes(event.status as Lifecycle)?event.status as Lifecycle:'unknown'
        const edge=plot.paths.get(id)
        if(!edge||!options.visible[type])continue
        if(edge.points.length>visible.length)visible=edge.points
        ctx.setLineDash(dash[type].map(metric=>metric*unit))
        if(options.highlight&&event.date===date){
          ctx.strokeStyle=plot.color;ctx.globalAlpha=.28;ctx.lineWidth=11*unit;ctx.stroke(edge.path)
        }
        ctx.globalAlpha=type==='disused'||type==='unknown' ? .58 : 1
        ctx.strokeStyle=plot.color;ctx.lineWidth=(type==='operating'?4.5:3.25)*unit;ctx.stroke(edge.path)
        ctx.globalAlpha=1
      }
      if(visible.length&&options.showLabels){
        const [x,y]=project(visible[Math.floor(visible.length/2)])
        const name=plot.history.name
        ctx.font=`600 ${15*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
        ctx.fillStyle=colors.ink;ctx.strokeStyle=colors.background;ctx.setLineDash([]);ctx.lineWidth=4*unit
        ctx.strokeText(name,x+7*unit,y-9*unit,width/3);ctx.fillText(name,x+7*unit,y-9*unit,width/3)
      }
    }
    ctx.restore()
    ctx.strokeStyle=colors.outline;ctx.lineWidth=unit;ctx.strokeRect(pad,top,width-2*pad,bottom-top)
    ctx.fillStyle=colors.ink
    if(options.title){
      ctx.font=`700 ${38*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
      ctx.fillText(options.title,pad,64*unit,width-2*pad)
    }
    ctx.font=`600 ${22*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
    const header=[options.showDate?date:'',options.count==='none'?'':t("{0} 条线路 · {1} 个分期",scene.networks,scene.sections)]
      .filter(Boolean).join('   /   ')
    if(header)ctx.fillText(header,pad,(options.title?102:70)*unit,width-2*pad)
    const changed=scene.changes.filter(({event})=>options.visible[event.status as Lifecycle]).map(({event})=>event.name).join(' / ')
    if(changed&&options.showLabels){
      ctx.font=`500 ${13*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
      ctx.fillStyle=colors.subtle;ctx.fillText(changed,pad,(top/unit-10)*unit,width-2*pad)
    }
    if(options.showLegend){
      let x=pad
      const y=bottom+25*unit
      for(const status of lifecycleKeys.filter(key=>options.visible[key])){
        ctx.strokeStyle=colors.subtle;ctx.lineWidth=2*unit;ctx.setLineDash(dash[status].map(value=>value*unit))
        ctx.beginPath();ctx.moveTo(x,y-4*unit);ctx.lineTo(x+18*unit,y-4*unit);ctx.stroke()
        ctx.fillStyle=colors.subtle;ctx.font=`500 ${13*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
        const label=t(lifecycleNames[status])
        ctx.fillText(label,x+24*unit,y);x+=ctx.measureText(label).width+40*unit
      }
      ctx.setLineDash([])
    }
    ctx.fillStyle=colors.subtle;ctx.font=`500 ${12*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
    const snapshot=lines[0]?.history.snapshot??''
    // The data credit remains attached whenever OSM geometry is displayed.
    const credit=options.showCredits?t("公开日期 · 当前轨道几何参考 · {0} · © OpenStreetMap contributors",snapshot):'© OpenStreetMap contributors'
    ctx.fillText(credit,pad,height-21*unit,width-2*pad)
    ctx.fillStyle=options.dark?'#65d4bd':'#087962';ctx.fillRect(pad,height-8*unit,(width-2*pad)*progress,2*unit)
  }
}

export function videoFormats() {
  if(typeof MediaRecorder==='undefined'||!HTMLCanvasElement.prototype.captureStream)return []
  return [
    {extension:'webm',type:['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(type=>MediaRecorder.isTypeSupported(type))},
    {extension:'mp4',type:['video/mp4;codecs=avc1.42001f','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type))},
  ].flatMap(({extension,type})=>type?[{extension,type}]:[])
}

export async function recordBuildVideo(canvas:HTMLCanvasElement,draw:ReturnType<typeof picture>,
  timeline:string[],timing:Timing,seconds:number,type:string,signal:AbortSignal,progress:(ratio:number)=>void) {
  signal.throwIfAborted()
  draw(dateAt(timeline,0,timing),0)
  const stream=canvas.captureStream(30)
  let recorder:MediaRecorder|undefined
  let timer:number|undefined
  let cancel:()=>void=()=>{}
  let fail:(error:unknown)=>void=()=>{}
  try {
    const chunks:Blob[]=[]
    recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:6_000_000})
    const capture=recorder
    const result=new Promise<Blob>((resolve,reject)=>{
      fail=reject
      capture.ondataavailable=event=>{if(event.data.size)chunks.push(event.data)}
      capture.onstop=()=>resolve(new Blob(chunks,{type:capture.mimeType}))
      capture.onerror=()=>reject(new Error(t("视频编码失败")))
      cancel=()=>reject(signal.reason)
      signal.addEventListener('abort',cancel,{once:true})
    })
    const start=performance.now()
    capture.start(1000)
    timer=window.setInterval(()=>{
      try {
        const elapsed=(performance.now()-start)/1000
        const ratio=Math.min(1,elapsed/seconds)
        draw(dateAt(timeline,ratio,timing),ratio);progress(ratio)
        if(elapsed>=seconds+.6){window.clearInterval(timer);capture.stop()}
      } catch(error) {
        window.clearInterval(timer)
        fail(error)
      }
    },1000/30)
    const blob=await result
    if(!blob.size)throw new Error(t("录制结果为空"))
    return blob
  } finally {
    window.clearInterval(timer)
    signal.removeEventListener('abort',cancel)
    if(recorder?.state==='recording')recorder.stop()
    stream.getTracks().forEach(track=>track.stop())
  }
}
