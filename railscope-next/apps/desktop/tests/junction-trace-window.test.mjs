import assert from 'node:assert/strict'
import {tracePageCount,traceWindow,traceWindows} from '../src/junction-trace-window.ts'
const clips=Array.from({length:338},(_,n)=>[String(n),n%2===0,n%2===0?0:1,n%2===0?1:0])
const pages=[...traceWindows(clips)]
assert.equal(tracePageCount(clips.length),4)
assert.deepEqual(pages.flatMap(p=>p.request.slice(p.overlap)),clips)
for(let i=1;i<pages.length;i++)assert.deepEqual(pages[i].request[0],pages[i-1].request.at(-1))
for(const p of pages)assert.ok(p.request.length<=128)
assert.deepEqual(traceWindow([],99).request,[])
assert.deepEqual(traceWindow(clips,99),pages.at(-1))
assert.deepEqual(traceWindow(clips,-1),pages[0])
console.log('4 bounded pages; exact cover and each retained boundary passed')
