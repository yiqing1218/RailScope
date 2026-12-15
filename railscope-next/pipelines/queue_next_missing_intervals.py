"""List repeated missing timetable intervals, without proposing unverified tracks."""
import csv,sqlite3,sys
from collections import Counter,defaultdict
from itertools import pairwise
from pathlib import Path
p=Path(sys.argv[1]).resolve()
db=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
day=sys.argv[2]
def nameprofile(code):
 return '高速' if code.startswith('G') else '动车' if code.startswith(('D','C','S')) else '普速'
def savedprofile(profile):
 p=profile.removeprefix('turns-v1:').removeprefix('evidence-v1:').split(':')[0].split('+')[0].split('-')[0]
 return {'fast':'高速','mixed':'动车','classic':'普速'}.get(p)
ready={(savedprofile(p),a,b) for p,a,b in db.execute('SELECT profile,origin,destination FROM leg') if savedprofile(p)}
unbound=defaultdict(list)
for k,code,station,stop,timea,timed,physical_id in db.execute("""
 SELECT r.id,r.code,s.station,t.name,s.arrival,s.departure,t.rail_id
 FROM run r JOIN stop s ON s.run=r.id JOIN station t ON t.id=s.station
 WHERE r.day=? AND r.record='dated_plan' AND r.corridor IS NULL
 ORDER BY r.id,s.seq""",(day,)):
 unbound[k].append((code,station,stop,timea,timed,physical_id))
used=Counter(); single=Counter(); examples=defaultdict(set); attrs={}
for row in unbound.values():
 clocks=[t for a in row for t in a[3:5]]
 if len(row)<2 or None in clocks or any(x>y for x,y in pairwise(clocks)):continue
 code=row[0][0]; profile=nameprofile(code)
 items=set()
 for a,b in pairwise(row):
  key=(profile,a[1],b[1])
  if key in ready:continue
  attrs[key]=(a[2],b[2],a[-1],b[-1])
  examples[key].add(code);items.add(key)
 used.update(items)
 if len(items)==1:single.update(items)
with Path(sys.argv[3]).open('w',encoding='utf-8-sig',newline='') as f:
 writer=csv.writer(f)
 writer.writerow(['车类','前停站','后停站','前站时刻表ID','后站时刻表ID','前站地图ID','后站地图ID',
                  '涉及车次','仅缺此组车次','示例','口径'])
 for k in sorted(used,key=lambda k:(-used[k],-single[k],attrs[k][:2],k)):
  a,b,from_id,to_id=attrs[k]
  writer.writerow([k[0],a,b,k[1],k[2],from_id,to_id,used[k],single[k],' '.join(sorted(examples[k])[:8]),
                   '仅按已存区段统计；并非整趟可用，也未验证缓存区段转向'])
print('unique missing directed groups:',len(used))
for k in sorted(single,key=lambda k:(-single[k],-used[k],attrs[k][:2],k[0]))[:8]:
 print(k[0],attrs[k][0]+'→'+attrs[k][1],single[k],used[k])
