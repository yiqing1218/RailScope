import test from 'node:test'
import assert from 'node:assert/strict'
import {mapLineInspection} from '../apps/desktop/src/map-line-inspection.ts'

const line=(id,cls='railway')=>({id,kind:'line',class:cls})
const item=(kind,id,memberships=[],reference)=>({entity:{kind,id,memberships,map_line_reference:reference&&{line:reference}}})
const a=line('a'), b=line('b'), c=line('c')
test('a selected business line or station does not trigger another lookup',async()=>{
  for(const kind of ['line','station','road']){
    const picked=item(kind,'x',[a])
    assert.equal(await mapLineInspection(picked,()=>assert.fail('unexpected lookup')),picked)
  }
})
test('a track opens its unique business line, not the service or the track',async()=>{
  const picked=item('rail','edge',[line('service','train'),a])
  const full=item('line','a')
  assert.equal(await mapLineInspection(picked,async id=>{assert.equal(id,'a');return full}),full)
})
test('unique same-name and number reference is used only as fallback',async()=>{
  const picked=item('rail','edge',[],a),full=item('line','a')
  assert.equal(await mapLineInspection(picked,async()=>full),full)
})
test('ambiguous railway remains an object; coordinated metro directions share one dossier',async()=>{
  const raw=item('rail','edge',[a,b])
  assert.equal(await mapLineInspection(raw,()=>assert.fail('unexpected lookup')),raw)
  const metro=item('metro','edge',[a,b])
  assert.equal(await mapLineInspection(metro,async()=>({...item('line','a'),map_service_group:[b]})).then(x=>x.entity.id),'a')
  assert.equal(await mapLineInspection(metro,async()=>({...item('line','a'),map_service_group:[c]})),metro)
})
test('a missing or mismatched lookup keeps the original object inspector',async()=>{
  const picked=item('metro','edge',[a])
  assert.equal(await mapLineInspection(picked,async()=>{throw Error('not found')}),picked)
  assert.equal(await mapLineInspection(picked,async()=>item('line','wrong')),picked)
})
