"""Compose non-overlapping diamond bypasses, then check the full dated journey."""
import collections,itertools,json,runpy,math
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for name in ('opened','BASE','CAN','Scoped','graph_sig','calls','run','js'):globals()[name]=g[name]
from frontier_exact import travel
D='2026-12-18';OLD='2026-12-03'
rt=collections.defaultdict(lambda:collections.defaultdict(list))
for n in ('R202-diamond-bypass-probe.json','R202-diamond-bypass-secondary.json'):
 p=P/n
 if not p.exists():continue
 j=json.loads(p.read_text('utf8'));assert j['graph']==graph_sig()
 for r in j['results']:
  for x in r['candidates']:rt[r['run']][r['original_leg_index']].append(x)
def tuplepath(L):return tuple(tuple(v) for v in L)
report=[]
with closing(opened(BASE)) as b,closing(opened(CAN)) as m:
 for ri,sites in sorted(rt.items()):
  rr='GTFS:20261203:'+ri.split(':',2)[-1]
  r=run(b,ri); ss=calls(b,ri)
  if r[7]:continue
  old=b.execute("select distinct m.start,m.end,l.edges,l.origin,l.destination from motion m join leg l on l.id=m.leg where m.run=? and m.day=? and stationary=0 order by m.start",(rr,OLD)).fetchall()
  parts=[tuple(k for k in tuplepath(json.loads(v[2])) if abs(k[2]-k[3])>1e-8) for v in old]
  assert len(parts)==len(ss)-1 and calls(b,rr)==ss
  # This scope only admits original archive yard tracks that are operational and not explicitly freight.
  c=Scoped(m,b,{k[0] for L in parts for k in L})
  def prep(L):return not any(c.edge(e) for e,*_ in L)
  choices=[]; remaining=[]; checked=0
  for i,L in enumerate(parts):
   v=[]
   if prep(L) and c.search.validate([L]):v.append(L)
   W=sites.get(i,[])
   unique={(tuple(s['anchors']),tuplepath(s['bypass'])):s for s in W}
   ws=sorted(unique.values(),key=lambda x:x['anchors'])
   for size in range(1,min(len(ws),5)+1):
    for cand in itertools.combinations(ws,size):
     if any(a['anchors'][1]>=z['anchors'][0] for a,z in itertools.pairwise(cand)):continue
     if checked>2000:break
     path=[];cursor=0
     for u in cand:
      A,Z=u['anchors'];[a,di,f],[z,dr,l]=u['fixed_ports']
      if (a,di)!=L[A][:2] or (z,dr)!=L[Z][:2] or (a,di,f)!=tuple(u['bypass'][0][:3]) or tuple(u['bypass'][-1])!=(z,dr,float(not dr),l):
       # Last rail can be clipped from an internal fraction when the search used a same-edge join.
       if (z,dr,l)!=(u['bypass'][-1][0],u['bypass'][-1][1],u['bypass'][-1][3]):break
       if (a,di)!=L[A][:2] or (z,dr)!=L[Z][:2] or (a,di,f)!=tuple(u['bypass'][0][:3]):break
      path+=list(L[cursor:A])
      if abs(L[A][2]-f)>1e-8:path.append((a,di,L[A][2],f))
      path+=list(u['bypass'])
      if abs(l-L[Z][3])>1e-8:path.append((z,dr,l,L[Z][3]))
      cursor=Z+1
     else:
      path+=list(L[cursor:]);checked+=1
      if not prep(path):continue
      k=c.search.validate([path])
      if k and 0<travel(c,k,r[1])<=ss[i+1][3]-ss[i][4]:v.append(tuple(k))
   v=list(dict.fromkeys(v));choices.append(v)
   if not v:remaining.append(i)
  whole=[]; per_leg=[]
  if not remaining:
   for pair in itertools.islice(itertools.product(*choices),200):
    k=c.search.validate(pair)
    if k and k not in whole:
     whole.append(k);per_leg.append(pair)
  row=dict(run=ri,code=r[1],day=D,local_checked=checked,patched_leg_counts=[(i,len(choices[i])) for i in sites],missing_legs=remaining,whole_directed_candidates=len(whole),unique_course_legs=per_leg[0] if len(whole)==1 else None)
  report.append(row);print(js({k:v for k,v in row.items() if k!='unique_course_legs'}),flush=True)
(P/'R202-bypass-composition.json').write_text(js(dict(graph=graph_sig(),read_only=True,rows=report))+'\n',encoding='utf8')
