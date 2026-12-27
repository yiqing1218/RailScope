import pathlib,json,collections,itertools,time
w=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((w/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel, dp, canon, row, counts, scan, ARCHIVES
from functools import lru_cache
CODES=('G7585','G7594','D3141','G7503')
DAYS=('2026-12-03','2026-12-18')
def dump(v,p):
 p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf8')
scope=graph_sig()
stage0=json.loads((w/'r158-hongqiao-reverse'/'hongqiao_staging_2026-12-03.json').read_text('utf8'))
assert stage0['graph_pack_sha']==scope
result=[]; staged=[]
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 focus=b.execute("select r.id,r.day,r.code,r.corridor,r.source from run r where day in (?,?) and code in (?,?,?,?) and record='dated_plan' order by day,code",(*DAYS,*CODES)).fetchall()
 saves={}; cplan=collections.Counter()
 for day in DAYS:
  for code in (*CODES,'G7583','D3062','D2281','G7535'):
   z=b.execute("select r.id,c.id,c.source from run r left join corridor c on c.id=r.corridor where r.day=? and r.code=? and r.record='dated_plan'",(day,code)).fetchall()
   for rid0,cid,n in z:saves[rid0]=[day,code,cid,n]
  cplan[day]=b.execute("select count(corridor),count(*) from run where day=? and record='dated_plan'",(day,)).fetchone()
 raw={}
 for src in sorted({z[-1] for z in focus}):
  k={q[0].split(':')[-1] for q in focus if q[-1]==src}
  raw[src]=scan(*ARCHIVES[src],k)
 @lru_cache(None)
 def face(s,e,f):return contact(g,gs,s,e,f)
 @lru_cache(None)
 def admitted(t):
  return bool(t) and not any(c.edge(e) for e,*_ in t) and bool(c.search.validate([t]))
 @lru_cache(None)
 def existing(day,st,ts):
  q=b.execute("""select r.id,r.code,l.id,l.edges,co.source,co.parts,s.seq,ss.seq
    from leg l join motion m on m.leg=l.id join run r on m.run=r.id and m.day=r.day
    join corridor co on co.id=r.corridor
    join stop s on s.run=r.id and s.station=l.origin and s.departure=m.start
    join stop ss on ss.run=r.id and ss.station=l.destination and ss.arrival=m.end and ss.seq=s.seq+1
    where l.origin=? and l.destination=? and r.day=? and m.stationary=0 and m.bucket=m.start/600 and m.end-m.start<=?
    group by r.id,l.id order by m.end-m.start,r.code,r.id limit 140""",(*st,day,ts)).fetchall()
  out=collections.defaultdict(list)
  for rid,code,lid,path,source,parts,a,z in q:
   if any(t in str(source) for t in ['模拟','未核验','未核实']) or lid not in json.loads(parts):continue
   t=tuple(map(tuple,json.loads(path)))
   if admitted(t):out[t].append([rid,code,lid,a,z])
  return out
 def end(p,arr):
  e,d,a,z=p[-1 if arr else 0]
  return (e,d,z if arr else a)
 def joins(a,z):return c.search.compatible(a,z)
 for rid,day,code,old,src in focus:
  ss=stops(b,rid); k=rid.split(':')[-1];a,cal,stoprows=raw[src]
  raw_exact=(day.replace('-',''),a[k]) in cal and sorted(stoprows[k])==[(q[1]+1,q[2],q[4],q[5]) for q in ss]
  assert raw_exact,(day,code)
  layers=[]; reports=[]; donor_bank=[]
  for i,(a,z) in enumerate(itertools.pairwise(ss)):
   st=(a[2],z[2]); tm=z[4]-a[5]; options={}; who={}
   if tm>0:
    for v in c.legs(*st,code[0])[0]:
     t=tuple(v.edges)
     if v.minimum_seconds<=tm and admitted(t): options[canon(t)]=t
    prior=len(options)
    for t,donors in existing(day,st,tm+180).items():
     if 0<travel(c,t,code)<=tm:options.setdefault(canon(t),t);who[canon(t)]=donors
    for p in stage0['records']:
     if p['id']==rid and p['day']==day and p['seq']==i and (p['stops']==list(st)) and p['plan_seconds']==[a[5],z[4]]:
      t=tuple(map(tuple,p['graph_edge_clips']))
      if admitted(t) and 0<travel(c,t,code)<=tm:options.setdefault(canon(t),t)
   else:prior=0
   good=[p for p in options.values() if face(a[2],p[0][0],p[0][2])['positive'] and face(z[2],p[-1][0],p[-1][3])['positive']]
   reports.append(dict(seq=i,stations=[row(b,'station',s)[1] for s in st],station_codes=st,clock=tm,archive_options=prior,total_options=len(options),with_both_passenger_faces=len(good),same_day_donor_people=sorted({x[1] for v in who.values() for x in v}),left_anchors=len({end(t,False) for t in options.values()}),right_anchors=len({end(t,True) for t in options.values()})))
   layers.append(list(options.values()));donor_bank.append((good,who))
  j=dp(layers,joins,lambda i,p:int(not face(ss[i][2],p[0][0],p[0][2])['positive'])+int(not face(ss[i+1][2],p[-1][0],p[-1][3])['positive']))
  strict=dp([x[0] for x in donor_bank],joins,lambda i,p:0)
  for i,(left,right) in enumerate(itertools.pairwise(layers)):
   reports[i]['can_join_next']=sum(joins(a[-1],z[0]) for a in left for z in right)
  for i,(good,who) in enumerate(donor_bank):
   left,right=ss[i:i+2]
   same=[q for q in good if canon(q) in who]
   if len(same)!=1:continue
   q=same[0]
   left_ok=i==0 or any(joins(v[-1],q[0]) for v in layers[i-1])
   right_ok=i==len(layers)-1 or any(joins(q[-1],v[0]) for v in layers[i+1])
   staged.append(dict(id=rid,day=day,seq=i,stops=[left[2],right[2]],plan_seconds=[left[5],right[4]],graph_edge_clips=q,minimum_seconds=travel(c,q,code),state='local_candidate_only',evidence=dict(same_day_donors=who[canon(q)],left_join=left_ok,right_join=right_ok,both_mapped_faces=True)))
  out=dict(id=rid,code=code,day=day,previous_formal=old,raw_exact=raw_exact,segments=reports,whole=j,strict_faces=strict)
  result.append(out);dump(out,P/f'{day}-{code}.json')
  print(day,code,'route',j.get('status'),j.get('total'),j.get('contact_score'),'strict',strict.get('status'),strict.get('total'),'zero',[(x['seq'],x['stations']) for x in reports if not x['total_options']],'zerojoins',[(x['seq'],x['stations']) for x in reports if x.get('can_join_next')==0],flush=True)
 for day in DAYS:dump(dict(schema=1,day=day,graph_pack_sha=scope,records=[r for r in staged if r['day']==day]),P/(day+'-donor-stage.json'))
 dump(dict(graph=scope,formal_counts=cplan,formal_state=saves,formal_writes=0,targets=[dict(id=x['id'],day=x['day'],code=x['code'],route=x['whole'].get('status'),routes=x['whole'].get('total'),hold=x['whole'].get('contact_score'),strict=x['strict_faces'].get('status')) for x in result]),P/'batch-summary.json')
 print('local witnessed',len(staged),'formal counts',dict(cplan))
