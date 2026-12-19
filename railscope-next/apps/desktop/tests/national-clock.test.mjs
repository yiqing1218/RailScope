import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
const source=await readFile(new URL('../src/national-clock.ts',import.meta.url),'utf8')
const module=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ESNext,module:ts.ModuleKind.ESNext}})
const {beijing,parseBeijing,axisWindow,observe,transition}=await import('data:text/javascript;base64,'+Buffer.from(module.outputText).toString('base64'))
const stamp=parseBeijing('2026-12-19','23:55:00')
const reading=(instant=stamp,monotonic=100)=>({instant,monotonic})
const live={mode:'live',anchor:0,monotonic:0,speed:1}

test('Beijing civil time is UTC+08 and carries through midnight without local-time assumptions',()=>{
 assert.equal(stamp,Date.UTC(2026,11,19,15,55))
 const after=beijing(stamp+900000)
 assert.equal(after.date,'2026-12-20');assert.equal(after.time,'00:10:00')
 assert.equal(beijing(stamp-86400000).date,'2026-12-18')
 assert.ok(Number.isNaN(parseBeijing('2026-02-31')))
})

test('default live, freeze and resume independent from real-time jumps; back to live at exactly 1×',()=>{
 assert.equal(observe(live,reading()),stamp)
 const pause=transition(live,{type:'toggle'},reading())
 assert.equal(pause.mode,'paused')
 assert.equal(observe(pause,reading(stamp+9000,10000)),stamp)
 const configured=transition(pause,{type:'speed',speed:30},reading(stamp+100000,11000))
 assert.equal(configured.mode,'paused');assert.equal(configured.speed,30)
 const replay=transition(configured,{type:'toggle'},reading(stamp+100000,11000))
 assert.equal(replay.mode,'replay')
 assert.equal(observe(replay,reading(stamp-9000000,12000)),stamp+30000)
 const slower=transition(replay,{type:'speed',speed:1},reading(stamp+132000,12000))
 assert.equal(slower.mode,'replay')
 assert.equal(observe(slower,reading(stamp-9000000,13000)),stamp+31000)
 const back=transition(slower,{type:'live'},reading(stamp+900000,13000))
 assert.deepEqual(back,{mode:'live',anchor:stamp+900000,monotonic:13000,speed:1})
})

test('speed changes leave live only for a non-one rate; all seeks freeze absolute time',()=>{
 assert.equal(transition(live,{type:'speed',speed:1},reading()).mode,'live')
 assert.equal(transition(live,{type:'speed',speed:120},reading()).mode,'replay')
 const paused=transition(live,{type:'seek',instant:stamp+900000},reading())
 assert.equal(observe(paused,reading()),stamp+900000)
 assert.equal(transition(paused,{type:'seek',instant:NaN},reading()),paused)
})

test('time-axis scales preserve the underlying instant and reusable 72-hour window',()=>{
 for(const span of [6,24,48,72]){
  const base=axisWindow(stamp,span)
  assert.ok(base<=stamp&&stamp<base+span*3600000)
  assert.equal(beijing(base).time,span===6?'18:00:00':'00:00:00')
 }
 const base=axisWindow(stamp,72)
 assert.equal(axisWindow(stamp+900000,72,base),base)
})
