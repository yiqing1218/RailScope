"""Stage the six dated cases into a small, standalone simulation database."""
from pathlib import Path
import itertools,json,math,sqlite3
from shapely.ops import substring
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel
from route_seam_events import seam_kind
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def norm(a,b):return 111195*math.hypot((a[0]-b[0])*math.cos(math.radians((a[1]+b[1])/2)),a[1]-b[1])
data=json.loads((P/'turnback-followup.json').read_text('utf8'));assert graph_sig()==data['revision']
O=P/'turnback-fixture';O.mkdir(exist_ok=False)
res=[]
with opened(BASE) as b,opened(CAN) as g,sqlite3.connect(O/'research.sqlite') as t:
 gs,_=sources(g);c=Scoped(g,b,())
 t.execute("PRAGMA foreign_keys=ON")
 with sqlite3.connect((P/'isolated-c101'/'research.sqlite').as_uri()+'?mode=ro',uri=True) as source:
  for ddl, in source.execute("select sql from sqlite_schema where type in ('table','view') and sql is not null and name not like 'sqlite_%' order by type"):
   t.execute(ddl)
 def put(tab,v,ignore=False):
  t.execute('insert '+('or ignore ' if ignore else '')+'into '+tab+' values ('+','.join('?'*len(v))+')',v)
 def get(sql,p):return b.execute(sql,p).fetchone()
 for val in b.execute("select * from meta where key<>'report'"):put('meta',val)
 for z in data['cases']:
  if not z['valid']:continue
  D,R,code=z['day'],z['run'],z['code']
  ss=stops(b,R); assert z['dated_clock_match'] and list(map(list,ss))==z['stops'] and len(ss)==3
  best=z['valid'][0]; L=[tuple(map(tuple,leg)) for leg in best['route']]
  rr=get('select * from run where day=? and id=?',(D,R));assert not rr[11]
  assert seam_kind(*L,arrival=ss[1][4],departure=ss[1][5],connected=c.search.compatible)=='reversal_candidate'
  assert all(not c.edge(v[0]) for leg in L for v in leg)
  assert all(c.search.validate([l]) and 0<travel(c,l,code)<=a[4]-s[5] for (s,a),l in zip(itertools.pairwise(ss),L))
  put('source',get('select * from source where id=?',(rr[10],)),True)
  for st in ss:put('station',get('select * from station where id=?',(st[2],)),True)
  pts_by=[];legids=[]
  for n,((s,a),leg) in enumerate(zip(itertools.pairwise(ss),L)):
   p=[];m=0.
   for e,_,f,t1 in leg:
    for xy in substring(gs(e)[1],f,t1,normalized=True).coords:
     d=norm(p[-1],xy) if p else 0.
     if p and d<1e-5:continue
     m+=d;p.append([*xy,m])
   assert m>0;pts_by.append(p)
   legids.append(t.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',('r198-sandbox-'+R+'-'+str(n),s[2],a[2],js(leg),js(p))).lastrowid)
  assert norm(pts_by[0][-1],pts_by[1][0])<.01
  K='redemo:'+R;I='instance:'+R;S='service:'+R;E='evidence:'+R
  put('corridor',(K,'mixed',js(L[0]+L[1]),js(legids),sum(p[-1][2] for p in pts_by),'automatic_reference','ISOLATED SANDBOX ONLY: dated whole reversal candidate; not an actual assigned track'))
  put('run',(*rr[:11],K,'',*rr[13:]))
  for st in ss:put('stop',st)
  put('train_service_identity',(S,R.rsplit(':',1)[1],rr[10],rr[6],rr[7]))
  put('train_operating_instance',(I,S,D,R))
  put('train_identity_observation',(R,I,None,'individual_source_record'))
  put('train_identity_evidence',(E,'','ISOLATED: exact reversal candidate, actual operation not confirmed'))
  put('train_number_section',(I,code,0,2,None))
  put('train_identity_event',(I,1,'direction_change',E))
  def motion(lo,hi,n,stat):
   if hi>lo:
    for bkt in range(lo//600,(hi-1)//600+1):put('motion',(D,bkt,lo,hi,R,n,stat))
  tests={}
  for (a,z),n,p in zip(itertools.pairwise(ss),legids,pts_by):
   motion(a[4],a[5],n,1);motion(a[5],z[4],n,0)
   for i in (1,20,40,60,80,99):
    sec=a[5]+(z[4]-a[5])*i//100
    d=(sec-a[5])/(z[4]-a[5])*p[-1][2]
    for f,t0 in itertools.pairwise(p):
     if t0[2]>=d:
      w=(d-f[2])/(t0[2]-f[2])
      tests[sec]=[f[k]+w*(t0[k]-f[k]) for k in (0,1)];break
  a=ss[1][4];d=ss[1][5];center=pts_by[0][-1][:2]
  for sec in (a,(a+d)//2,d-1,d):tests[sec]=center
  res.append(dict(run=R,day=D,corridor=K,stops=[list(v[2:6]) for v in ss],samples=[[s,*p] for s,p in sorted(tests.items())],negative='2026-12-04' if D.endswith('-03') else '2026-12-19'))
 assert len(res)==6 and not t.execute('pragma foreign_key_check').fetchone() and t.execute('pragma quick_check').fetchone()==('ok',)
(O/'cases.json').write_text(js(res),encoding='utf8')
print('staged',len(res),'readback points',sum(len(r['samples']) for r in res))
