const test=require('node:test')
const assert=require('node:assert/strict')
const {mapCorridorCandidate,requestMapCorridorPick}=require('../src/map-corridor-pick.ts')
const edge={id:'stable-edge',kind:'rail',class:'conventional',status:'operating',has_edge:true,name:'画面股道'}
const line={id:'stable-line',kind:'line',class:'railway',status:'unknown',has_edge:false,name:'干线'}
test('physical rail click retains edge identity, not an inferred parent line',()=>{
  const picked=mapCorridorCandidate('A',{...edge,memberships:[line]})
  assert.equal(picked.edgeId,'stable-edge')
  assert.equal(picked.lineId,undefined)
  assert.deepEqual(requestMapCorridorPick(picked,'A',17),
    {requestId:17,edgeId:'stable-edge',lineId:undefined,lineName:'画面股道'})
})
test('a canonical railway line may be chosen directly, not a display-only service',()=>{
  const picked=mapCorridorCandidate('A',line)
  assert.equal(picked.lineId,'stable-line')
  assert.equal(picked.edgeId,undefined)
  assert.equal(mapCorridorCandidate('A',{...line,class:'train'}),undefined)
})
test('unrelated clicks and stale snapshots cannot reach the editor',()=>{
  for(const changed of [{kind:'station'},{kind:'metro'},{has_edge:false},{status:'construction'},{class:'unknown'}])
    assert.equal(mapCorridorCandidate('A',{...edge,...changed}),undefined)
  assert.equal(requestMapCorridorPick(mapCorridorCandidate('A',edge),'B',18),undefined)
  assert.equal(requestMapCorridorPick(undefined,'A',18),undefined)
})
