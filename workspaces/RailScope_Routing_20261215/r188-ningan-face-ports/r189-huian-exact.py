import pathlib,json, math
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8').split('plans={}')[0])
from frontier_exact import travel,actual_legs,getpath
from shapely.geometry import Point
z=json.loads((P/'R189-huian-osm-meta.json').read_text('utf8'))
m={(x['type'],x['id']):x for x in z['elements']}
node=m['node',6760264247];way=m['way',720315675];other=m['way',377637944]
assert node['id'] in way['nodes'] and node['id'] not in other['nodes']
assert max(node['timestamp'],way['timestamp'])<'2026-12-03'
assert node['tags']['public_transport']=='stop_position' and node['tags']['train']=='yes'
p0=Point(node['lon'],node['lat']); F=old/'r185-D3141-native'
out={'graph':graph_sig(),'alternatives':[],'formal_writes':0,'status':'mapped_stop_position_matched; real passenger siding/face unverified'}
with opened(BASE) as b,opened(CAN) as g,opened(F/'research.sqlite') as f:
 gs,_=sources(g);c=Scoped(g,b,())
 e='ca0b4f5b-884a-57e9-9328-fc63de3e33a6'
 q,geom=gs(e);assert q=="osm:way:720315675"
 nearest=geom.project(p0,normalized=True)
 gap=geom.distance(p0)*111195
 assert gap<.03
 for w in json.loads((F/'cases.json').read_text('utf8')):
  rid=w['id'];ss=stops(b,rid);assert ss==stops(f,rid); i=next(j for j,t in enumerate(ss) if t[2]=='HNS')
  L=[tuple(z) for z in getpath(f,actual_legs(f,rid,ss))]
  assert not any(c.edge(e) for p in L for e,*_ in p)
  assert c.search.validate(L)
  a=L[i-1][-1]; b0=L[i][0]
  assert a[:2]==b0[:2] and a[0]==e and abs(a[3]-b0[2])<1e-7
  assert min(a[2],b0[3])<nearest<max(a[2],b0[3])
  L[i-1]=L[i-1][:-1]+((e,a[1],a[2],nearest),)
  L[i]=((e,a[1],nearest,b0[3]),)+L[i][1:]
  merged=c.search.validate(L)
  assert merged and len({r[0] for r in merged})==len(merged)
  dt=(ss[i][4]-ss[i-1][5],ss[i+1][4]-ss[i][5]);secs=(travel(c,L[i-1],'D3141'),travel(c,L[i],'D3141'))
  assert all(0<t<=v for t,v in zip(secs,dt))
  facts=contact(g,gs,'HNS',e,nearest)
  assert not facts['positive'], 'geometry now mapped; reassess independent gate'
  assert not g.execute('select 1 from source_object where ref=?',('osm:node:6760264247',)).fetchall()
  out['alternatives'].append(dict(id=rid,day=w['day'],seq=i,rows=[i,i+1],exact_external_node='osm:node:6760264247',exact_canonical_edge=e,real_platform_unresolved=True,offset_from_old_m=abs(nearest-a[3])*geom.length*111195,cross_source_geometry_difference_m=gap,former_fraction=a[3],new_fraction=nearest,seconds=secs,limit=dt,paths=L))
  print(w['day'],'mapped source point',round(gap,4),'move',round(out['alternatives'][-1]['offset_from_old_m'],2),secs,'real boarding track unresolved',flush=True)
(P/'R189-D3141-huian-exact-osm-stop.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
