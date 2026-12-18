import pathlib,json,collections,itertools,math,time
w=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((w/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel,canon,dp,row
from inventory import track,rail_rows
from independent_scoped import load_region
from rail_batch_search import Port,Budget
from shapely.geometry import Point
from functools import lru_cache
DAYS=('2026-12-03','2026-12-18')
S=['TIU','UFH','TEU','VHH','WXU','YHU']
def save(v,p):p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf8')
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 coords={s:row(b,'station',s)[3:5] for s in S}
 x,y=zip(*coords.values())
 scope=(min(x)-.07,min(y)-.055,max(x)+.07,max(y)+.07)
 load_region(c,scope)
 @lru_cache(None)
 def tags(e):
  q=track(g,e); return (q[0],q[1],json.loads(q[7]))
 def cxy(e,f):
  q=gs(e)[1].interpolate(f,normalized=True);return q.x,q.y
 cert={}; phys={}; station={}
 for s,(x,y) in coords.items():
  pp={}; cc={}; domain=[]; cent=Point(x,y); k=111195*math.cos(math.radians(y))
  for e,_ in rail_rows(g,(x-.004,y-.004,x+.004,y+.004)):
   if e not in c.graph.edges:continue
   way,cl,tag=tags(e)
   a,z,m,d,f,r=c.graph.edges[e]
   l=gs(e)[1]
   u=l.project(cent,normalized=True);dist=k*l.distance(cent)
   if dist>380 or m<12 or tag.get('railway:traffic_mode')=='freight':continue
   allowed=tag.get('name')=='杭台高速线' or tag.get('service')=='siding' or not tag.get('name')
   if not allowed:continue
   for v in sorted({round(max(.015,min(u,.985)),7),round(max(.015,min(u-.06,.985)),7),round(max(.015,min(u+.06,.985)),7)}):
    xx,yy=cxy(e,v); distance=math.hypot((xx-x)*k,(yy-y)*111195)
    if distance>345:continue
    pa=contact(g,gs,s,e,v)
    for d,possible in [(True,f),(False,r)]:
     if not possible:continue
     a0=(e,d)
     obj=(distance,Port(e,d,v,way))
     if a0 not in pp or distance<pp[a0][0]:pp[a0]=obj
     if pa['positive'] and (a0 not in cc or distance<cc[a0][0]):cc[a0]=obj
    domain.append(dict(edge=e,way=way,f=v,distance=distance,mapped_faces=pa['positive']))
  cert[s]=[p[1] for p in sorted(cc.values(),key=lambda z:z[0])[:30]]
  certkeys={(z.edge,z.direction) for z in cert[s]}
  phys[s]=cert[s]+[q[1] for q in sorted(pp.values(),key=lambda z:z[0]) if (q[1].edge,q[1].direction) not in certkeys][:22]
  station[s]=dict(name=row(b,'station',s)[1],mapped=len(cert[s]),topology=len(phys[s]),candidates=domain)
  print(s,station[s]['name'],'face',len(cert[s]),'topology',len(phys[s]),flush=True)
 plans=b.execute("select id,day from run where code='G7503' and day in (?,?) and record='dated_plan' order by day",DAYS).fetchall()
 clocks={}
 for rid,d in plans:
  ss=stops(b,rid)
  seq=next(i for i,r in enumerate(ss) if r[2]=='TIU')
  assert [r[2] for r in ss[seq:]]==S
  clocks[d]=[z[4]-a[5] for a,z in itertools.pairwise(ss[seq:])]
 assert clocks[DAYS[0]]==clocks[DAYS[1]] # apply both only after checking target times independently
 rg={}
 for level,sets in [('strict_contacts',cert),('physical_only',phys)]:
  routes=[]; rr=[]
  for i,(a,z) in enumerate(itertools.pairwise(S)):
   dt=clocks[DAYS[0]][i]
   if not sets[a] or not sets[z]:routes.append([]);rr.append(dict(a=a,z=z,status='no_passenger_contact' if level=='strict_contacts' else 'port_empty'));continue
   obj,_=c.search.pair(sets[a],sets[z],coords[a],coords[z],'fast',Budget(27000,36,140,64,.21),max_seconds=dt,repeated=False)
   opts={}
   for q in obj['paths']:
    t=tuple(map(tuple,q['edges']))
    if not c.search.validate([t]) or not 0<travel(c,t,'G7503')<=dt:continue
    mn=collections.Counter()
    for e,d,p,f in t:
     way,cl,tag=tags(e)
     if tag.get('name'):mn[tag['name']]+=c.graph.edges[e][2]*abs(p-f)
    if mn and mn.most_common(1)[0][0]!='杭台高速线':continue
    opts.setdefault(canon(t),t)
   routes.append(list(opts.values())); rr.append(dict(a=a,z=z,status=obj.get('reason'),options=len(opts),duration=dt,exhausted=any(q['exhausted'] for k in ('forward','reverse') for q in obj.get(k,[])),directed=obj.get('directed'),undirected=obj.get('undirected'),paths=list(opts.values())))
   print(level,a,z,obj.get('reason'),len(opts),flush=True)
  rg[level]=dict(segments=rr,joined=dp(routes,c.search.compatible,lambda i,p:0))
 save(dict(day_scope=plans,graph=graph_sig(),area=scope,station_ports=station,tiers=rg,formal_writes=0),P/'r181-g7503-hangtai.json')
