import pathlib,json
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8').split('plans={}')[0])
s=(W/'r144-corridor-repair'/'v646_fixture.py').read_text('utf-8')
a=s.index(" q=J(P/'V646-north-through.json')");z=s.index(' f=P/',a)
s=s[:a]+""" d=J(P/'R189-D3141-huian-exact-osm-stop.json')
 assert d['graph']==graph_sig() and len(d['alternatives'])==2
 q={'data':[]}
 for v in d['alternatives']:
  assert v['real_platform_unresolved']
  q['data'].append(dict(id=v['id'],code='D3141',day=v['day'],suzhou_seq=v['seq'],variants=[dict(paths=v['paths'],legal_whole=True)]))
"""+s[z:]
s=s.replace("'native-v646'","'r189-d3141-native'").replace("r144:","r189:").replace("r144-","r189-")
s=s.replace("   assert not any(h['seq']==s for h in holds)","   assert len({v[0] for v in merged})==len(merged) and any(h['seq']==s and h['station']=='HNS' for h in holds) and r[11] is None")
g=dict(globals(),__file__=str(P/'r189-huian-fixture.py'))
exec(compile(s,str(P/'r189-huian-fixture.py'),'exec'),g)
