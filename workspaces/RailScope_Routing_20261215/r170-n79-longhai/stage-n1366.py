import pathlib,json,math,sqlite3,itertools
from shapely.ops import substring
HERE=pathlib.Path(__file__).resolve().parent
W=HERE.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
O=HERE/'native-n1366'; O.mkdir(exist_ok=False)
def js(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def meter(a,b):return 111195*math.hypot((a[0]-b[0])*math.cos(math.radians((a[1]+b[1])/2)),a[1]-b[1])
def xy_at(P,frac):
 y=P[-1][2]*frac
 for a,z in zip(P,P[1:]):
  if z[2]>=y:
   k=(y-a[2])/(z[2]-a[2]);return [a[0]+k*(z[0]-a[0]),a[1]+k*(z[1]-a[1])]
 raise AssertionError(y)
cases=[]
with opened(BASE) as b,opened(CAN) as g,sqlite3.connect(O/'research.sqlite') as t:
 gs,_=sources(g)
 for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):t.execute(ddl)
 t.execute('pragma foreign_keys=on')
 def put(table,*v):t.execute('insert or ignore into '+table+' values ('+','.join('?'*len(v))+')',v)
 for v in b.execute('select * from meta'):put('meta',*v)

 Q=json.loads((HERE/'r170-yanzhou-reverse-case-030-N1366.json').read_text('utf8'))
 if Q:
  R=Q['id'];day=Q['day']; i=4
  assert Q['graph']==graph_sig() and R=='GTFS:20261218:47000N136600'
  from frontier_exact import ARCHIVES,scan
  ss=stops(b,R); assert ss==list(map(tuple,Q['timetable']))
  feed=scan(*ARCHIVES[ss[0][-1]],{R.split(':')[-1]})
  k=R.split(':')[-1]
  assert (day.replace('-',''),feed[0][k]) in feed[1]
  assert sorted(feed[2][k])==[(v[1]+1,v[2],v[4],v[5]) for v in ss]
  r=b.execute('select * from run where id=?',(R,)).fetchone()
  assert r and r[1]==day and r[11] is None
  c=Scoped(g,b,())
  variants=[]
  for opt in Q['options']:
   if not opt['whole']:continue
   L0=[tuple(map(tuple,l)) for l in opt['full']]
   assert not any(c.edge(e) for l in L0 for e,*_ in l)
   left=c.search.validate(L0[:i]);right=c.search.validate(L0[i:])
   assert left and right and len({v[0] for v in left})==len(left) and len({v[0] for v in right})==len(right)
   u,v=left[-1],right[0]
   assert u[0]==v[0] and u[1]!=v[1] and abs(u[3]-v[2])<1e-8 and ss[i][5]-ss[i][4]==1500
   from frontier_exact import travel
   times=[travel(c,p,'N1366') for p in L0]
   assert all(0<x<=z[4]-a[5] for x,(a,z) in zip(times,itertools.pairwise(ss)))
   pos=[(p[0][0],p[0][2]) for p in L0]+[(L0[-1][-1][0],L0[-1][-1][3])]
   contacts=[contact(g,gs,s[2],edge,f) for s,(edge,f) in zip(ss,pos)]
   variants.append((sum(len(x['positive'])>0 for x in contacts),opt['common_rail_m'],L0,left+right,contacts,opt,times))
  assert variants
  rank=lambda v:(-v[0],v[1],v[5]['way'])
  n,_,L,full,contacts,opt,times=min(variants,key=rank)
  ev=dict(run=R,day=day,station=ss[i][2],arrival=ss[i][4],departure=ss[i][5],kind='station_reversal',track=opt['port'][1],arrival_forward=opt['port'][2],departure_forward=not opt['port'][2],position=opt['port'][3],graph=Q['graph'],contact_witnesses=contacts,independent_actual_track=False,operation_evidence='owner confirmed station reversal, not track assignment',model='simulation_reference',clock_bounds=times)
  (O/'event.json').write_text(js(ev),encoding='utf8')
  G=[]
  for P in L:
   pts=[];m=0.
   for e,di,a,z in P:
    for p in substring(gs(e)[1],a,z,normalized=True).coords:
     dd=meter(pts[-1],p) if pts else 0.
     if pts and dd<1e-5:continue
     m+=dd;pts.append([*p,m])
   assert len(pts)>1 and m>0;G.append(pts)
  assert all(meter(a[-1],z[0])<.01 for a,z in itertools.pairwise(G))
  for v in ss:put('station',*b.execute('select * from station where id=?',(v[2],)).fetchone())
  put('source',*b.execute('select * from source where id=?',(r[10],)).fetchone())
  parts=[]
  for idx,(a,z,P,points) in enumerate(zip(ss,ss[1:],L,G)):
   parts.append(t.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',('r171-yanzhou-sim-'+r[2]+'-'+str(idx),a[2],z[2],js(P),js(points))).lastrowid)
  cid='r171-yanzhou-sim-'+r[2]+'-'+day
  put('corridor',cid,'mixed',js(full),js(parts),sum(g0[-1][2] for g0 in G),'automatic_reference','模拟参考：兖州站内换向，股道为模拟选用，非实车调度记录')
  put('run',*r[:11],cid,'',*r[13:])
  for v in ss:put('stop',*v)
  def motion(lo,hi,leg,mode):
   for bucket in range(lo//600,(hi-1)//600+1) if hi>lo else []:put('motion',day,bucket,lo,hi,R,leg,mode)
  S=[]
  for (a,z),i,pts in zip(itertools.pairwise(ss),parts,G):
   motion(a[4],a[5],i,1);motion(a[5],z[4],i,0)
   if a[4]<a[5]:S.append([(a[4]+a[5])//2,*pts[0][:2]])
   for f in (.08,.25,.5,.75,.92):
    tm=a[5]+int((z[4]-a[5])*f);S.append([tm,*xy_at(pts,(tm-a[5])/(z[4]-a[5]))])
  S.extend([[ss[4][4],*G[4][0][:2]],[ss[4][5]-1,*G[4][0][:2]],[ss[4][5],*G[4][0][:2]]])
  if ss[-1][4]<ss[-1][5]:motion(ss[-1][4],ss[-1][5],parts[-1],2)
  cases.append(dict(id=R,day=day,stops=len(ss),samples=S,shifted=[],negatives=[dict(day=k,sec=S[0][0]) for k in ('2026-12-17','2026-12-19')]))
 assert not t.execute('pragma foreign_key_check').fetchall() and t.execute('pragma quick_check').fetchone()==('ok',)
(O/'cases.json').write_text(js(cases),encoding='utf8')
print([(q['id'],len(q['samples']),len(q['negatives'])) for q in cases],flush=True)
