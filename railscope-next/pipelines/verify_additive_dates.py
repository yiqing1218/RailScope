from pathlib import Path
import sqlite3,sys,json
b=Path(sys.argv[1]).resolve(); n=Path(sys.argv[2]).resolve(); m=json.loads(Path(sys.argv[3]).read_text('utf-8'))
c=sqlite3.connect(n.as_uri()+'?mode=ro',uri=True)
c.execute('attach database ? as old',(b.as_uri()+'?mode=ro',))
for table in ['run','stop','station','source','motion','leg','corridor','line','line_station','section','milestone','profile']:
 assert not c.execute(f'select * from old.{table} except select * from main.{table} limit 1').fetchone(),table
 if table not in ('run','stop','station','source'):
  assert not c.execute(f'select * from main.{table} except select * from old.{table} limit 1').fetchone(),table
 print(table,'archive retained',flush=True)
for day in ['2026-12-02','2026-12-03','2026-12-04']:
 assert not c.execute('select * from main.run where day=? except select * from old.run where day=?',(day,day)).fetchone()
counts=c.execute("select day,count(*),count(corridor),source from run group by day order by day").fetchall()
assert len(counts)==m['feed_service_days']
for day,count,co,src in counts:
 d=m['dates'][day]
 if d['status']=='archived_unchanged':
  assert (count,co)==(d['retained_runs'],d['retained_corridors'])
 else:
  assert (count,co)==(d['feed_runs'],0)
  assert ('post1228-partial' in src)==(day>=m['partial_from'])
for day in ['2026-11-30','2026-12-03','2026-12-27','2026-12-28','2026-12-29','2027-01-04','2027-03-06']:
 print(day,m['dates'][day])
print('Timing conflict rows explicitly unbound:', c.execute("select count(*) from run where source like '%20261215%' and reason='missing_or_conflicting_times'").fetchone()[0])
print('OK. Existing archive fields and unchanged datasets verified; new row date/source/corridor checks passed.',flush=True)
