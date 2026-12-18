"""Local physical boarding witness pin for the D-train Guangshan corridor at Zengcheng and Boluo."""
import collections,json,math,runpy
from pathlib import Path
P=Path(__file__).resolve().parent; g=runpy.run_path(str(P/'apply-dated-reuse.py'))
db=g['opened'](g['CAN']); b=g['opened'](g['BASE'])
from frontier_exact import sources,rail_rows,contact
gs,_=sources(db)
pins={'ZCA':{1531338542,1531338543},'BOA':{1390967631,1390967632}}
result={}
for s,ints in pins.items():
 allowed={f'osm:way:{n}' for n in ints}; x,y=b.execute("select * from station where id=?",[s]).fetchone()[3:5]
 B=(x-.013,y-.013,x+.013,y+.013); cand={}; note={}
 for e,_ in rail_rows(db,B):
  q=db.execute("select t.name,t.source_ref,t.class,t.status,k.meters,k.forward,k.reverse from entity t join edge k using(id) where t.id=?",[e]).fetchone()
  if not q or q[3]!='operating' or q[2] not in ('siding','yard','high_speed','spur') or q[4]<80:continue
  h=gs(e)[1]
  if h.distance(__import__('shapely').Point(x,y))>.005:continue
  v=[]; best=[]
  for i in range(1,71):
   f=i/71; r=contact(db,gs,s,e,f)
   a=set(r['positive'])&allowed
   if a:v.append((i,f,sorted(a)))
   best.extend((u['distance_m'],u['platform'],u['reason']) for u in r['faces'] if u['platform'] in allowed)
  keep=[v[j] for j in range(1,len(v)-1) if v[j-1][0]+1==v[j][0]==v[j+1][0]-1 and v[j-1][2]==v[j][2]==v[j+1][2]]
  if keep: cand[e]=dict(source=q[1],raw_class=q[2],frac=keep[len(keep)//2][1],platforms=keep[len(keep)//2][2],pass_slices=len(v),forward=bool(q[5]),reverse=bool(q[6]))
  if best:note[e]=dict(source=q[1],raw_class=q[2],nearest=min(best),num_pass=len(v))
 result[s]={'true_positive_face_ports':cand,'quality_notes':note}
 print(s,len(cand),[(v['source'],v['raw_class']) for v in cand.values()],flush=True)
with (P/'R228-guangshan-zengcheng-boluo-faces-v2.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(graph=g['graph_sig'](),station_results=result,formal_writes=0)))
