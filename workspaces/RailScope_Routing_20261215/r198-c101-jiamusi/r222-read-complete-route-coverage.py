"""Read-only status, counting dated runs, distinct planned patterns, and five deduped cohorts."""
import collections,hashlib,itertools,json,runpy,sys
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py')); db=g['opened'](g['BASE'])
if not db.in_transaction: db.execute('BEGIN')
rows=db.execute("select id,day,code,corridor,reason from run where record='dated_plan' order by id").fetchall()
stats=collections.defaultdict(lambda:[0,0]); groups={}
for rid,day,code,corridor,reason in rows:
    stats[day][0]+=1; stats[day][1]+=bool(corridor)
    groups[rid]=(day,code,corridor,reason)
rank=json.loads((P/'R204-cross-date-repair-index.json').read_text(encoding='utf8'))['rank']
roots=('osm:node:13748926035','osm:node:13748926176','osm:node:8181494860','osm:node:7785605251','osm:node:9808277555')
wanted=tuple(next(i for i,v in enumerate(rank) if root in v['nodes']) for root in roots)
labels=('广州东／广州新塘','广州站东咽喉','郑州枢纽','北京西南咽喉','哈尔滨西咽喉')
keys={i:set(rank[i]['source_trip_keys']) for i in wanted}
ex={}; sheets=[]
for rid,(day,code,co,reason) in groups.items():
    if day!='2026-12-03': continue
    k=rid.rsplit(':',1)[-1]
    subset=[lab for i,lab in zip(wanted,labels) if k in keys[i]]
    if subset:
        sheets.append([code,day,'；'.join(subset),'已入正式库' if co else '尚未正式入库',reason or '',rid,co or ''])
assert len(sheets)==306
if '--patterns' in sys.argv:
    pattern_stats={}
    # Streaming stops in run key order, stored dates separate from the stop signature.
    records=db.execute("""select s.run,s.station,s.code,s.arrival,s.departure from stop s
        cross join run r on s.run=r.id where r.record='dated_plan' order by s.run,s.seq""")
    for rid,ss in itertools.groupby(records,lambda row:row[0]):
        day,code,co,reason=groups[rid]
        stops=tuple(r[1:] for r in ss)
        k=(code,stops)
        a=pattern_stats.setdefault(k,[0,0]); a[0]+=1; a[1]+=bool(co)
    ex=dict(unique_plan_patterns=len(pattern_stats),
            any_date_has_reference=sum(a[1]>0 for a in pattern_stats.values()),
            all_dates_have_reference=sum(a[0]==a[1] for a in pattern_stats.values()),
            none_have_reference=sum(a[1]==0 for a in pattern_stats.values()),
            total_in_patterns=sum(a[0] for a in pattern_stats.values()))
summary=dict(days=stats,dated_runs=len(rows),dated_with_reference=sum(bool(x[3]) for x in rows),
             five=dict(distinct=len(sheets),formal=sum(x[3]=='已入正式库' for x in sheets)),patterns=ex)
print(json.dumps({k:v for k,v in summary.items() if k!='days'},ensure_ascii=False),flush=True)
if '--csv' in sys.argv:
    import csv, datetime
    out=P/('RailScope-五组车次正式库状态-'+datetime.datetime.now().strftime('%H%M%S')+'.csv')
    with out.open('x',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['车次','运营日','所属问题组（可交叉）','正式库状态','库内保留原因','运行实例','共享通道']);w.writerows(sorted(sheets))
    print(out.name,flush=True)
