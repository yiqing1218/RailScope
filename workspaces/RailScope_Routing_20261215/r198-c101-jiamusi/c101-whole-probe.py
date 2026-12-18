from pathlib import Path
import itertools,json,math,collections
P=Path(__file__).resolve().parent; W=P.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import ARCHIVES,scan,travel
from route_seam_events import seam_kind
R='GTFS:20261218:010000C10100';day='2026-12-18'
rev=3
out=[]
with opened(BASE) as b,opened(CAN) as g:
 r=b.execute('select * from run where id=? and day=?',(R,day)).fetchone()
 ss=stops(b,R); assert r and len(ss)==6 and ss[rev][2]=='JMB'
 verify=scan(*ARCHIVES[ss[0][-1]],{R.rsplit(':',1)[1]}); trip=R.rsplit(':',1)[1]
 assert ('20261218',verify[0][trip]) in verify[1]
 assert sorted(verify[2][trip])==[(q[1]+1,q[2],q[4],q[5]) for q in ss]
 assert ss[rev][5]-ss[rev][4]==1440
 c=Scoped(g,b,());gs,_=sources(g)
 mid={z['clip']:z for z in json.loads((W/'r168-single-gate-100'/'jiamusi-port-map.json').read_text('utf8'))}
 opts=[];sizes=[]
 for a,z in itertools.pairwise(ss):
  possible={tuple(tuple(q) for q in y.edges) for y in c.legs(a[2],z[2],'C')[0]
            if 0<travel(c,y.edges,'C101')<=z[4]-a[5] and c.search.validate([y.edges])}
  opts.append(sorted(possible));sizes.append(len(possible))
 refusal=collections.Counter()
 for choice in itertools.product(*opts):
  a,b0=choice[rev-1][-1],choice[rev][0]
  if seam_kind(choice[rev-1],choice[rev],arrival=ss[rev][4],departure=ss[rev][5],connected=c.search.compatible)!='reversal_candidate':
   refusal['not a same track and point turnback']+=1;continue
  if a[0] not in mid:refusal['passenger stop source not mapped']+=1;continue
  m=mid[a[0]];f=m['fraction']
  dist=abs(f-a[3])*gs(a[0])[1].length*111195
  if dist>15:refusal['current candidate too far from referenced train node']+=1;continue
  T=list(choice)
  T[rev-1]=T[rev-1][:-1]+((a[0],a[1],a[2],f),)
  T[rev]=((b0[0],b0[1],f,b0[3]),)+T[rev][1:]
  left=c.search.validate(T[:rev]);right=c.search.validate(T[rev:])
  if not left or not right:refusal['another station seam does not connect']+=1;continue
  if c.search.validate(T):raise AssertionError('ordinary rules unexpectedly permit same-rail reversal')
  if any(c.edge(e) for l in T for e,*_ in l):refusal['base graph exclusion']+=1;continue
  loc=[(p[0][0],p[0][2]) for p in T]+[(T[-1][-1][0],T[-1][-1][3])]
  cc=[contact(g,gs,s[2],e,f0) for s,(e,f0) in zip(ss,loc)]
  n=sum(bool(x['positive']) for x in cc)
  durations=[round(travel(c,p,'C101'),1) for p in T]
  if not all(0<t<=z[4]-a0[5] for t,(a0,z) in zip(durations,itertools.pairwise(ss))):
   refusal['reclip over source timing']+=1;continue
  v=dict(way=m['way'],stop_source=m,paths=T,full=list(left)+list(right),minutes=durations,
         count_passenger_anchors=n,passenger_anchors=cc,anchor_seam=dict(arrival=T[rev-1][-1],departure=T[rev][0]))
  out.append(v)
 result=dict(day=day,run=R,stops=ss,revision=graph_sig(),case='C101 exact per-leg reference paths with explicit station reversal requirement; not live track assignment',current_reference=r[11],options_by_leg=sizes,refusal=dict(refusal),candidates=sorted(out,key=lambda a:(-a['count_passenger_anchors'],-bool(a['passenger_anchors'][rev]['positive']),a['way'],sum(a['minutes']))))
(P/'whole-probe.json').write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf8')
print('formal',result['current_reference'],'choices',sizes,'rejected',dict(refusal),'plausible',len(out))
for x in result['candidates']:
 print(x['way'],x['minutes'],'face',[(v['positive']) for v in x['passenger_anchors']])
