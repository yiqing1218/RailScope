import pathlib,json
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
s=(W/'r144-corridor-repair'/'v646_fixture.py').read_text('utf-8')
a=s.index(" q=J(P/'V646-north-through.json')");z=s.index(' f=P/',a)
s=s[:a]+""" q={'data':[]}
 for day in ('2026-12-03','2026-12-18'):
  v=J(P/'r182-g7503-exact-tail'/(day+'-G7503.json'))
  assert v['raw_exact'] and v['whole']['status']=='complete' and v['strict_faces']['status']!='complete'
  q['data'].append(dict(id=v['id'],code='G7503',day=day,suzhou_seq=-1,variants=[dict(paths=v['whole']['paths'],legal_whole=True)]))
"""+s[z:]
s=s.replace("'native-v646'","'r182-g7503-native'").replace("r144:","r182:").replace("r144-","r182-").replace("   assert not any(h['seq']==s for h in holds)","   assert len({v[0] for v in merged})==len(merged) and holds and r[11] is None")
exec(compile(s,str(P/'r182-g7503-fixture.py'),'exec'))
