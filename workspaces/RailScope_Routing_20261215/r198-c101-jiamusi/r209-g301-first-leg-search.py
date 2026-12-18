import collections,json,itertools,runpy,math
from pathlib import Path
P=Path(__file__).resolve().parent
G=runpy.run_path(str(P/'apply-dated-reuse.py')); globals().update({k:G[k] for k in ('opened','BASE','CAN','Scoped','graph_sig','calls','run','js')})
from frontier_exact import travel,sources
from throat import load_region,Port,Budget
R='GTFS:20261203:240000G30140'; T='GTFS:20261218:240000G30140'
C='205bfdcce0ca955e1d26bbe92c2506c0'
with opened(BASE) as b,opened(CAN) as c:
 co=b.execute('select parts,meters,verification,source from corridor where id=?',[C]).fetchone()
 S=Scoped(c,b,()); gs,_=sources(c); ss=calls(b,R); assert ss==calls(b,T)
 x=next(x for x in json.loads((P/'R202-diamond-bypass-secondary.json').read_text('utf8'))['results'] if x.get('example')=='G301')
 good=next([tuple(q) for q in y['whole_leg']] for y in x['candidates'] if y['whole_leg'])
 def plus(e):
  L=[tuple(q) for q in json.loads(e) if abs(q[2]-q[3])>1e-8]
  if any(S.edge(q[0]) for q in L):return []
  return L
 for q in good:S.edge(q[0])
 onward=[good]+[plus(b.execute('select edges from leg where id=?',[i]).fetchone()[0]) for i in json.loads(co[0])[2:]]
 assert all(onward)
 direct=S.search.validate(onward); print('onward',bool(direct),flush=True)
 starts={}
 for i,p,e in b.execute('select id,profile,edges from leg where origin=? and destination=?',(ss[0][1],ss[1][1])):
  L=plus(e)
  if not L:continue
  edge,dir,f,z=L[0]
  starts[(edge,dir,f)]=(i,p)
 e,di,F,_=good[0]; target=Port(e,di,F,'same as validated Beijing West departure')
 def pt(e,f):
  g=gs(e)[1].interpolate(f,normalized=True);return g.x,g.y
 tx,ty=pt(e,F)
 load_region(S,(116.265,39.845,116.460,39.943))
 results=[]; traced=[]
 for (e,di,F),(i,p) in starts.items():
  tf=pt(e,F)
  print('start',i,p,tf,'goal',tx,ty,flush=True)
  a=Port(e,di,F,'unchanged Beijing candidate origin')
  for profile in ('mixed','classic','fast'):
   raw,_=S.search.pair([a],[target],tf,(tx,ty),profile,Budget(36_000,12,25,5,.024),max_seconds=840,repeated=False)
   print(i,profile,len(raw['paths']),raw.get('candidate_limit'),[(q.get('exhausted'),q.get('visited')) for q in raw.get('forward',[])+raw.get('reverse',[])],flush=True)
   for v in raw['paths']:
    L=[tuple(q) for q in v['edges']]
    if not L or L[-1][0]!=target.edge or L[-1][1]!=target.direction or abs(L[-1][3]-target.fraction)>1e-8:continue
    V=S.search.validate([L]+onward)
    bound=travel(S,L,'G301'); key=(tuple(L),profile)
    if key in traced:continue
    traced.append(key)
    item=dict(first=L,profile=profile,origin_source_leg=i,sec=bound,strict_whole=bool(V),full=V if V else None)
    results.append(item)
    print('CANDIDATE',i,profile,len(L),bound,item['strict_whole'],flush=True)
   if any(q['strict_whole'] for q in results):break
 doc=dict(graph=graph_sig(),read_only=True,onward_valid=bool(direct),target=[target.edge,target.direction,target.fraction],cases=results)
 (P/'R209-g301-first-leg-search.json').write_text(js(doc)+'\n',encoding='utf8')
