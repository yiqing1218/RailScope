from pathlib import Path
import json,math,sqlite3,itertools
from shapely.ops import substring
P=Path(__file__).resolve().parent;W=P.parent;O=P/'isolated-c101';O.mkdir(exist_ok=False)
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
def js(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def m(a,b):return 111195*math.hypot((a[0]-b[0])*math.cos(math.radians((a[1]+b[1])/2)),a[1]-b[1])
def along(pts,r):
 target=pts[-1][2]*r
 for a,b in itertools.pairwise(pts):
  if b[2]>=target:
   f=(target-a[2])/(b[2]-a[2]);return [a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1])]
 return pts[-1][:2]
info=json.loads((P/'whole-probe.json').read_text('utf8'))
day=info['day'];rid=info['run'];j=3
assert info['revision']==graph_sig()
sel=info['candidates'][0]; L=sel['paths']
with opened(BASE) as b,opened(CAN) as g,sqlite3.connect(O/'research.sqlite') as t:
 gs,_=sources(g); r=b.execute('select * from run where day=? and id=?',(day,rid)).fetchone()
 assert r[11] is None
 ss=stops(b,rid);assert ss==list(map(tuple,info['stops']))
 G=[]
 for clips in L:
  pts=[];mm=0
  for e,di,a,z in clips:
   for p in substring(gs(e)[1],a,z,normalized=True).coords:
    dd=m(pts[-1],p) if pts else 0
    if pts and dd<1e-5:continue
    mm+=dd;pts.append([*p,mm])
  assert mm>0;G.append(pts)
 assert all(m(a[-1],b0[0])<.01 for a,b0 in itertools.pairwise(G))
 assert G[j-1][-1][:2]==G[j][0][:2] or m(G[j-1][-1],G[j][0])<1e-5
 for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):t.execute(ddl)
 view=b.execute("select sql from sqlite_master where type='view' and name='train_operating_stop'").fetchone()
 if view:t.execute(view[0])
 t.execute('pragma foreign_keys=on')
 def put(tb,v):t.execute('insert into '+tb+' values ('+','.join('?'*len(v))+')',v)
 for v in b.execute("select * from meta where key<>'report'"):put('meta',v)
 for v in ss:put('station',b.execute('select * from station where id=?',(v[2],)).fetchone())
 put('source',b.execute('select * from source where id=?',(r[10],)).fetchone())
 parts=[]
 for i,(a,z,clips,pts) in enumerate(zip(ss,ss[1:],L,G)):
  parts.append(t.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',(f'r198-c101-sim-{i}',a[2],z[2],js(clips),js(pts))).lastrowid)
 cid='r198-c101-20261218-simulation'
 label='模拟参考：佳木斯站内折返，模拟选用股道，未确认当日股道及乘降点'
 put('corridor',(cid,'mixed',js(sel['full']),js(parts),sum(p[-1][2] for p in G),'automatic_reference',label))
 put('run',(*r[:11],cid,'',*r[13:]))
 for v in ss:put('stop',v)
 put('train_service_identity',('c101-isolated-service',rid.rsplit(':',1)[1],r[10],r[6],r[7]))
 put('train_operating_instance',('c101-isolated-run','c101-isolated-service',day,rid))
 put('train_identity_observation',(rid,'c101-isolated-run',None,'individual_source_record'))
 put('train_identity_evidence',('c101-jiamusi-user-confirmed','','用户指出佳木斯站内折返；股道为本隔离模拟选用，不是当日调度记录。'))
 put('train_number_section',('c101-isolated-run','C101',0,5,None))
 put('train_identity_event',('c101-isolated-run',j,'direction_change','c101-jiamusi-user-confirmed'))
 def move(lo,hi,leg,mode):
  if hi>lo:
   for bkt in range(lo//600,(hi-1)//600+1):put('motion',(day,bkt,lo,hi,rid,leg,mode))
 tests={}
 for (a,z),lg,ps in zip(itertools.pairwise(ss),parts,G):
  move(a[4],a[5],lg,1);move(a[5],z[4],lg,0)
  if a[4]<a[5]:
   for sec in (a[4],(a[4]+a[5])//2,a[5]-1):tests[sec]=ps[0][:2]
  for f in (.01,.10,.25,.5,.75,.90,.99):
   sec=a[5]+int((z[4]-a[5])*f);tests[sec]=along(ps,(sec-a[5])/(z[4]-a[5]))
 tests[ss[j][5]]=G[j][0][:2]
 assert t.execute('pragma quick_check').fetchone()==('ok',) and not t.execute('pragma foreign_key_check').fetchall()
q=dict(run=rid,day=day,stops=[list(s[2:6]) for s in ss],corridor=cid,chosen_source_way=sel['way'],samples=[[k,*v] for k,v in sorted(tests.items())],negative=['2026-12-17','2026-12-19'],proof_is_simulation=True,ref_station_clock=ss[j][4:6],unchanged_formal=True)
(O/'cases.json').write_text(js(q),encoding='utf8')
print(js({k:v for k,v in q.items() if k!='samples'}),len(tests))
