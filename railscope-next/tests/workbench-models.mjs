import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { historyPlayback, historyScene, historyTimeline } from '../apps/desktop/src/history-model.ts'
import { drawingEndpoints, planHistoryMotion } from '../apps/desktop/src/history-motion.ts'
import { drawingTrails, measureDrawing, pointAlong } from '../apps/desktop/src/rail-drawing.ts'
import { anchoredDistance, plotSegments, retime } from '../apps/desktop/src/run-chart-model.ts'
import { defaultDrawing, stationSchematic, stationWarp } from '../apps/desktop/src/station-schematic.ts'
import {trainColor} from '../apps/desktop/src/train-color.ts'
import {platformBox} from '../apps/desktop/src/yard-platform.ts'
import {terminalBranches,arrangeTracks,routeStroke,destination,yardPorts,yardVerticalFrame} from '../apps/desktop/src/yard-network.ts'
import {blendPaths,nodeLayout} from '../apps/desktop/src/yard-nodes.ts'
import {horizontalPlan,turnout} from '../apps/desktop/src/yard-plan.ts'
import {historyGroups,historyMapStage,snapshotFeatures} from '../apps/desktop/src/map-history-model.ts'

test('short dead ends prune as a chain, without cutting the platform band or a through connection',()=>{
  const edge=(id,from,to,a,b,kind='siding')=>({id,kind,from,to,points:[[a,0],[b,1]],meters:b-a})
  const tracks=[edge('m','A','J',0,250,'main'),edge('n','J','B',250,700,'main'),
    edge('x','J','P',250,310),edge('y','P','Q',310,410),edge('z','J','B',250,360),
    edge('station','A','Y',-30,0),edge('cross','J','T',250,280,'crossover')]
  const pruned=(limit,keep=[])=>[...terminalBranches(tracks,[-100,100],limit,new Set(keep))].sort()
  assert.deepEqual(pruned(220),['x','y'])
  assert.deepEqual(pruned(150),[])
  assert.deepEqual(pruned(220,['x']),[])
  assert.deepEqual(pruned(0),[])
})

test('tapered platform uses one axis-aligned box with clearance to both neighboring tracks',()=>{
  const ring=[[0,3],[90,-4],[110,7],[80,19],[0,9],[0,3]]
  const rails=[[[-5,0],[115,0]],[[-5,12],[115,12]]]
  const {x,y,width,height,center}=platformBox(ring,rails,1)
  assert.ok(y>0&&height>0&&y+height<12)
  assert.ok(Math.hypot(center[0]-x-width/2,center[1]-y-height/2)<1e-9)
  assert.deepEqual(ring[1],[90,-4])
})

test('stable train colors are portable hex values and distinguish consecutive codes',()=>{
  const values=['G1','G2','G3','D1','C1002','C1003','K1','Z1','T1'].map(trainColor)
  assert.equal(new Set(values).size,values.length)
  assert.ok(values.every(value=>/^#[a-f0-9]{6}$/.test(value)))
  assert.equal(trainColor(' g1 '),values[0])
})

test('current-only geometry is never painted as a historical opening',()=>{
  const line={id:'archive',context:{type:'LineString',coordinates:[[121,31],[121.01,31]]},
    history:{name:'示例',edges:{},events:[{code:'a',date:'2001-01-01',edge_ids:[],status:'operating'}]}}
  const groups=historyGroups(undefined,[line],false,[])
  assert.equal(snapshotFeatures(groups,'all').features.length,1)
  assert.equal(historyMapStage([line],'2001-01-01',[121,31])({growth:1}).features.features.length,0)
})

test('main map history uses per-edge dates and keeps undated and planned tracks in snapshot views',()=>{
  const edge=(id,name,status,start_date)=>({id,name,status,start_date,from_node:id+'a',to_node:id+'b',
    geometry:{type:'LineString',coordinates:[[121,31],[121.01,31],[121.01,31.01]]}})
  const dated=edge('a','上海地铁14号线','operating','2021-12-30')
  const track=edge('b','上海轨道交通14号线','operating',null)
  const planned=edge('c','南枫线','planned',null)
  const groups=historyGroups({snapshot:'sample',tracks:[dated,track,planned]},[],true,['20号线'])
  assert.equal(groups.length,3)
  const line=groups.find(item=>item.name==='14号线').lines[0]
  assert.deepEqual(line.history.events[0].edge_ids,['a'])
  assert.equal(snapshotFeatures(groups,'all').features.length,3)
  assert.equal(snapshotFeatures(groups,'planned').features.length,1)
  const draw=historyMapStage([line],'2021-12-30',[121,31])
  assert.equal(draw({growth:0}).features.features.length,0)
  const middle=draw({growth:.75})
  assert.ok(middle.center&&middle.features.features[0].geometry.coordinates.at(-1)[1]<31.01)
  assert.deepEqual(draw({growth:1}).features.features[0].geometry,dated.geometry)
})

test('yard frames enlarge thin platforms and fit approaches intersecting the sides',()=>{
  const narrow=yardVerticalFrame([[[-450,20],[450,20]],[[-450,-20],[450,-20]]],200,.2,400)
  assert.ok(narrow.scale>.6)
  const tall=yardVerticalFrame([[[0,0],[200,3500]],[[0,0],[-450,-3500]]],200,.2,400)
  assert.ok(tall.scale<.15)
  const figures=[{object:{id:'a',name:'京沪高铁'},points:[[-200,50],[200,50]]}]
  const lines={bridge:{name:'丹昆特大桥',edges:['a']},rail:{name:'京沪高铁',edges:['a']}}
  assert.deepEqual(yardPorts({lines},{},figures,{x:-100,y:0,width:200,height:100},0).map(port=>port.name),['京沪高铁','京沪高铁'])
})

test('multiple curved mains become distinct horizontal rows and each siding inherits its attached main',()=>{
  const tracks=[
    {id:'a',kind:'main',from:'A',to:'J',points:[[-900,80],[0,60]]},
    {id:'b',kind:'main',from:'J',to:'B',points:[[0,60],[500,100],[900,60]]},
    {id:'c',kind:'main',from:'C',to:'D',points:[[-900,-90],[0,-120],[900,-20]]},
    {id:'d',kind:'siding',from:'J',to:'S',points:[[0,60],[240,-70]]},
  ]
  const plan=horizontalPlan(tracks,[-160,180],2,45)
  const [a,b,c,d]=plan.tracks.map(t=>t.points)
  for(const path of [a,b,c]){
    const body=path.filter(([x])=>x>=-160&&x<=180)
    assert.ok(body.length>=2&&body.every(p=>p[1]===body[0][1]))
  }
  assert.ok(b.some(([x,y])=>x>180&&y!==b[0][1]))
  assert.deepEqual(a.at(-1),b[0])
  assert.notEqual(a[0][1],c[0][1])
  assert.deepEqual(d[0],b[0])
  assert.equal(plan.owners.get('S').lane,plan.mainRows.get('a'))
  for(const angle of [30,45,60]){
    const p=turnout([0,0],[150,30],angle)
    assert.ok(Math.abs(Math.atan2(p[2][1]-p[1][1],p[2][0]-p[1][0])*180/Math.PI-angle)<.001)
  }
  const adjusted=arrangeTracks(plan.tracks,{pins:{J:[15,15]},learn:true},[-160,180],plan)
  assert.deepEqual(adjusted.paths.get('a').at(-1),adjusted.paths.get('b')[0])
  assert.equal(adjusted.factor,1)
  assert.deepEqual(adjusted.paths.get('d')[0],adjusted.paths.get('b')[0])
  assert.notEqual(d[0][1],d[1][1])
  assert.ok(adjusted.inferred>0)
})

test('a diverging main read first cannot steal the straight through pair at a turnout',()=>{
  const tracks=[
    {id:'spur',kind:'main',from:'J',to:'S',points:[[0,0],[280,98]]},
    {id:'left',kind:'main',from:'A',to:'J',points:[[-500,0],[0,0]]},
    {id:'right',kind:'main',from:'J',to:'B',points:[[0,0],[550,0]]},
  ]
  for(const input of [tracks,[...tracks].reverse()]){
    const plan=horizontalPlan(input,[-100,100],2,30)
    assert.equal(plan.mainRows.get('left'),plan.mainRows.get('right'))
    assert.notEqual(plan.mainRows.get('left'),plan.mainRows.get('spur'))
    const result=arrangeTracks(plan.tracks,{pins:{J:[5,12]},learn:true},[-100,100],plan)
    const [a,b,c]=result.paths.get('spur')
    assert.deepEqual(a,result.paths.get('left').at(-1))
    assert.deepEqual(a,result.paths.get('right')[0])
    assert.equal(b[1],c[1])
    assert.ok(Math.abs((b[1]-a[1])/(b[0]-a[0])-Math.tan(Math.PI/6))<1e-8)
  }
})

test('an independent oblique main preserves its bearing without joining the throat rows',()=>{
  const plan=horizontalPlan([
    {id:'body',kind:'main',from:'A',to:'B',points:[[-500,0],[0,0],[500,0]]},
    {id:'crossing',kind:'main',from:'C',to:'D',independent:true,points:[[-420,380],[-250,0],[-80,-380]]},
  ],[-100,100],2,45)
  assert.ok(plan.mainRows.has('body'))
  assert.ok(!plan.mainRows.has('crossing'))
  assert.ok(!plan.mainNodes.has('C'))
  const points=plan.tracks.find(track=>track.id==='crossing').points
  assert.ok(points.every((point,i)=>!i||point[0]>points[i-1][0]&&point[1]<points[i-1][1]))
})

test('a crossover leaves and meets both mains diagonally, and only joins at physical ends',()=>{
  const [a,b,c,d]=turnout([100,0],[0,20],45,true,true)
  assert.deepEqual([a,d],[[100,0],[0,20]])
  assert.equal(b[1],c[1])
  assert.ok(Math.abs(b[0]-90)<1e-8&&Math.abs(c[0]-10)<1e-8)
  const bend=turnout([0,0],[100,20],45,true)[1]
  assert.ok(Math.abs(bend[0]-20)<1e-8&&bend[1]===20)
  assert.deepEqual(turnout([0,0],[5,20],45,true),[[0,0],[5,20]])
})

test('parallel platform tracks with the same two switch nodes separate at the switches',()=>{
  const tracks=[20,40].map(y=>({id:String(y),kind:'siding',from:'J',to:'K',
    points:[[-400,0],[-110,y],[110,y],[400,0]]}))
  const [near,far]=horizontalPlan(tracks,[-120,120],2,45).tracks.map(t=>t.points)
  assert.deepEqual(near[0],far[0])
  assert.deepEqual(near.at(-1),far.at(-1))
  assert.equal(near[1][1],near[0][1])
  assert.ok(far[1][1]>far[0][1]&&far.at(-2)[1]>far.at(-1)[1])
  const oneEnd={id:'s',kind:'siding',from:'S',to:'T',points:[[-470,0],[-120,60],[100,60]]}
  const layout=horizontalPlan([oneEnd],[-120,120],2,45)
  const path=layout.tracks[0].points
  assert.ok(path.filter(p=>p[0]>=-120).every(p=>p[1]===path.at(-1)[1]))
})

test('scissors crossovers stay distinct between their four switch nodes',()=>{
  const plan=horizontalPlan([
    {id:'m',kind:'main',from:'A',to:'B',points:[[0,0],[240,0]]},
    {id:'n',kind:'main',from:'C',to:'D',points:[[0,30],[240,30]]},
    {id:'x',kind:'crossover',from:'A',to:'D',points:[[0,0],[240,30]]},
    {id:'y',kind:'crossover',from:'C',to:'B',points:[[0,30],[240,0]]},
  ],[-100,100],2,45)
  const [m,n,x,y]=plan.tracks.map(t=>t.points)
  assert.deepEqual(x,[m[0],n[1]])
  assert.deepEqual(y,[n[0],m[1]])
  assert.equal(plan.mainNodes.size,4)
})

test('intermediate stations orient terminal labels from the projected endpoints',()=>{
  const line={origin:'城北路',destination:'银都路',origin_point:[121.2,31.4],destination_point:[121.38,31.09]}
  assert.equal(destination(line,'上海虹桥','left',[121.32,31.196],-87),'城北路')
  assert.equal(destination(line,'上海虹桥','right',[121.32,31.196],-87),'银都路')
  const through={name:'(原)沪杭线',origin:'上海',destination:'笕桥',origin_point:[121.451,31.252],edges:['a']}
  const ports=yardPorts({lines:{L:through},name:'上海虹桥',center:[121.32,31.196]}, {},
    [{object:{id:'a',name:'沪昆线'},points:[[-120,60],[120,60]]}],{x:-100,y:0,width:200,height:120},0,-87)
  assert.deepEqual(ports.map(p=>[p.name,p.label]),[['沪昆线','上海'],['沪昆线','笕桥']])
  assert.equal(through.name,'(原)沪杭线')
})

test('graph fitting predicts two-dimensional node movement only through physical neighbors',()=>{
  const tracks=[
    {id:'a',from:'A',to:'J',points:[[0,0],[125,0]]},
    {id:'b',from:'J',to:'B',points:[[125,0],[260,30]]},
    {id:'c',from:'J',to:'C',points:[[125,0],[310,-40]]},
    {id:'d',from:'X',to:'Y',points:[[125,0],[150,100]]},
  ]
  const pins={J:[-14,6],A:[0,0]}
  const {offsets}=nodeLayout(tracks,pins,true)
  assert.deepEqual(offsets.get('J'),[-14,6])
  assert.ok(offsets.get('C')[0]<0&&offsets.get('B')[1]>0)
  assert.ok(!offsets.has('X')&&!offsets.has('Y'))
  assert.equal(nodeLayout(tracks,pins,false).inferred,0)
  const result=arrangeTracks(tracks.slice(0,3),{...defaultDrawing,pins},[-120,170])
  assert.equal(result.factor,1)
  assert.deepEqual(result.paths.get('a').at(-1),[111,6])
  for(const id of ['b','c'])assert.deepEqual(result.paths.get(id)[0],[111,6])
  assert.deepEqual(tracks[0].points.at(-1),[125,0])
})

test('schematic paths interpolate geometry and preserve existing crossing counts',()=>{
  const source=[[0,0],[30,60],[120,75],[200,0]]
  const other=[[60,-10],[60,20]]
  const result=arrangeTracks([{id:'a',points:source},{id:'b',points:other}],{strokes:{a:'straight'}},[0,200])
  assert.equal(result.results.get('a').blocked,true)
  assert.deepEqual(result.paths.get('a'),source)
  const chord=routeStroke(source,'straight')
  assert.deepEqual(blendPaths(chord,source,0),chord)
  assert.deepEqual(blendPaths(chord,source,1),source)
  assert.ok(blendPaths(chord,source,.5).some(([x,y])=>x>0&&y>0&&y<60))
  const shifted=arrangeTracks([{id:'a',from:'n',to:'j',points:[[0,0],[100,0]]},
    {id:'b',from:'u',to:'v',points:[[0,8],[100,8]]}],{pins:{j:[0,24]}},[0,200])
  assert.ok(shifted.factor<1&&shifted.paths.get('a').at(-1)[1]<8)
})

test('direction labels follow explicit line membership and allow manual corrections',()=>{
  const line={name:'京沪高铁',origin:'北京南',destination:'上海虹桥',edges:['a']}
  assert.equal(destination(line,'上海虹桥站'),'北京南')
  assert.equal(destination(line,'南京南'),'')
  const layout={name:'上海虹桥',lines:{L:line}}
  const figures=[{object:{id:'a'},points:[[-180,42],[20,52]]},{object:{id:'b'},points:[[20,0],[240,60]]}]
  const plot={x:-100,y:0,width:200,height:100}
  const ports=yardPorts(layout,{directions:{L:{left:'人工去向'}}},figures,plot,0)
  assert.equal(ports.length,1)
  assert.equal(ports[0].side,'left')
  assert.equal(ports[0].label,'人工去向')
  assert.equal(ports[0].point[0],-100)
})

test('distance gaps stay open and arrival/departure keep the midnight dwell', () => {
  const stops=[
    {departure_time_s:86220,distance_m:0},
    {arrival_time_s:86340,departure_time_s:86460,distance_m:1000},
    {arrival_time_s:86640,distance_m:null},
    {arrival_time_s:87000,distance_m:3000},
  ]
  const plot=plotSegments(stops,true)
  assert.equal(plot.missing,1)
  assert.deepEqual(plot.segments.map(points=>points.map(point=>point.time)),[[86220,86340,86460],[87000]])
  assert.deepEqual(plotSegments(stops,false).segments.map(points=>points.length),[5])
  const leg={edge_id:'stable-edge',start_distance_m:120,end_distance_m:320}
  assert.equal(anchoredDistance({stop_edge_id:leg.edge_id,stop_edge_sequence:0,stop_offset_m:35},[leg]),155)
  assert.equal(anchoredDistance({stop_edge_id:'a different edge',stop_edge_sequence:0,stop_offset_m:35},[leg]),null)
  assert.equal(anchoredDistance({stop_edge_id:leg.edge_id,stop_edge_sequence:0,stop_offset_m:235},[leg]),null)
})

test('dragging a through stop updates its one through time inside the neighboring bounds', () => {
  const stops=[{departure_time_s:86200},{pass_through:true,arrival_time_s:86300,departure_time_s:86300},{arrival_time_s:86500}]
  const moved=retime(stops,1,'arrival_time_s',86700)
  assert.deepEqual(moved[1],{pass_through:true,arrival_time_s:86500,departure_time_s:86500})
  assert.equal(stops[1].departure_time_s,86300)
  assert.equal(retime(stops,1,'arrival_time_s',86300),stops)
})

test('playback includes earlier states and statistics use the latest mappable lifecycle', () => {
  const visible={operating:true,construction:false,planned:true,disused:false,unknown:false}
  const events=[
    {code:'a',date:'2018-12-31',status:'operating',edge_ids:['first']},
    {code:'b',date:'2020-02-29',status:'construction',edge_ids:['second']},
    {code:'lost',date:'2020-02-29',status:'operating',edge_ids:['absent']},
    {code:'a',date:'2020-03-01',status:'disused',edge_ids:['first']},
  ]
  const geometry={type:'LineString',coordinates:[[0,0],[1,1]]}
  const lines=[{id:'line',history:{events,edges:{first:geometry,second:geometry}}}]
  const timeline=historyTimeline(lines,'2020-02-28','2020-03-02')
  assert.deepEqual(timeline,['2020-02-28','2020-02-29','2020-03-01','2020-03-02'])
  for(const timing of ['phases','calendar']){
    const playback=historyPlayback(timeline,timing)
    for(const date of timeline)assert.equal(playback.frame(playback.seek(date)).stage,date)
    const last=playback.seek(timeline.at(-1))
    assert.ok(last<1)
    assert.equal(playback.frame(last).growth,0)
    assert.equal(playback.frame(1).growth,1)
  }
  assert.equal(historyScene(lines,timeline[0],visible,'open').sections,1)
  assert.equal(historyScene(lines,timeline[1],visible,'visible').sections,1)
  assert.equal(historyScene(lines,timeline[2],visible,'open').sections,0)
  assert.equal(historyScene(lines,timeline[2],{...visible,construction:true},'visible').sections,1)
})

test('shared physical endpoints orient curved trails while a coincident unconnected track stays separate', () => {
  const north={id:'a',from:'A',to:'B',points:[[0,0],[300,0],[300,300]]}
  const reversed={id:'b',from:'C',to:'B',points:[[850,300],[300,300]]}
  const disconnected={id:'c',from:'X',to:'Y',points:[[850,300],[1000,450]]}
  const trails=drawingTrails([north,reversed,disconnected])
  assert.deepEqual(trails.map(trail=>trail.map(edge=>[edge.id,edge.reversed])),[[['a',false],['b',true]],[['c',false]]])
  assert.deepEqual(pointAlong(measureDrawing(north.points),450).point,[300,150])
  assert.equal(drawingEndpoints({edge_id:'a',from_node:'A',to_node:'B',interval:[0,.33]})[1],
    drawingEndpoints({edge_id:'a',from_node:'A',to_node:'B',interval:[.33,1]})[0])
})

test('phase drawing starts at the existing connection, visits reference stations, and can run in reverse', () => {
  const first={id:'previous',from:'root',to:'junction',points:[[-400,0],[0,0]]}
  const second={id:'new',from:'end',to:'junction',points:[[400,400],[200,400],[200,0],[0,0]]}
  const prior={code:'first',date:'2020-01-01',status:'operating',edge_ids:[first.id]}
  const current={code:'second',date:'2020-02-01',status:'operating',edge_ids:[second.id]}
  const geometry=edge=>({type:'LineString',coordinates:edge.points})
  const layer={history:{events:[prior,current],edges:{previous:geometry(first),new:geometry(second)}},
    color:'#ff0000',edges:new Map([[first.id,first],[second.id,second]]),
    stations:[{name:'分界',point:[0,5]},{name:'途中站',point:[210,300]},{name:'远处站',point:[700,760]}]}
  const visible={operating:true,construction:true,planned:true,disused:false,unknown:false}
  const motion=planHistoryMotion([layer],current.date,visible,'connection')
  assert.equal(motion.states[0].before.get('previous'),prior)
  assert.equal(motion.drawn(0,'previous',.5),undefined)
  assert.equal(motion.drawn(0,'new',.5).offset,400)
  assert.deepEqual(motion.sample(0).point,[0,0])
  assert.deepEqual(motion.sample(.5).point,[200,200])
  assert.equal(motion.sample(.5).last.name,'分界')
  assert.equal(motion.sample(.5).next.name,'途中站')
  assert.deepEqual(planHistoryMotion([layer],current.date,visible,'reverse').sample(0).point,[400,400])
  assert.ok(motion.sample(.5).follow>0)
  assert.equal(motion.sample(1),undefined)
})

test('station deformation preserves shared nodes, splits at warp boundaries, and respects lateral order', () => {
  const settings={...defaultDrawing,body_scale:.5,left_scale:2,right_scale:1,track_spacing:2,straighten:1}
  const warp=stationWarp(settings,[-200,300],[[-450,0],[100,80],[400,120]])
  const drawn=warp.path([[-500,10],[500,30]])
  assert.equal(drawn.length,7)
  assert.deepEqual(drawn[0],warp.point([-500,10]))
  assert.deepEqual(drawn.at(-1),warp.point([500,30]))
  assert.deepEqual(drawn.map(point=>point[0]),[...drawn].map(point=>point[0]).sort((a,b)=>a-b))
  assert.ok(warp.point([100,9])[1]<warp.point([100,18])[1])
  const layout={center:[121,31],mode:'rail',radius_m:1500,nodes:{j:[121,31]},objects:[]}
  const schematic=stationSchematic(layout,settings,0)
  const a=schematic.path([[120.99,31.00001],[120.99999,31.00001]],null,'j')
  const b=schematic.path([[121.00001,30.99999],[121.015,31.002]],'j',null)
  assert.deepEqual(a.at(-1),b[0])
})
