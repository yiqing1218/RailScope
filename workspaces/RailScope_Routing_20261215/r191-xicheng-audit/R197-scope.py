"""Read-only target cohort after the exact Deyang south-attachment proof."""
import json,sqlite3
from pathlib import Path
folder=Path(__file__).resolve().parent
db=folder.parents[2]/"data/processed/railscope-next/research/research.sqlite"
with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as c:
 c.execute("pragma query_only=on")
 rows=c.execute("""select r.day,r.id,r.code,r.corridor,p.station,s.station,n.station,s.arrival-p.departure
 from run r join stop p on p.run=r.id and p.station in ('MYW','DYW')
 join stop s on s.run=r.id and s.seq=p.seq+1 and (p.station='MYW' and s.station='DYW' or p.station='DYW' and s.station='MYW')
 left join stop n on n.run=r.id and n.seq=s.seq+1
 where r.record='dated_plan' and r.day in ('2026-12-03','2026-12-18')
 order by r.day,r.code,r.id""").fetchall()
for day in ('2026-12-03','2026-12-18'):
 d=[a for a in rows if a[0]==day and a[4:6]==('MYW','DYW')]
 c=[a for a in d if a[6]=='ICW' and a[7] is not None and 1020<=a[7]<=1080]
 old=[a for a in d if a[6]=='CMW' and a[7] is not None and a[7]>=2520]
 print(day,"south",len(d),"unbound",sum(a[3] is None for a in d),
       "Chengdudong 17–18 min unbound",sum(a[3] is None for a in c),"other Chengdu 42+ min",len(old))
out={"source":"formal dated-plan DB only; routing unconfirmed","columns":["day","run","train_code","corridor","prev","stop","next","booked_seconds"],"rows":rows}
(folder/"R197-dyw-downstream-scope.json").write_text(json.dumps(out,ensure_ascii=False,separators=(',',':'))+"\n",encoding="utf8")
