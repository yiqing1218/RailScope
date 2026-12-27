import functools, math
from pathlib import Path
from shapely.geometry import Point
exec(Path('r222-xintang-22-same-berth-splice.py').read_text('utf8').split('rows=[]')[0].replace('114.76,23.74','116.9,23.74').replace("c=g['Scoped']", "guard.update(('a67589b1-a536-5d29-bc2a-7303b4a9c082','ff103592-a197-557b-9290-7d90a108a404','dcbad2c8-cf29-520b-a45c-c541faa2370d'));c=g['Scoped']"))
from frontier_exact import rail_rows
from throat import xy_of
Q=next(v for v in g['rd'](P/'R222-xintang-22-same-berth-splice.json')['rows'] if v['code']=='G8442');r=Q['run']
S=g['calls'](b,r);st=[s[1] for s in S]
R=b.execute('select distinct q.start,q.end,l.edges from quarantine_crossing_motion_v1 q join leg l on l.id=q.leg where q.run=? and q.stationary=0 order by q.start,q.end',(r,)).fetchall()
L=[tuple(tuple(e) for e in json.loads(z[-1]) if abs(e[3]-e[2])>1e-8) for z in R]
for n,j,C in Q['best']['mods']:L[n]=tuple(map(tuple,C))
lim=[z-a for a,z,*_ in R]
@functools.cache
def ports(st):
 x,y=xy_of(b,st);o=Point(x,y); sx=111195*math.cos(math.radians(y));out={}
 for e,_ in rail_rows(m,(x-.018,y-.014,x+.018,y+.014)):
  if e not in K or K[e][2]<30 or (tags(e).get('service') in ('crossover','spur','yard') and e not in guard):continue
  line=gs(e)[1]
  F=[]
  for f in (i/36 for i in range(1,36)):
   p=line.interpolate(f,normalized=True)
   if math.hypot((p.x-x)*sx,(p.y-y)*111195)>980:continue
   if G:=good(st,e,f):F.append((f,G))
  if len(F)>=3:
   f,G=F[len(F)//2]
   for d in (True,False):
    if K[e][4 if d else 5]:out[(e,d,f)]=G
 print('ports',st,len(out),[(gs(q[0])[0],v) for q,v in out.items()],flush=True)
 return out
miss=Q['best']['hold_faces']; sol=[]
def walk(C,j,history):
 if j==len(miss):
  if load(itertools.chain.from_iterable(C)) and c.search.validate(C):
   sol.append((C,history))
  return
 key=miss[j]; n=st.index(key)
 for p,F in ports(key).items():
  U=splice(C[n-1],p,True,lim[n-1]) if n else None
  V=splice(C[n],p,False,lim[n]) if n<len(C) else None
  if (n and not U) or (n<len(C) and not V):continue
  print('local rebound',key,p,flush=True)
  X=C[:]
  if n:X[n-1]=U
  if n<len(C):X[n]=V
  if U and V and not c.search.validate([U,V]):continue
  walk(X,j+1,history+[(n,p,F)])
for b0 in miss:ports(b0)
walk(L,0,[])
print('solutions',len(sol),flush=True)
for C,h in sol[:1]:
 t=[seconds(v) for v in C]; assert all(a<=b for a,b in zip(t,lim))
 pp=[prm(j,False) for j in C]+[prm(C[-1],True)]
 face=[good(s,e,f) for s,(e,d,f) in zip(st,pp)]
 print(st,face,t,lim,flush=True)
 assert all(face)
 with (P/'R222-g8442-all-platforms.json').open('x',encoding='utf8') as out:
  out.write(g['js'](dict(read_only=True,graph=F['graph'],source=Q['run'],dated=[Q['run'],*[x['run'] for x in Q['same_exact_day']]],stops=st,faces=face,seconds=t,planned=lim,yard_ids=sorted(guard),path=C)))
