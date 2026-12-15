import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { metroOperations, preferredMetroLine } from '../apps/desktop/src/urban-operations.ts'

test('the city workspace only loads metro data and never falls back to a railway date', () => {
  const result=metroOperations({
    services:[{id:'r',mode:'rail'},{id:'m',mode:'metro'}],
    corridors:[{id:'r',version:1,mode:'rail'},{id:'m',version:1,mode:'metro'},{id:'unknown',version:1}],
    runs:[{id:'r1',service_id:'r'},{id:'m1',service_id:'m',service_date:'2026-11-23'},
      {id:'pending',service_id:'m',service_date:'2026-11-23'},{id:'orphan',service_id:'unknown'}],
    dates:['2026-12-03','2026-11-23'],dates_by_mode:{rail:['2026-12-03'],metro:['2026-11-23']},
    latest_run_dates:{'r:1':'2026-12-03','m:1':'2026-11-23'},
    assignments:[{run_id:'m1'},{run_id:'r1'}],cycles:[],stock_types:[],trainsets:[],scenarios:[]
  })
  assert.deepEqual(result.runs.map(r=>r.id),['m1','pending'])
  assert.deepEqual(result.corridors.map(c=>c.id),['m'])
  assert.deepEqual(result.dates,['2026-11-23'])
  assert.deepEqual(result.latest_run_dates,{'m:1':'2026-11-23'})
  assert.deepEqual(result.assignments.map(a=>a.run_id),['m1'])
})

test('opens Shanghai line 7 first when present, otherwise a playable metro line', () => {
  const old={id:'old',mode:'metro',corridors:[{id:'older',version:2}]}
  const empty={id:'empty',mode:'metro',corridors:[{id:'empty',version:1}]}
  const seven={id:'metro:reference:shanghai-metro:7',mode:'metro',corridors:[{id:'s7',version:1}]}
  assert.equal(preferredMetroLine([empty,old,seven],{}),seven.id)
  assert.equal(preferredMetroLine([empty,old],{'older:2':'2026-11-23'}),old.id)
  assert.equal(preferredMetroLine([],{}),undefined)
})
