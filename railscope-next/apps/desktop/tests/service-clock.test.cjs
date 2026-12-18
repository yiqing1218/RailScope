const assert=require('node:assert/strict')
const test=require('node:test')
const {formatServiceClock}=require('../src/service-clock.ts')
test('calendar offsets stay distinct at midnight boundaries',()=>{
  for(const [seconds,label] of [[81600,'22:40'],[85740,'23:49'],[86400,'次日 00:00'],[86700,'次日 00:05'],[172799,'次日 23:59'],[172800,'第三日 00:00'],[181320,'第三日 02:22'],[198300,'第三日 07:05'],[259200,'+3日 00:00'],[-60,'前日 23:59'],[null,'—']])
    assert.equal(formatServiceClock(seconds),label)
})
