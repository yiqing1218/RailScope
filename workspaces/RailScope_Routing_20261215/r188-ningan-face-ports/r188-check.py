import pathlib, json, math, itertools, collections, sys
from functools import lru_cache
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel, canon, row
from inventory import rail_rows,track
from independent_scoped import load_region
from rail_batch_search import Port,Budget
from shapely.geometry import Point
places={5:'TJH',6:'OMH'}
j=json.loads((old/'r184-g7594-anqing-exact-anchor.json').read_text('utf8'))
scope=graph_sig();assert j['graph']==scope
out={'graph':scope,'formal':{},'ports':{},'results':[],'formal_writes':0,'rules':'unchanged direction, dates and original stops; exact directed boundary; signed source clips; platform screening unchanged'}
def pp(x,arrival):
 return Port(x[0],x[1],x[3 if arrival else 2],'')
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 for day in ('2026-12-03','2026-12-18'):
  out['formal'][day]=list(b.execute("select count(corridor),count(*) from run where day=? and record='dated_plan'",(day,)).fetchone())
 coords={s:row(b,'station',s)[3:5] for s in ['AQH','TJH','OMH','NKH']}
 x,y=zip(*coords.values())
 load_region(c,(min(x)-.10,min(y)-.18,max(x)+.1,max(y)+.12))
 @lru_cache(None)
 def ct(s,e,f):return contact(g,gs,s,e,f)
 for k,s in places.items():
  x,y=coords[s]; q=Point(x,y); local=[]
  for e,_ in rail_rows(g,(x-.006,y-.006,x+.006,y+.006)):
   if e not in c.graph.edges:continue
   way,cl,*_=track(g,e); d=c.graph.edges[e]
   if cl in {'unknown','yard','freight','spur'} or d[2]<12:continue
   line=gs(e)[1]; f=line.project(q,normalized=True); kx=111195*math.cos(math.radians(y))
   for v in sorted({round(max(.015,min(.985,f+a)),7) for a in (0,-.08,.08,-.16,.16)}):
    h=line.interpolate(v,normalized=True)
    dist=math.hypot((h.x-x)*kx,(h.y-y)*111195)
    if dist>375:continue
    ft=ct(s,e,v)
    if ft['positive']:local.append(dict(way=way,edge=e,f=v,dist=dist,positive=ft['positive'],directions=[a for a,z in ((True,d[4]),(False,d[5])) if z]))
  out['ports'][s]=local
  print('FACE PORTS',s,len(local),len({x['way'] for x in local}),flush=True)
 for v in j['results']:
  sid=v['id'];day=v['day'];ss=stops(b,sid)
  target=[tuple(map(tuple,p)) for p in v['whole']['paths']]
  assert all(s==ss[n][2] for n,s in places.items())
  for p in target:
   for e,*_ in p:c.edge(e)
  assert c.search.validate(target)
  for k,s in places.items():
   for a in out['ports'][s]:
    for d in a['directions']:
     p=Port(a['edge'],d,a['f'],a['way'])
     pre=pp(target[k-1][0],False);post=pp(target[k][-1],True)
     u,z=ss[k-1],ss[k+1]
     tm=[ss[k][4]-u[5],z[4]-ss[k][5]]
     def choose(a,z,xy1,xy2,dt):
      obj,_=c.search.pair([a],[z],xy1,xy2,'fast',Budget(26000,24,60,10,.38),max_seconds=dt,repeated=False)
      opts=[]
      for q in obj['paths']:
       t=tuple(map(tuple,q['edges']))
       if c.search.validate([t]) and 0<travel(c,t,'G7594')<=dt:opts.append(t)
      return opts, obj['reason'],any(x.get('exhausted') for key in ['forward','reverse'] for x in obj.get(key,[]))
     local=ct(s,a['edge'],a['f'])['xy']; ux=coords[u[2]];zx=coords[z[2]]
     L,lr,lcap=choose(pre,p,ux,local,tm[0]);R,rr,rcap=choose(p,post,local,zx,tm[1])
     o=dict(id=sid,day=day,station=s,rows=[k,k+1],port=a,direction=d,local_counts=[len(L),len(R)],reason=[lr,rr],budget=[lcap,rcap],complete=[])
     for t,z0 in itertools.product(L,R):
      q=target[:k-1]+[t,z0]+target[k+1:]
      merged=c.search.validate(q)
      if not merged or len({r[0] for r in merged})!=len(merged):continue
      o['complete'].append(dict(in_path=t,out_path=z0,seconds=[travel(c,t,'G7594'),travel(c,z0,'G7594')]))
      if len(o['complete'])>=3:break
     out['results'].append(o)
   print(day,s,collections.Counter((bool(x['local_counts'][0]),bool(x['local_counts'][1]),bool(x['complete'])) for x in out['results'] if x['day']==day and x['station']==s),flush=True)
   (P/'R188-station-face-paired.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
