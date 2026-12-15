import {test} from 'node:test'
import assert from 'node:assert/strict'
import {lineDisplayColor,singleTrack} from '../apps/desktop/src/history-appearance.ts'

test('Shanghai operator colors are stable across archived and direction labels',()=>{
  assert.equal(lineDisplayColor('7号线：美兰湖 → 花木路','上海'),'#ed6f00')
  assert.equal(lineDisplayColor('上海 · 7号线'),'#ed6f00')
  assert.equal(lineDisplayColor('7号线','北京'),undefined)
})

test('coincident reverse running track collapses but a distinct branch remains',()=>{
  const alignment=[[121,31],[121.012,31]]
  const reverse=[[121.01198,31.00007],[121.00001,31.00007]]
  const branch=[[121,31],[121.003,31],[121.006,31.003]]
  const result=singleTrack([alignment,reverse,branch],coordinates=>({type:'LineString',coordinates}))
  assert.deepEqual(result,[alignment,branch])
})
