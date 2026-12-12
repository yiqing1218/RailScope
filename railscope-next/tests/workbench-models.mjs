import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { dateAt, historyScene, historyTimeline, ratioAt } from '../apps/desktop/src/history-model.ts'
import { anchoredDistance, plotSegments, retime } from '../apps/desktop/src/run-chart-model.ts'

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
  for(const timing of ['phases','calendar'])for(const date of timeline)assert.equal(dateAt(timeline,ratioAt(timeline,date,timing),timing),date)
  assert.equal(historyScene(lines,timeline[0],visible,'open').sections,1)
  assert.equal(historyScene(lines,timeline[1],visible,'visible').sections,1)
  assert.equal(historyScene(lines,timeline[2],visible,'open').sections,0)
  assert.equal(historyScene(lines,timeline[2],{...visible,construction:true},'visible').sections,1)
})
