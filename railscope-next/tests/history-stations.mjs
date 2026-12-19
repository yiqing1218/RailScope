import assert from 'node:assert/strict'
import test from 'node:test'
import {stationsAtDate} from '../apps/desktop/src/history-stations.ts'

test('dated station orders preserve extensions, delayed openings and names',()=>{
  const main='main-phase',extension='extension-phase'
  const station=(seq,name,section_id)=>({seq,name,section_id,current:true})
  const opening=(date,section,extra={})=>({date,section,status:'operating',source:'publication',...extra})
  const line={
    stations:[station(1,'新站名',main),station(2,'补开站',main),station(1,'延伸站',extension)],
    events:[opening('2020-01-01',main),
      opening('2021-03-01','infill',{kind:'甩站补开',origin:'补开站',destination:'补开站'}),
      opening('2022-04',extension)],
    station_events:[{section_id:main,seq:1,date:'2021-02-01',kind:'rename',name:'新站名',previous_name:'旧站名'}],
  }
  const names=date=>stationsAtDate(line,date).map(item=>item.displayName)
  assert.deepEqual(names('2019-12-31'),[])
  assert.deepEqual(names('2021-01-31'),['旧站名'])
  assert.deepEqual(names('2021-02-01'),['新站名'])
  assert.deepEqual(names('2021-03-01'),['新站名','补开站'])
  assert.deepEqual(names('2022-04-29'),['新站名','补开站'])
  assert.deepEqual(names('2022-04-30'),['新站名','补开站','延伸站'])
})
