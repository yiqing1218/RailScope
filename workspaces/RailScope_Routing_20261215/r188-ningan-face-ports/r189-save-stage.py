import pathlib,json,collections,datetime
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import for_day,applicable,actual_legs,getpath
fit=P/'r188-g7594-native'; src=json.loads((P/'R188-station-face-paired.json').read_text('utf8'))
ready=json.loads((fit/'receipt.json').read_text('utf8'))
assert ready['native_runs']==2 and ready['original_points']==250 and ready['negative_points']==4
out=[]
with opened(BASE) as b,opened(CAN) as g,opened(fit/'research.sqlite') as f:
 c=Scoped(g,b,())
 for rec in json.loads((fit/'cases.json').read_text('utf8')):
  rid=rec['id'];day=rec['day'];ss=stops(b,rid)
  pa=[tuple(z) for z in getpath(f,actual_legs(f,rid,ss))]
  assert ss==stops(f,rid)
  witness=min((v for v in src['results'] if v['id']==rid and v['station']=='OMH' and v['complete']),key=lambda v:v['port']['f'])
  specs=[]
  for idx in (5,6):
   m=pa[idx]; a,z=ss[idx:idx+2]
   assert not any(c.edge(e) for e,*_ in m) and c.search.validate([m])
   specs.append(dict(id=rid,day=day,seq=idx,stops=[a[2],z[2]],plan_seconds=[a[5],z[4]],
    state='local_candidate_only',evidence=dict(reason='马鞍山东同有向轨临台停车移至既有站台面',track=witness['port'],direction=witness['direction'],native_isolated_frames=ready['original_points'],must_use_paired_rows=[6,7],other_unresolved=11),
    graph_edge_clips=m))
  dest=P/(day+'-stage-r188-maanshandong.json')
  dest.write_text(json.dumps(dict(schema=1,day=day,graph_pack_sha=src['graph'],created=datetime.datetime.now(datetime.timezone.utc).isoformat(),records=specs),ensure_ascii=False,separators=(',',':')),encoding='utf8')
  rr=for_day(dest,day,src['graph'])
  assert sum(len(list(applicable(rr,rid,q['seq'],q['stops'],q['plan_seconds'],lambda t:not c.edge(t),lambda u:bool(c.search.validate([u]))))) for q in specs)==2
  assert not list(applicable(rr,rid+'-foreign',5,specs[0]['stops'],specs[0]['plan_seconds'],lambda _ : True,lambda _ : True))
  assert not list(applicable(rr,rid,5,specs[0]['stops'],[specs[0]['plan_seconds'][0]+60,specs[0]['plan_seconds'][1]],lambda _ : True,lambda _ : True))
  out.append(dict(day=day,run=rid,loaded=2,negative_rules=2))
 print(json.dumps(out,ensure_ascii=False))
