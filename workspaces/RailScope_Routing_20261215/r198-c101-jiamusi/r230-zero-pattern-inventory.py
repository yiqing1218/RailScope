"""Inventory exact timetable patterns with no formal corridor on any known date."""
import collections as C,itertools as I,json,sqlite3,runpy,hashlib,sys
from pathlib import Path
P=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
def J(p):return json.loads(p.read_text('utf-8-sig'))
def ro(p):return sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
def pid(code,ss):return hashlib.sha256(json.dumps([code,ss],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
manifest=g['graph_sig'](); b=ro(g['BASE']); b.execute('begin')
N=b.execute("select id,day,code,corridor,reason,stop_count from run where record='dated_plan' order by id").fetchall()
runs={r[0]:r[1:] for r in N}
del N
persons={}; total=C.defaultdict(lambda:[0,0])
it=b.execute("select s.run,s.station,s.code,s.arrival,s.departure from stop s cross join run r on s.run=r.id where r.record='dated_plan' order by s.run,s.seq")
stats={}
tally=0
for r, rows in I.groupby(it,lambda v:v[0]):
 d,co,ref,why,n=runs[r]
 ss=tuple(v[1:] for v in rows)
 k=(co,ss)
 z=stats.setdefault(k,[]); z.append(r)
 tally+=1
assert tally==len(runs),(tally,len(runs))
missing={}
for (code,ss),members in stats.items():
 keys=[runs[v] for v in members]
 seen=sum(bool(v[2]) for v in keys)
 for d,_,rf,*_ in keys:total[d][0]+=1;total[d][1]+=bool(rf)
 if seen:continue
 u=pid(code,ss)
 assert u not in missing
 missing[u]={'code':code,'stops':ss,'date_count':len({v[0] for v in keys}),'run_count':len(members),'dates':sorted({v[0] for v in keys}),
  'runs':members,'representatives':{'first':members[0],'last':members[-1]},'database_reason_counts':C.Counter(v[3] for v in keys),
  'proofs':[],'historical_gates':[]}
 for r in members:persons[r]=u
summary={'operating_days':len(total),'dated_runs':len(runs),'patterns':len(stats),'zero_ref_patterns':len(missing),'zero_ref_dated_runs':len(persons),
 'coverage_on_some_date_patterns':len(stats)-len(missing),'fully_covered_patterns':sum(all(runs[t][2] for t in members) for members in stats.values()),
 'formal_readback':{d:total[d] for d in ('2026-12-03','2026-12-16','2026-12-18')}}
print('full census',g['js'](summary),flush=True)
if '--save' in sys.argv:
 save(P/'R230-zero-pattern-inventory.json',dict(graph=manifest,summary=summary,patterns=missing))
