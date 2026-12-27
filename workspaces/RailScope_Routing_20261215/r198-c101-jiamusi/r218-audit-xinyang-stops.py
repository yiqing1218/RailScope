"""Read-only commuter stop-location audit at Xinyang East, on two plan dates."""
import csv, functools, json, runpy, sys
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py')); b=g['opened'](g['BASE']); c=g['opened'](g['CAN'])
from frontier_exact import sources,contact
gs,_=sources(c)
MAIN={'osm:way:246051259','osm:way:246051263'}
@functools.cache
def on(lid,arrive):
    clips=json.loads(b.execute('select edges from leg where id=?',[lid]).fetchone()[0])
    clips=[q for q in clips if abs(q[2]-q[3])>1e-7]
    return (clips[-1][0],clips[-1][3]) if arrive else (clips[0][0],clips[0][2])
@functools.cache
def mapped(e,f):
    q=contact(c,gs,'OYN',e,f)
    return [q['way'],q['positive']]
out=[]
for d in ('2026-12-03','2026-12-18'):
    select="""select r.id,r.code,r.corridor,s.arrival,s.departure from run r
    JOIN stop s on s.run=r.id and s.station='OYN' where r.day=? and r.record='dated_plan'
    order by r.code,r.id"""
    for rid,code,co,arr,dep in b.execute(select,[d]):
        if not co:
            out.append([d,code,rid,'','no_route','[]']); continue
        source=b.execute('select source_run,source_day from train_motion_reuse where target_run=?',[rid]).fetchone() or (rid,d)
        legs=b.execute('select distinct start,end,leg from motion where run=? and day=? and stationary=0 and (end=? or start=?) order by start,end,leg',(*source,arr,dep)).fetchall()
        pos=[mapped(*on(j,e==arr)) for st,e,j in legs]
        k=('no_stopping_motion' if not pos else
           'mainline_no_platform' if any(not faces and w in MAIN for w,faces in pos) else
           'adjacent_faces' if all(faces for w,faces in pos) else 'other_suspect')
        out.append([d,code,rid,co,k,json.dumps(pos,separators=(',',':'))])
if len(sys.argv)==2:
    with Path(sys.argv[1]).open('x',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f); wr.writerow(['date','train','run','corridor','status','ways_and_nearby_mapped_faces']); wr.writerows(out)
for d in ('2026-12-03','2026-12-18'):
    from collections import Counter
    print(d,dict(Counter(k for day,_,_,_,k,_ in out if day==d)))
