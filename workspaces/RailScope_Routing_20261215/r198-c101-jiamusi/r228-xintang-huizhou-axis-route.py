"""Match Xintang same-berth path to alternate high-speed (not city intercity) HUA terminal ports."""
import json
from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'r222-xintang-guangshan-field-local.py').read_text('utf8').split('rank=[]')[0]
ns={'__file__':str(p/'r222-xintang-guangshan-field-local.py')}
exec(compile(src,ns['__file__'],'exec'),ns)
X,W,H=ns['X'],ns['W'],ns['H']
old_ports=ns['ports']; K=ns['K']; search=ns['c'].search
axis=json.loads((p/'R228-huizhou-national-platform-axis-candidates.json').read_text('utf8'))
assert axis['formal_writes']==0 and not axis['strict_passenger_bearing_proof']
ends={}
for out in axis['rows']:
 for side in out['sides']:
  id=side['edge']; f=side['frac']
  if id not in K:continue
  for d in (True,False):
   if K[id][4 if d else 5]: ends[(id,d,f)]=[out['face_axis'],out['platform_refs'],side['side']]
def ports(st):
 return ends if st==H else old_ports(st)
ns['ports']=ports
links=ns['links']
result=[]
for a,x,b in ((W,X,H),(H,X,W)):
 al=links(a,x); br=links(x,b)
 agg=[]
 for start,pivot,met,L in al:
  for pivot2,end,met2,R in br:
   if pivot!=pivot2 or not search.validate([L,R]):continue
   agg.append(dict(start=start,end=end,pivot=pivot,distance_m=round(met+met2,2),
                   support=[ports(a)[start],ports(x)[pivot],ports(b)[end]],legs=[L,R]))
 result.append(dict(chain=(a,x,b),positive_or_axis_ports=[len(ports(t)) for t in (a,x,b)],
                    left=len(al),right=len(br),strict_graph_same_berth=len(agg),examples=sorted(agg,key=lambda r:r['distance_m'])[:20]))
 print(a,x,b,len(al),len(br),len(agg),flush=True)
out=p/'R228-xintang-huizhou-axis-route-candidates.json'
with out.open('x',encoding='utf8') as g:
 json.dump(dict(formal_writes=0,route_only_not_positive_all_passenger_gate=True,
                graph=axis['graph'],rows=result),g,separators=(',',':'))
