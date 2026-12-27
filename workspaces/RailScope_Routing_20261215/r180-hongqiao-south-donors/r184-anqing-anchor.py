import json,pathlib,itertools,collections
w=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((w/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel,canon,dp,row
s0=json.loads((P/'r182-g7594-ningan-same-port.json').read_text('utf8'))
scope=graph_sig(); assert s0['graph']==scope
def write(v,p):p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf8')
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 regs=[]
 for rid,day in b.execute("select id,day from run where code='G7594' and day in ('2026-12-03','2026-12-18') and corridor is null"):
  ss=stops(b,rid); idx=next(j for j,x in enumerate(ss) if x[2]=='AQH')
  clocks=[z[4]-a[5] for a,z in itertools.pairwise(ss)]
  candidates=[dict(left={},right={},east={}) for _ in range(1)][0]
  cons=[]
  for l in c.legs('AIU','AQH','G')[0]:
   f=tuple(l.edges)
   if any(c.edge(e) for e,*_ in f) or not c.search.validate([f]):continue
   for p in s0['tiers']['physical_only']['segments'][0]['paths']:
    t=tuple(map(tuple,p)); e,d,a,z=f[-1]; u,v,r,q=t[0]
    if (e,d)!=(u,v) or not (a<r<z if d else a>r>z) or any(c.edge(e) for e,*_ in t):continue
    fix=f[:-1]+((e,d,a,r),)
    berth=contact(g,gs,'AQH',e,r)
    if not berth['positive'] or not c.search.validate([fix,t]):continue
    if not (0<travel(c,fix,'G7594')<=clocks[idx-1] and 0<travel(c,t,'G7594')<=clocks[idx]):continue
    for tail in s0['tiers']['physical_only']['segments'][1]['paths']:
     east=tuple(map(tuple,tail))
     if any(c.edge(x) for x,*_ in east) or not c.search.validate([fix,t,east]):continue
     if not 0<travel(c,east,'G7594')<=clocks[idx+1]:continue
     cons.append(dict(berth=berth,old_fraction=z,new_fraction=r,kept_same_edge=e,previous_reference_leg=l.id,
       through_tongling=contact(g,gs,'TJH',t[-1][0],t[-1][3]),terminal=contact(g,gs,'OMH',east[-1][0],east[-1][3])))
     for side,j in [('left',fix),('right',t),('east',east)]:candidates[side].setdefault(canon(j),j)
  layers=[]; reports=[]
  for n,(a,z) in enumerate(itertools.pairwise(ss)):
   tm=clocks[n]; entries={}
   for k in ('G','D','C'):
    for v in c.legs(a[2],z[2],k)[0]:
     t=tuple(v.edges)
     if not any(c.edge(e) for e,*_ in t) and c.search.validate([t]) and 0<travel(c,t,'G7594')<=tm:entries.setdefault(canon(t),t)
   if n in (idx-1,idx,idx+1):entries.update(candidates[['left','right','east'][n-idx+1]])
   layers.append(list(entries.values())); reports.append(dict(seq=n,stations=[a[2],z[2]],scheduled=tm,options=len(entries)))
  res=dp(layers,c.search.compatible,lambda i,p:int(not contact(g,gs,ss[i][2],p[0][0],p[0][2])['positive'])+int(not contact(g,gs,ss[i+1][2],p[-1][0],p[-1][3])['positive']))
  regs.append(dict(id=rid,day=day,aqh_seq=idx,pairs=cons,counts=[len(x) for x in candidates.values()],segments=reports,whole=res))
  print(day,'paired',len(cons),'per row',[len(x) for x in candidates.values()],'all',res.get('status'),res.get('total'),res.get('contact_score'),res.get('frontier'),flush=True)
 write(dict(graph=scope,results=regs,formal_writes=0,reason='align exact stop on same directed track; never infer reversal from train number'),P/'r184-g7594-anqing-exact-anchor.json')
