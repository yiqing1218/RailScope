import json,pathlib,itertools,collections
w=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((w/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import canon,travel,row,dp
from inventory import track
from functools import lru_cache
names=[('AQH','TJH',[['IYH']]),('TJH','OMH',[['WHH'],['RVH'],['RVH','WHH']])]
def write(v,p):p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf8')
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 @lru_cache(None)
 def opts(a,z):
  t=[]
  for k in ('G','D','C'):
   for v in c.legs(a,z,k)[0]:
    p=tuple(v.edges)
    if not any(c.edge(e) for e,*_ in p) and c.search.validate([p]):t.append(p)
  return list({canon(p):p for p in t}.values())
 @lru_cache(None)
 def tag(e):
  t=track(g,e)
  j=json.loads(t[7]); return (j.get('name'),j.get('maxspeed'),t[0],j.get('service'))
 @lru_cache(None)
 def info(t):
  n=collections.Counter();speed=collections.Counter();length=0.
  for e,d,a,z in t:
   name,spd,way,serv=tag(e); met=c.graph.edges[e][2]*abs(z-a); length+=met
   if name:n[name]+=met
   speed[str(spd)]+=met
  return dict(distance_km=round(length/1000,2),line_km={k:round(v/1000,2) for k,v in n.most_common(8)},speed_km={k:round(v/1000,2) for k,v in speed.most_common()})
 days=[]
 for rid,day in b.execute("select id,day from run where day in ('2026-12-03','2026-12-18') and code='G7594'"):
  ss=stops(b,rid); record=[]
  for a,z,variants in names:
   i=next(k for k,s in enumerate(ss) if s[2]==a and ss[k+1][2]==z)
   dt=ss[i+1][4]-ss[i][5]
   raw=sorted((travel(c,p,'G7594'),p) for p in opts(a,z))
   mixes=[]
   for route in variants:
    seq=[a,*route,z]; layers=[opts(q,v) for q,v in itertools.pairwise(seq)]
    n=0; picks={}
    for group in itertools.product(*layers):
     checked=c.search.validate(group)
     if not checked or len({e for e,*_ in checked})!=len(checked):continue
     t=tuple(checked);tm=travel(c,t,'G7594'); n+=1
     picks.setdefault(canon(t),(tm,t))
    mixes.append(dict(through=route,per_leg=list(map(len,layers)),total=n,picks=list(picks.values())))
   r0={canon(p):[t,p] for t,p in raw}
   for item in mixes:
    for t,p in item['picks']:r0.setdefault(canon(p),[t,p])
   ranks=sorted(r0.values())
   rows=[dict(seconds=round(t,2),pass_time=0<t<=dt,**info(p),faces=[face['positive'] for face in (contact(g,gs,a,p[0][0],p[0][2]),contact(g,gs,z,p[-1][0],p[-1][3]))],path=p) for t,p in ranks[:8]]
   r=dict(seq=i,a=a,z=z,duration=dt,direct_archive_count=len(raw),via_models=[{k:v for k,v in d.items() if k!='picks'} for d in mixes],options=rows,total=len(ranks),fits=sum(0<t<=dt for t,p in ranks))
   print(day,a,z,dt,'direct',len(raw),'combine',[(x['through'],x['per_leg'],x['total']) for x in mixes],'fits',r['fits'],[(x['seconds'],x['distance_km'],x['line_km'],x['faces']) for x in rows[:2]],flush=True)
   record.append(r)
  days.append(dict(day=day,id=rid,rows=record))
 write(dict(graph=graph_sig(),records=days,formal_writes=0,waypoints_not_timetable=True),P/'r181-g7594-ningan-passes.json')
