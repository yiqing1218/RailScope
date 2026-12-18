import pathlib,json,collections,itertools,sys
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel,canon,row,actual_legs,getpath
from functools import lru_cache
out={'graph':graph_sig(),'days':{}}
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g);c=Scoped(g,b,())
 @lru_cache(None)
 def ct(s,e,f):return contact(g,gs,s,e,f)
 for day in ['2026-12-03','2026-12-18']:
  bucket=[];rejected=collections.Counter(); counts=collections.Counter()
  sql="""select r.id,r.code,s.seq,c.source from stop s join run r on r.id=s.run join corridor c on c.id=r.corridor
    where s.station='TJH' and r.day=? and r.record='dated_plan' and s.departure>s.arrival order by r.id"""
  for rid,code,no,source in b.execute(sql,(day,)):
   counts['bound_stop']+=1
   if '模拟' in (source or ''):rejected['simulation']+=1;continue
   ss=stops(b,rid); i=next(k for k,s in enumerate(ss) if s[1]==no)
   if not 0<i<len(ss)-1:rejected['terminal']+=1;continue
   # Query actual timed motions only for these two legs.
   ts=[(ss[i-1][5],ss[i][4]),(ss[i][5],ss[i+1][4])]
   L=[]
   for at,zt in ts:
    q=b.execute('select distinct leg from motion where run=? and day=? and stationary=0 and start=? and end=?',(rid,day,at,zt)).fetchall()
    if len(q)!=1:break
    r=b.execute('select edges from leg where id=?',q[0]).fetchone()
    if not r:break
    L.append(tuple(map(tuple,json.loads(r[0]))))
   if len(L)!=2 or not all(L):rejected['motions_missing']+=1;continue
   a,z=L[0][-1],L[1][0]
   if a[:2]!=z[:2]:rejected['not_same_signed_track']+=1;continue
   if abs(a[3]-z[2])<=1e-7:rejected['same_exact_already_audited']+=1;continue
   target=z[2]
   if not (a[2]<target<a[3] if a[1] else a[2]>target>a[3]):
    rejected['outgoing_point_does_not_lie_within_original_arrival_clip']+=1;continue
   L[0]=L[0][:-1]+((a[0],a[1],a[2],target),)
   a=L[0][-1]
   if any(c.edge(e) for f0 in L for e,*_ in f0) or not c.search.validate(L):rejected['canonical_direction_or_continuity']+=1;continue
   if any(not 0<travel(c,p,code)<=t1-t0 for p,(t0,t1) in zip(L,ts)):rejected['time']+=1;continue
   contact0=ct('TJH',a[0],a[3])
   if not contact0['positive']:rejected['no_contact']+=1;continue
   # Keep raw direction and neighbor identities separately, never equate opposite directions.
   transit=[ss[i-1][2],ss[i+1][2]]
   bucket.append(dict(id=rid,code=code,source=source,clock=ts,neighbor=transit,contact=contact0,forward=a[1],edges=L))
  out['days'][day]={'counts':dict(counts),'rejected':dict(rejected),'verified_local':bucket}
  print(day,dict(counts),dict(rejected),'exact',[(a['code'],a['neighbor'],a['contact']['way'],a['forward']) for a in bucket],flush=True)
 (P/'R188-tongling-donor-port-normalize.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
