import pathlib,json
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
s=(W/'r144-corridor-repair'/'v646_fixture.py').read_text('utf-8')
a=s.index(" q=J(P/'V646-north-through.json')");z=s.index(' f=P/',a)
s=s[:a]+""" d=J(old/'r184-g7594-anqing-exact-anchor.json')
 new=J(P/'R188-station-face-paired.json')
 assert d['graph']==new['graph']==graph_sig()
 q={'data':[]}
 for v in d['results']:
  t=sorted((r for r in new['results'] if r['id']==v['id'] and r['station']=='OMH' and r['complete']),key=lambda r:r['port']['f'])
  assert len(t)==2 and len({(r['port']['edge'],r['direction']) for r in t})==1
  selected=t[0];proof=selected['complete'][0]
  p=v['whole']['paths'][:]
  p[5:7]=[proof['in_path'],proof['out_path']]
  q['data'].append(dict(id=v['id'],code='G7594',day=v['day'],suzhou_seq=6,variants=[dict(paths=p,legal_whole=True)]))
"""+s[z:]
s=s.replace("'native-v646'","'r188-g7594-native'").replace("r144:","r188:").replace("r144-","r188-")
s=s.replace("   assert not any(h['seq']==s for h in holds)","   assert len({v[0] for v in merged})==len(merged) and len(holds)==11 and any(h['station']=='TJH' for h in holds) and not any(h['seq']==s for h in holds) and r[11] is None")
g=dict(globals(),__file__=str(P/'r188-fixture.py'))
exec(compile(s,str(P/'r188-fixture.py'),'exec'),g)
