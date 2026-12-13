import type { Boundary,MetroAtlas } from './api'
import type { Position } from 'geojson'
import { t } from './i18n'
import { historyPlayback, historyScene, lifecycleKeys, lifecycleNames, type CountScope, type HistoryLine, type Lifecycle } from './history-model'
import { drawingEndpoints, lifecycle, planHistoryMotion,stationOffsets, type DrawingDirection, type MotionLayer } from './history-motion'
import { interpolate, localProjection, pointAlong, type DrawingEdge, type DrawingPoint } from './rail-drawing'

export type PictureOptions={
  base:'city'|'water'|'grid'|'plain'
  title:string; dark:boolean; showLabels:boolean; showDate:boolean; showCredits:boolean; showLegend:boolean;
  showFuture:boolean; highlight:boolean; count:CountScope; visible:Record<Lifecycle,boolean>;
  reveal:'grow'|'staged'; followCamera:boolean; showStations:boolean; direction:DrawingDirection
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

function makePath(lines:DrawingPoint[][],closed=false){
  const path=new Path2D()
  for(const points of lines){
    points.forEach(([x,y],index)=>{
      if(index===0)path.moveTo(x,y)
      else path.lineTo(x,y)
    })
    if(closed)path.closePath()
  }
  return path
}

export function referencePaths(base:MetroAtlas['base'],project:(point:Position)=>DrawingPoint){
  const paths={parks:new Path2D(),water:new Path2D(),river:new Path2D(),admin:new Path2D(),road:new Path2D()}
  for(const {kind,geometry:g} of base){
    const polygon=g.type==='Polygon'||g.type==='MultiPolygon'
    const target=kind==='base_green'?paths.parks:kind==='base_water'?polygon?paths.water:paths.river:
      kind==='base_admin'?paths.admin:paths.road
    const rings=g.type==='Polygon'?g.coordinates:g.type==='MultiPolygon'?g.coordinates.flat():parts(g)
    for(const ring of rings){
      let last:DrawingPoint|undefined
      for(let i=0;i<ring.length;i++){
        const point=project(ring[i])
        if(!last)target.moveTo(...point)
        else if(i===ring.length-1||Math.hypot(point[0]-last[0],point[1]-last[1])>22)target.lineTo(...point)
        else continue
        last=point
      }
      if(polygon)target.closePath()
    }
  }
  return paths
}

export function paintReference(ctx:CanvasRenderingContext2D,paths:ReturnType<typeof referencePaths>,scale:number,dark:boolean,city:boolean){
  ctx.save()
  if(city){
    ctx.fillStyle=dark?'#174242':'#deebdb';ctx.fill(paths.parks,'evenodd')
    ctx.strokeStyle=dark?'#294259':'#d3dadd';ctx.lineWidth=.72/scale;ctx.stroke(paths.road)
  }
  ctx.fillStyle=dark?'#134363':'#c3dded';ctx.fill(paths.water,'evenodd')
  ctx.strokeStyle=dark?'#235475':'#b9d5e8';ctx.lineWidth=1.3/scale;ctx.stroke(paths.river)
  ctx.setLineDash([4/scale,4/scale]);ctx.lineWidth=.7/scale
  ctx.strokeStyle=dark?'#426380':'#b0bbc6';ctx.stroke(paths.admin)
  ctx.restore()
}

export function picture(canvas:HTMLCanvasElement,lines:HistoryLine[],boundary:Boundary|undefined,
  options:PictureOptions,playback:ReturnType<typeof historyPlayback>,base?:MetroAtlas['base']) {
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error(t("视频画布不可用"))
  const width=canvas.width, height=canvas.height
  const unit=Math.min(width,height)/720
  const pad=36*unit
  const hasHeader=!!options.title||options.showDate||options.count!=='none'
  const top=(hasHeader?133:42)*unit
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
  const project=localProjection([(west+east)/2,(south+north)/2])
  const backdrop=base&&(options.base==='city'||options.base==='water')?referencePaths(base,project):undefined
  const extent=project([east,north])
  const overview=Math.min((width-pad*3)/Math.max(1500,extent[0]*2),(bottom-top-2*pad)/Math.max(1500,extent[1]*2))
  const ringPaths=boundary?(boundary.geometry.type==='Polygon'?[boundary.geometry.coordinates]:boundary.geometry.coordinates)
    .map(rings=>makePath(rings.map(points=>points.map(project)),true)):[]
  const plotCenterX=width/2
  const plotCenterY=(top+bottom)/2
  // Draw fixed cartography once. The camera crops this layer while the rail
  // paths, dates, symbols and station names are rendered at output resolution.
  const background=document.createElement('canvas')
  const resolution=Math.min(2.5,4400/Math.max(width,height))
  background.width=Math.ceil(width*resolution*1.36)
  background.height=Math.ceil((bottom-top)*resolution*1.36)
  const bg=background.getContext('2d')
  if(!bg)throw new Error(t("无法创建出图画布"))
  const density=overview*resolution
  bg.translate(background.width/2,background.height/2)
  bg.scale(density,-density)
  for(const boundary of ringPaths){
    bg.fillStyle=colors.land;bg.fill(boundary,'evenodd')
    bg.strokeStyle=colors.outline;bg.lineWidth=unit/overview;bg.stroke(boundary)
  }
  if(backdrop)paintReference(bg,backdrop,overview*1.6/unit,options.dark,options.base==='city')

  const plots=lines.map(({history,color,stations},index)=>{
    const paths=new Map<string,{path:Path2D;points:DrawingPoint[]}>()
    const edges=new Map<string,DrawingEdge>()
    for(const [id,geometry] of Object.entries(history.edges)){
      const pieces=parts(geometry).map(points=>points.map(project)).filter(points=>points.length>=2)
      const points=pieces.reduce<DrawingPoint[]>((longest,part)=>part.length>longest.length?part:longest,[])
      if(!points.length)continue
      paths.set(id,{path:makePath(pieces),points})
      if(pieces.length===1){
        const [from,to]=drawingEndpoints(history.drawing_edges?.[id])
        edges.set(id,{id,from,to,points})
      }
    }
    const marks=stations?.map(station=>({name:station.name,point:project(station.point)}))??[]
    return {history,color:color??historyColor(history.color,index),paths,edges,stations:marks,markers:stationOffsets(edges,marks)}
  }) satisfies (MotionLayer & {paths:Map<string,{path:Path2D;points:DrawingPoint[]}>;markers:ReturnType<typeof stationOffsets>})[]

  let lastStage:string|undefined
  let scene:ReturnType<typeof historyScene>
  let motion:ReturnType<typeof planHistoryMotion>|undefined
  const cameraEnds=new Map<string,DrawingPoint|undefined>()
  const stages=[...new Set(lines.flatMap(line=>line.history.events.map(event=>event.date)))].sort()
  function previousCenter(stage:string){
    for(let i=stages.length-1;i>=0;i--){
      const date=stages[i]
      if(date>=stage)continue
      if(!cameraEnds.has(date)){
        const prior=planHistoryMotion(plots,date,options.visible,options.direction)
        cameraEnds.set(date,prior.sample(.999999)?.camera)
      }
      const point=cameraEnds.get(date)
      if(point)return point
    }
  }
  let prior:DrawingPoint|undefined
  return (progress:number)=>{
    const frame=playback.frame(progress)
    if(frame.stage!==lastStage||!scene){
      scene=historyScene(lines,frame.stage,options.visible,options.count)
      motion=options.reveal==='grow'?planHistoryMotion(plots,frame.stage,options.visible,options.direction):undefined
      prior=options.followCamera&&motion?previousCenter(frame.stage):undefined
      if(motion)cameraEnds.set(frame.stage,motion.sample(.999999)?.camera)
      lastStage=frame.stage
    }
    const head=motion?.sample(frame.growth)
    const camera=motion?.sample(Math.min(frame.growth,.999999))?.camera
    const ease=Math.min(1,frame.growth/.22)
    const blend=ease*ease*(3-2*ease)
    const follow=options.followCamera&&options.reveal==='grow'
    const center:DrawingPoint=follow?(camera&&prior?interpolate(prior,camera,blend):camera??prior??[0,0]):[0,0]
    const scale=overview*(follow?2.1:1)
    const shiftX=plotCenterX-center[0]*scale
    const shiftY=plotCenterY+center[1]*scale
    const screen=([x,y]:DrawingPoint)=>[shiftX+x*scale,shiftY-y*scale] as DrawingPoint
    const view=()=>ctx.transform(scale,0,0,-scale,shiftX,shiftY)
    const write=(label:string,point:DrawingPoint,color:string,weight:number)=>{
      const [x,y]=screen(point)
      if(x<pad-4||x>width-pad||y<top||y>bottom)return
      ctx.font=`${weight} ${13*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
      ctx.strokeStyle=colors.background;ctx.fillStyle=color;ctx.lineWidth=4*unit
      ctx.strokeText(label,x+7*unit,y-9*unit,width/3);ctx.fillText(label,x+7*unit,y-9*unit,width/3)
    }

    ctx.fillStyle=colors.background;ctx.fillRect(0,0,width,height)
    ctx.save()
    ctx.beginPath();ctx.rect(pad,top,width-2*pad,bottom-top);ctx.clip()
    const bx=background.width*scale/density,by=background.height*scale/density
    ctx.drawImage(background,shiftX-bx/2,shiftY-by/2,bx,by)
    if(options.base==='grid'){
      ctx.lineWidth=unit;ctx.strokeStyle=colors.grid
      ctx.beginPath()
      const grid=44*unit
      for(let x=pad+(shiftX%grid+grid)%grid;x<=width-pad;x+=grid){ctx.moveTo(x,top);ctx.lineTo(x,bottom)}
      for(let y=top+(shiftY%grid+grid)%grid;y<=bottom;y+=grid){ctx.moveTo(pad,y);ctx.lineTo(width-pad,y)}
      ctx.stroke()
    }
    ctx.save();view()
    ctx.lineJoin='round';ctx.lineCap='round'
    const labels:{name:string;point:DrawingPoint}[]=[]
    const marks:{name:string;point:DrawingPoint;color:string}[]=[]
    const stroke=(path:Path2D,type:Lifecycle,color:string,highlight:boolean)=>{
      ctx.setLineDash(dash[type].map(metric=>metric*unit/scale))
      if(highlight){
        ctx.strokeStyle=color;ctx.globalAlpha=.26;ctx.lineWidth=11*unit/scale;ctx.stroke(path)
      }
      ctx.globalAlpha=type==='disused'||type==='unknown' ? .58 : 1
      ctx.strokeStyle=color;ctx.lineWidth=(type==='operating'?4.5:3.25)*unit/scale;ctx.stroke(path)
      ctx.globalAlpha=1
    }
    for(const [index,plot] of plots.entries()){
      const states=scene.states[index].edges
      if(options.showFuture){
        ctx.strokeStyle=colors.ghost;ctx.lineWidth=1.5*unit/scale;ctx.setLineDash([2*unit/scale,5*unit/scale])
        for(const [id,edge] of plot.paths)if(!states.has(id))ctx.stroke(edge.path)
      }
      let labelPoints:DrawingPoint[]=[]
      for(const [id,event] of states){
        const type=lifecycle(event)
        const edge=plot.paths.get(id)
        if(!edge||!options.visible[type])continue
        const trace=motion?.drawn(index,id,frame.growth)
        let path=edge.path
        let points=edge.points
        if(trace&&trace.offset<trace.path.length){
          const before=motion?.states[index].before.get(id)
          if(before&&options.visible[lifecycle(before)])stroke(edge.path,lifecycle(before),plot.color,false)
          if(trace.offset<=0)continue
          const tip=pointAlong(trace.path,trace.offset)
          points=[...trace.path.points.slice(0,tip.index+1),tip.point]
          if(trace.reverse)points.reverse()
          path=makePath([points])
        }
        stroke(path,type,plot.color,options.highlight&&event.date===frame.stage)
        if(points.length>labelPoints.length)labelPoints=points
      }
      if(labelPoints.length&&options.showLabels)labels.push({name:plot.history.name,point:labelPoints[Math.floor(labelPoints.length/2)]})
      if(options.showStations&&plot.stations.length){
        for(const marker of plot.markers){
          const event=states.get(marker.id)
          if(!event||!options.visible[lifecycle(event)])continue
          const partial=motion?.drawn(index,marker.id,frame.growth)
          const before=motion?.states[index].before.get(marker.id)
          if(partial&&(!before||!options.visible[lifecycle(before)])&&
            partial.offset<(partial.reverse?partial.path.length-marker.offset:marker.offset))continue
          marks.push({name:marker.name,point:marker.point,color:plot.color})
        }
      }
    }
    ctx.restore()
    const boxes:number[][]=[]
    for(const mark of marks){
      const [x,y]=screen(mark.point)
      if(x<pad||x>width-pad||y<top||y>bottom)continue
      ctx.fillStyle='#fff';ctx.strokeStyle=mark.color;ctx.lineWidth=1.55*unit
      ctx.beginPath();ctx.arc(x,y,3.2*unit,0,Math.PI*2);ctx.fill();ctx.stroke()
      const w=(mark.name.length*13+14)*unit
      if(head&&[head.last?.name,head.next?.name].includes(mark.name)||x+w>width-pad||y-20*unit<top||
        boxes.some(([left,right,at])=>left<x+w&&right>x&&Math.abs(at-y)<18*unit))continue
      boxes.push([x,x+w,y]);write(mark.name,mark.point,colors.ink,500)
    }
    for(const {name,point} of labels)write(name,point,colors.ink,650)
    if(head){
      const [x,y]=screen(head.point)
      ctx.setLineDash([])
      ctx.fillStyle=head.color;ctx.globalAlpha=.30;ctx.beginPath();ctx.arc(x,y,11*unit,0,Math.PI*2);ctx.fill()
      ctx.globalAlpha=1;ctx.strokeStyle=colors.background;ctx.lineWidth=2*unit
      ctx.beginPath();ctx.arc(x,y,5*unit,0,Math.PI*2);ctx.fill();ctx.stroke()
      if(options.showStations){
        for(const [index,station] of [head.last,head.next].entries()){
          if(!station)continue
          const [sx,sy]=screen(station.point)
          ctx.fillStyle=index?colors.background:head.color
          ctx.strokeStyle=head.color;ctx.lineWidth=1.5*unit
          ctx.beginPath();ctx.arc(sx,sy,3.5*unit,0,Math.PI*2);ctx.fill();ctx.stroke()
          write(station.name,station.point,colors.ink,550)
        }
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
    const shownDate=frame.date===frame.stage?scene.changes.map(({event})=>
      (event as {display_date?:string}).display_date??event.date).sort((a,b)=>b.length-a.length)[0]:undefined
    const header=[options.showDate?shownDate??frame.date:'',options.count==='none'?'':t(options.count==='open'?'已开通分期':'可见分期')+'  '+t("{0} 条线路 · {1} 个分期",scene.networks,scene.sections)]
      .filter(Boolean).join('   /   ')
    if(header)ctx.fillText(header,pad,(options.title?102:70)*unit,width-2*pad)
    const changed=scene.changes.filter(({event})=>options.visible[lifecycle(event)]).slice(0,3).map(({event,line})=>line+' · '+event.name).join(' / ')
    if(changed&&options.showLabels){
      ctx.font=`500 ${13*unit}px "Microsoft YaHei UI",system-ui,sans-serif`
      ctx.fillStyle=colors.subtle;ctx.fillText(changed,pad,top-10*unit,width-2*pad)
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
      const near=head&&options.showStations&&[head.last?.name,head.next?.name].filter(Boolean).join(' → ')
      if(near)ctx.fillText(t("沿线参考站点")+'  '+near,pad,y+23*unit,width-2*pad)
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
    {extension:'webm',type:['video/webm;codecs=vp8','video/webm;codecs=vp9','video/webm'].find(type=>MediaRecorder.isTypeSupported(type))},
    {extension:'mp4',type:['video/mp4;codecs=avc1.420028','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type))},
  ].flatMap(({extension,type})=>type?[{extension,type}]:[])
}

export async function recordBuildVideo(canvas:HTMLCanvasElement,draw:ReturnType<typeof picture>,
  seconds:number,type:string,signal:AbortSignal,progress:(ratio:number)=>void,fps=60) {
  signal.throwIfAborted()
  draw(0)
  const stream=canvas.captureStream(fps)
  let recorder:MediaRecorder|undefined
  let frame=0
  let cancel:()=>void=()=>{}
  let fail:(error:unknown)=>void=()=>{}
  try {
    const chunks:Blob[]=[]
    recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:fps===60?12_000_000:7_000_000})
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
    let lastFrame=-1,lastReport=-1
    capture.start(1000)
    const tick=(now:number)=>{
      try {
        const elapsed=(now-start)/1000
        const ratio=Math.min(1,elapsed/seconds)
        const index=Math.floor(elapsed*fps)
        if(index!==lastFrame){draw(ratio);lastFrame=index}
        if(elapsed-lastReport>=.1||ratio===1&&lastReport<seconds){progress(ratio);lastReport=elapsed}
        if(elapsed>=seconds+.45)capture.stop()
        else frame=requestAnimationFrame(tick)
      } catch(error) {
        fail(error)
      }
    }
    frame=requestAnimationFrame(tick)
    const blob=await result
    if(!blob.size)throw new Error(t("录制结果为空"))
    return blob
  } finally {
    cancelAnimationFrame(frame)
    signal.removeEventListener('abort',cancel)
    if(recorder?.state==='recording')recorder.stop()
    stream.getTracks().forEach(track=>track.stop())
  }
}
