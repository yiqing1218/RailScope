import {test} from 'node:test'
import assert from 'node:assert/strict'
import {singleTrack} from '../apps/desktop/src/history-appearance.ts'
import {buildUrbanPalette,urbanLinePaint} from '../apps/desktop/src/urban-palette.ts'
import {historyGroups,snapshotFeatures} from '../apps/desktop/src/map-history-model.ts'

test('map route colors win, duplicate directions agree, and city names isolate line numbers',()=>{
  const colors=[{color:'#FF6900',source:'osm:relation:7'}]
  const palette=buildUrbanPalette([
    {id:'out',name:'7号线：美兰湖 → 花木路',code:'7',network:'上海地铁',colors},
    {id:'back',name:'7号线：花木路 → 美兰湖',code:'7',network:'上海地铁',colors},
  ])
  const route=urbanLinePaint(palette,'上海 · 7号线')
  assert.deepEqual(route,{color:'#ff6900',origin:'snapshot',sources:['osm:relation:7']})
  assert.equal(palette.byService.get('out'),route)
  assert.equal(palette.byService.get('back'),route)
  assert.equal(urbanLinePaint(palette,'7号线','北京')?.color,'#f6c582')
  assert.equal(urbanLinePaint(palette,'崇明线','上海')?.color,'#65417d')
  assert.equal(urbanLinePaint(palette,'市域机场联络线','上海')?.origin,'reference')
  assert.equal(urbanLinePaint(palette,'7号线'),undefined)
})

test('conflicting snapshot colors are left for the source to distinguish',()=>{
  const palette=buildUrbanPalette([
    {id:'a',name:'13号线',code:'13',network:'上海地铁',colors:[{color:'#ff0000',source:'osm:relation:1'}]},
    {id:'b',name:'13号线',code:'13',network:'上海地铁',colors:[{color:'#0000ff',source:'osm:relation:2'}]},
  ])
  assert.equal(palette.byService.has('a'),false)
  assert.equal(urbanLinePaint(palette,'13号线','上海'),undefined)
})

test('an operating segment and a construction extension use the same line paint',()=>{
  const palette=buildUrbanPalette([{id:'route',name:'7号线',code:'7',network:'上海地铁',
    colors:[{color:'#ff6900',source:'osm:relation:7'}]}])
  const geometry={type:'LineString',coordinates:[[121,31],[121.01,31.01]]}
  const tracks=[{id:'a',name:'上海地铁7号线',status:'operating',color:'#ed6f00',geometry},
    {id:'b',name:'上海地铁7号线',status:'construction',geometry}]
  const groups=historyGroups({tracks,snapshot:'sample'},[],true,[],palette)
  const painted=snapshotFeatures(groups,'all').features.map(feature=>feature.properties)
  assert.deepEqual(painted,[{status:'operating',color:'#ff6900'},{status:'construction',color:'#ff6900'}])
})

test('coincident reverse running track collapses but a distinct branch remains',()=>{
  const alignment=[[121,31],[121.012,31]]
  const reverse=[[121.01198,31.00007],[121.00001,31.00007]]
  const branch=[[121,31],[121.003,31],[121.006,31.003]]
  const result=singleTrack([alignment,reverse,branch],coordinates=>({type:'LineString',coordinates}))
  assert.deepEqual(result,[alignment,branch])
})
