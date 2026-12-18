import pathlib,json,math,collections,itertools,functools,sys,time
from shapely.geometry import Point
ROOT=pathlib.Path(__file__).resolve().parent
W=ROOT.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import row,travel,canon,dp,rail_rows
from throat import load_region,Port,Budget
RUN={'graph':graph_sig(),'day':'2026-12-18','rows':[dict(index=30,id='GTFS:20261218:47000N136600',code='N1366',focus='Yanzhou reversal',at=4,kind='reverse')]}
START=END=1
day=RUN['day']
J=lambda p:json.loads(p.read_text('utf-8-sig'))
def save(a,x):
 p=ROOT/('r170-yanzhou-reverse-case-%03d-%s.json'%(a['index'],a['code']))
 q=p.with_suffix('.next')
 q.write_text(json.dumps(x,ensure_ascii=False,indent=1),encoding='utf8');q.replace(p)
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g)
 c=Scoped(g,b,())
 @functools.lru_cache(None)
 def contact_faces(s,e,f):
  try:return contact(g,gs,s,e,f)['positive']
  except (ValueError,TypeError,LookupError):return []
 @functools.lru_cache(None)
 def pos(e,f):
  q=gs(e)[1].interpolate(f,normalized=True)
  return (q.x,q.y)
 def transform_print(a,x):
  print('%d/100 %s %s'%(a['index'],a['code'],x.get('state')),flush=True)
 @functools.lru_cache(None)
 def mid_ports(s,cap=24):
  _,_,_,x,y,_=row(b,'station',s);bbox=(x-.008,y-.006,x+.008,y+.006)
  if s=='IEP':
   refs=[('dc059edf-1a9d-5965-8823-c97003da7f82',.65,'adjacent platform line 1103938977 to siding track 6, boundary not mapped'),
         ('33fd532f-cd65-55de-b168-1df0b1308908',.35,'adjacent platform line 1103938978 to siding track 5, boundary not mapped')]
   return tuple((0,e,d,f,[desc]) for e,f,desc in refs if not c.edge(e) for d in (True,False) if c.graph.edges[e][4 if d else 5]),False
  pool=[]
  for e,_ in rail_rows(g,bbox):
   if c.edge(e):continue
   G=gs(e)[1];length=c.graph.edges[e][2];f=G.project(Point(x,y),normalized=True)
   for off in (0,-35,35,-70,70,-130,130,-220,220):
    v=f+off/max(length,1)
    if not 1e-4<v<1-1e-4:continue
    xy=pos(e,v);m=111195*math.hypot((xy[0]-x)*math.cos(math.radians(y)),xy[1]-y)
    if m>710:continue
    faces=contact_faces(s,e,v)
    if faces:
     for di in (True,False):
      if c.graph.edges[e][4 if di else 5]:pool.append((m,e,di,v,faces))
     break
  return tuple(sorted(pool)[:cap]),len(pool)>cap
 @functools.lru_cache(None)
 def bridge(s,origin,stop,arrival):
  _,_,_,x,y,_=row(b,'station',s)
  load_region(c,(x-.083,y-.065,x+.083,y+.065))
  a,z= (origin,stop) if arrival else (stop,origin)
  A=Port(*a,'fixed');Z=Port(*z,'mapped adjacent face')
  search,_=c.search.pair([A],[Z],pos(a[0],a[2]),pos(z[0],z[2]),'mixed',
      Budget(6000,18,18,3,.034),max_seconds=700,repeated=False)
  paths=tuple(tuple(map(tuple,v['edges'])) for v in search['paths'])
  truncated=bool(search.get('candidate_limit')) or any(v.get('exhausted') for k in ('forward','reverse') for v in search.get(k,[]))
  return paths,truncated
 def patch(side,ss,old,mid,minutes,code):
  port=mid[1:4];_,_,_,x,y,_=row(b,'station',ss)
  results=[];limit=False;bands=set()
  for k in (range(len(old)-1,-1,-1) if side else range(len(old))):
   e,di,a,z=old[k];f=(a+z)/2;xy=pos(e,f)
   m=111195*math.hypot((xy[0]-x)*math.cos(math.radians(y)),xy[1]-y)
   band=next((j for j in (950,1900,3500,5800) if m<=j),None)
   if band is None or m<360 or band in bands:continue
   bands.add(band)
   p=old[:k]+((e,di,a,f),) if side else ((e,di,f,z),)+old[k+1:]
   L,t=bridge(ss,(e,di,f),port,side);limit|=t
   for v in L:
    q=c.search.validate([p,v] if side else [v,p])
    if q and len(q)==len({v[0] for v in q}) and 0<travel(c,q,code)<=minutes:results.append(tuple(q))
  return results,limit
 for a in RUN['rows'][START-1:END]:
  I=a['id']; code=a['code']; st=stops(b,I)
  B=dict(index=a['index'],id=I,code=code,graph=RUN['graph'],day=day,focus=a['focus'])
  if row(b,'run',I)[11]:
   B['state']='already_bound';save(a,B);transform_print(a,B);continue
  if a['kind']=='two_legal_alternatives':
   obj=J(W/'r149-dinghu-ports'/'r149-exact-stop-proof.json')[I]
   Z=obj['alternatives'];assert all(v['legal_whole'] for v in Z)
   joins=[]
   for q in Z:
    L=list(map(lambda p:tuple(map(tuple,p)),q['paths']))
    assert len(L)==len(st)-1 and not any(c.edge(e) for p in L for e,*_ in p)
    full=c.search.validate(L);assert full and len(full)==len({v[0] for v in full})
    assert all(0<travel(c,p,code)<=z[4]-x[5] for (x,z),p in zip(itertools.pairwise(st),L))
    joins.append(dict(way_by_stop=[gs(p[-1][0])[0] for p in L],held=q['held'],witness=q['witness'],paths=L))
   B.update(state='two_whole_routes_need_evidence',candidates=joins)
   save(a,B);transform_print(a,B);continue
  i=a['at']; assert 0<i<len(st)-1; s=st[i][2]; print(st,flush=True)
  dt=[z[4]-x[5] for x,z in itertools.pairwise(st)]; L=[]
  t0=time.monotonic()
  for m,(x,z) in enumerate(itertools.pairwise(st)):
   C={}
   for p in c.legs(x[2],z[2],code[0])[0]:
    full=c.search.validate([p.edges])
    if full and len(full)==len({v[0] for v in full}) and 0<travel(c,p.edges,code)<=dt[m]:C[canon(p.edges)]=tuple(p.edges)
   L.append(list(C.values()))
  B['baseline_counts']=list(map(len,L));B['timetable']=st
  if not all(L):
   B.update(state='missing_leg_in_current_catalog',missing=[i for i,x in enumerate(L) if not x])
   save(a,B);transform_print(a,B);continue
  ports,limited=mid_ports(s)
  B['station_ports']=[dict(way=gs(e)[0],f=f,dir=d,contact=faces,dist=m) for m,e,d,f,faces in ports]
  if not ports:
   B.update(state='no_mapped_passenger_contact',scope='local graph catalogue remains untouched')
   save(a,B);transform_print(a,B);continue
  trials={}
  for P in ports:
   if time.monotonic()-t0>100:limited=True;break
   A=[];Z=[]
   for p in L[i-1][:8]:
    q,t=patch(True,s,p,P,dt[i-1],code);limited|=t;A+=q
   if not A:continue
   rev=(P[0],P[1],not P[2],P[3],P[4])
   for p in L[i][:8]:
    q,t=patch(False,s,p,rev,dt[i],code);limited|=t;Z+=q
   if not Z:continue
   assert len(st)==7
   for l,r in itertools.product(set(A),set(Z)):
    if l[-1][0]!=r[0][0] or l[-1][1]==r[0][1] or abs(l[-1][3]-r[0][2])>1e-8:continue
    both=set(x[0] for x in l).intersection(x[0] for x in r)
    shared_m=sum(c.graph.edges[e][2] for e in both)
    if shared_m>10000:continue
    join=lambda old,new:bool(c.search.validate([[old],[new]]))
    left=dp(L[:i-1]+[[l]],join,lambda a,p:0)
    right=dp([[r]]+L[i+1:],join,lambda a,p:0)
    whole=(left.get('status')=='complete' and right.get('status')=='complete')
    trials[tuple(v[:2] for v in l+r)]=dict(
     route=[l,r],whole=whole,full=(left['paths']+right['paths']) if whole else None,way=gs(P[1])[0],contact_score=2,port=P,wait_seconds=st[i][5]-st[i][4],
     holds=['实际换向待证','两端停点待核'],common_rail_m=round(shared_m))
  B.update(state=('explicit_reversal_candidate_not_operational_proof' if trials else 'search_budget_or_branch_unresolved' if limited else 'no_join_in_tested_station_window'),
   search_limited=limited,options=sorted(trials.values(),key=lambda d:(not d['whole'], d['contact_score']))[:8],whole_count=sum(d['whole'] for d in trials.values()),whole_ways=sorted({d['way'] for d in trials.values() if d['whole']}),distinct_routes=len(trials),operational_event=dict(kind='reversal',station=s,arrival=st[i][4],departure=st[i][5],authorized_scope=I,evidence='owner identified station reversal; exact track not specified'),formal_writes=0)
  save(a,B);transform_print(a,B)
