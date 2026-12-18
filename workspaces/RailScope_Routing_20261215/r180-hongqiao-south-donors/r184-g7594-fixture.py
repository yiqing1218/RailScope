import pathlib,json
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
s=(W/'r144-corridor-repair'/'v646_fixture.py').read_text('utf-8')
a=s.index(" q=J(P/'V646-north-through.json')");z=s.index(' f=P/',a)
s=s[:a]+""" d=J(P/'r184-g7594-anqing-exact-anchor.json')
 assert d['graph']==graph_sig() and len(d['results'])==2
 q={'data':[]}
 for v in d['results']:
  assert v['pairs'] and v['whole']['status']=='complete'
  q['data'].append(dict(id=v['id'],code='G7594',day=v['day'],suzhou_seq=v['aqh_seq'],variants=[dict(paths=v['whole']['paths'],legal_whole=True)]))
"""+s[z:]
s=s.replace("'native-v646'","'r184-g7594-native'").replace("r144:","r184:").replace("r144-","r184-").replace("   assert not any(h['seq']==s for h in holds)","   assert len({v[0] for v in merged})==len(merged) and holds and not any(h['seq']==s for h in holds) and r[11] is None")
exec(compile(s,str(P/'r184-g7594-fixture.py'),'exec'))
