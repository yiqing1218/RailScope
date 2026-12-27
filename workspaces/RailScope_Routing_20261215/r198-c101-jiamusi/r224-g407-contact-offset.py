"""Check G407 platform anchors along retained signed centerline before reshaping any approach."""
import json,math,runpy,sqlite3,sys,itertools,collections
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for k in ('opened','BASE','CAN','graph_sig','Scoped','js','calls'):globals()[k]=g[k]
from frontier_exact import sources,contact,travel
fixture=P/'r202-g407-preview-verified'
R='GTFS:20261218:270000G40701'
case=json.loads((fixture/'cases.json').read_text('utf8'))[0]
assert case['run']==R
with closing(opened(fixture/'research.sqlite')) as f,closing(opened(BASE)) as b,closing(opened(CAN)) as c:
 assert calls(b,R)==calls(f,R)==calls(b,R.replace('20261218','20261203'))
 leg_ids=json.loads(f.execute('select parts from corridor where id=?',(case['corridor'],)).fetchone()[0])
 L=[tuple(tuple(q) for q in json.loads(f.execute('select edges from leg where id=?',(i,)).fetchone()[0]) if abs(q[2]-q[3])>1e-8) for i in leg_ids]
 ss=calls(f,R)
 q=Scoped(c,b,{e for p in L for e,*_ in p})
 assert not any(q.edge(e) for p in L for e,*_ in p)
 assert q.search.validate(L)
 gs,_=sources(c)
 changes={}
 def clean(s):return tuple(t for t in s if abs(t[2]-t[3])>1e-8)
 def size(v):return q.graph.edges[v[0]][2]*abs(v[2]-v[3])
 def split(p,j,f):
  E,d,a,z=p[j]
  return clean(p[:j]+((E,d,a,f),)),clean(((E,d,f,z),)+p[j+1:])
 def ontime(p,i):
  s=travel(q,p,'G407')
  return 0<s<=ss[i+1][3]-ss[i][4]
 def station_report(i):
  idx,st,_,tm,tz=ss[i]
  x,y,name=b.execute('select x,y,name from station where id=?',(st,)).fetchone()
  inc=L[i-1] if i else ()
  out=L[i] if i<len(L) else ()
  local=inc+out
  if inc and out:assert q.search.validate([inc,out])
  ep=[(inc[-1][0],inc[-1][3])] if inc else []
  if out:ep.append((out[0][0],out[0][2]))
  before=[contact(c,gs,st,e,t) for e,t in dict.fromkeys(ep)]
  prima=dict(index=i,st=st,name=name,before=before)
  if all(v['positive'] for v in before):
   return {**prima,'result':'already_adjacent'}
  lens=[size(v) for v in local]
  total=sum(lens);boundary=sum(lens[:len(inc)])
  ranks=[]
  pcur=0
  for j,(t,d,a,z) in enumerate(local):
   n=lens[j]
   if pcur>boundary+600:break
   if pcur+n>=boundary-600:
    low=max(7,boundary-600-pcur)
    high=min(n-7,boundary+600-pcur)
    for m in [*range(math.ceil(low),math.floor(high)+1,25),high]:
     if m<7 or m>n-7:continue
     f0=a+(z-a)*m/n
     px=gs(t)[1].interpolate(f0,normalized=True)
     sta=111195*math.hypot((px.x-x)*math.cos(y*math.pi/180),px.y-y)
     if sta>650:continue
     ranks.append((abs(pcur+m-boundary),j,f0,sta))
   pcur+=n
  for shift,j,t,sta in sorted(ranks):
   e,di,_,_=local[j]; face=contact(c,gs,st,e,t)
   if not face['positive']:continue
   A,B=split(local,j,t)
   candidate=[A,B] if inc and out else [A] if inc else [B]
   begin=i-1 if inc else i
   if not all(ontime(p,begin+k) for k,p in enumerate(candidate)):continue
   N=L[:begin]+candidate+L[begin+len(candidate):]
   if not q.search.validate(N):continue
   # New clip lies inside a single signed edge in both adjoining movements.
   hit=dict(result='same_order_signed_path_reanchored',shift_m=shift,station_dist_m=sta,face=face,
     track_class=q.graph.edges[e][3],section_fps=[g['h'](p) for p in candidate])
   changes[i]=(begin,candidate)
   return {**prima,**hit}
  return {**prima,'result':'need_other_genuinely_adjacent_berth','positions_tested':len(ranks)}
 res=[]
 for i in range(len(ss)):
  v=station_report(i);res.append(v)
  print(v['name'],v['result'],v.get('shift_m'),v.get('positions_tested'),flush=True)
 # Do not silently compose independently derived adjacent-window changes.
 ranks=[st for st,(from_idx,route) in changes.items()]
 conf=[(a,b) for a,b in itertools.combinations(ranks,2) if set(range(changes[a][0],changes[a][0]+len(changes[a][1])))&set(range(changes[b][0],changes[b][0]+len(changes[b][1])))]
 doc=dict(graph=graph_sig(),run=R,candidate_same_rail_anchor_count=len(changes),state='review_only',results=res,changes=changes,adjacent_overlaps=conf)
 # Review the same confirmed passenger face against each archived cohort clock.
 target=next(v for v in res if v['st']=='CUF')
 e_fix=target.get('face',{}).get('edge')
 f_fix=target.get('face',{}).get('f')
 cohort=json.loads((P/'R223-zhengzhou-51.json').read_text('utf8'))['rows']
 transfer=[]
 if e_fix:
  for cand in cohort:
   ri=cand['run']
   SS=calls(b,ri)
   ii=next((j for j,s in enumerate(SS) if s[1]=='CUF'),None)
   if ii is None:continue
   rz={'run':ri,'index':ii,'applies':False,'reason':'exact passenger rail position absent from the signed original path'}
   K=b.execute("""select l.edges from (select distinct start,end,leg from quarantine_crossing_motion_v1
    where run=? and stationary=0 order by start,end,leg) m join leg l on l.id=m.leg""",(ri,)).fetchall()
   if 0<ii<len(SS)-1 and len(K)==len(SS)-1:
    A0,B0=[tuple(tuple(v) for v in json.loads(K[j][0]) if abs(v[2]-v[3])>1e-8) for j in (ii-1,ii)]
    local=A0+B0
    qc=Scoped(c,b,{e for e,*_ in local})
    if not any(qc.edge(e) for e,*_ in local):
     hit=[(k,di) for k,(e,di,a,z) in enumerate(local) if e==e_fix and min(a,z)+1e-8<f_fix<max(a,z)-1e-8]
     for k,di in hit:
      A,B=split(local,k,f_fix)
      if not qc.search.validate([A,B]):continue
      bounds=[travel(qc,v,cand['code']) for v in (A,B)]
      if not all(0<d<=SS[i+1][3]-SS[i][4] for i,d in zip((ii-1,ii),bounds)):continue
      rz.update(applies=True,reason='same signed track, exact validated platform face and both dated leg floors',passenger_point=[e_fix,di,f_fix],bounds=bounds,section_fps=[g['h'](v) for v in (A,B)])
      break
   transfer.append(rz)
 print('CUF shared exact point',len(transfer),sum(v['applies'] for v in transfer),dict(collections.Counter(v['passenger_point'][1] for v in transfer if v['applies'])),flush=True)
 doc['changzhidong_same_point_cohort']=transfer
 if '--save' in sys.argv:(P/'R224-g407-contact-offset.json').write_text(js(doc)+'\n',encoding='utf8')
