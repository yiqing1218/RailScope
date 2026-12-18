"""Find valid stop cuts under actual national (not Guanghui) station platform edges."""
import collections,json,math,runpy
from pathlib import Path
from shapely.geometry import Point
g=runpy.run_path(str(Path(__file__).parent/'apply-dated-reuse.py')); c=g['opened'](g['CAN'])
from frontier_exact import sources,rail_rows,contact
gs,_=sources(c)
B=(114.37222,23.18110,114.37712,23.18540)
C=Point(114.3748,23.1832)
faces={f'osm:way:{x}' for x in range(1504509810,1504509815)}
diag=[]; passing={}
for e,_ in rail_rows(c,B):
 a=c.execute("select x.class,x.status,x.source_ref,s.tags,k.meters,k.forward,k.reverse from entity x join source_object s on s.ref=x.source_ref join edge k using(id) where x.id=?",[e]).fetchone()
 if not a or a[1]!='operating' or a[0] not in ('high_speed','siding','yard','crossover') or a[4]<100:continue
 w,geom=gs(e); tag=json.loads(a[3])
 if tag.get('service')=='crossover':continue
 v=[]; hist=collections.Counter(); ds=[]
 num=int(min(140,max(30,a[4]/4)))
 for i in range(1,num):
  f=i/num;q=geom.interpolate(f,normalized=True)
  if not(B[0]<=q.x<=B[2] and B[1]<=q.y<=B[3]):continue
  out=contact(c,gs,'HUA',e,f)
  for pf in out['faces']:
   if pf['platform'] in faces:
    hist[(pf['platform'],pf['reason'])]+=1
    ds.append((pf['distance_m'],pf['platform']))
  good=sorted(faces.intersection(out['positive']))
  if good:v.append((i,f,good))
 contiguous=[v[j] for j in range(1,len(v)-1) if v[j-1][0]+1==v[j][0]==v[j+1][0]-1 and v[j-1][2]==v[j][2]==v[j+1][2]]
 if contiguous:
  r=contiguous[len(contiguous)//2]
  passing[e]=dict(source=w,cl=a[0],correct_operator_faces=r[2],frac=r[1],points=len(v),signs=list(map(bool,a[5:7])))
 print(w,e,a[0],len(v),len(contiguous),hist.most_common(4),'min',min(ds,default=None),flush=True)
 diag.append(dict(e=e,source=w,class_name=a[0],pass_count=len(v),diagnostic=[[list(k),n] for k,n in hist.items()],shortest=min(ds,default=None)))
out=Path(__file__).parent/'R228-huizhou-national-precise-ports.json'
with out.open('x',encoding='utf8') as f:f.write(g['js'](dict(pass_exact_operator=passing,contexts=diag,formal_writes=0,graph=g['graph_sig']())))
