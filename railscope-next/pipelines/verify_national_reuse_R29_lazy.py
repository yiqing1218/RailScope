import sqlite3,sys,json
from pathlib import Path
from national_reuse_R29 import ro
p=Path(sys.argv[1]);c=ro(p); base=Path(sys.argv[2]); d=ro(base)
scalar=lambda q:c.execute(q).fetchone()[0]
groups=c.execute("select x.target_day,count(*) from train_motion_reuse x group by 1 order by 1").fetchall()
assert len(groups)==88 and sum(x[1] for x in groups)==160994
assert scalar('select count(*) from motion')==d.execute('select count(*) from motion').fetchone()[0]
assert scalar("select count(*) from motion m join train_motion_reuse x on x.target_run=m.run")==0
assert scalar("select count(*) from train_motion_reuse where target_day in ('2026-12-02','2026-12-03','2026-12-04')")==0
for n, in d.execute("select name from sqlite_master where type='table' and (name like '%identity%' or name like '%number%')"):
 assert n.replace('_','').isalnum()
 assert c.execute(f'select * from "{n}"').fetchall()==d.execute(f'select * from "{n}"').fetchall(),n
counts={}
for day in ['2026-12-05','2026-12-15','2026-12-27','2026-12-28','2027-03-01']:
 rows=c.execute('''select distinct x.target_run,m.bucket,m.start,m.end,m.leg,m.stationary from train_motion_reuse x
 join motion m on m.run=x.source_run and m.day=x.source_day where x.target_day=? and m.bucket between 37 and 48''',(day,)).fetchall()
 counts[day]=len(rows)
 assert (len(rows)==0)==(day=='2027-03-01')
 assert all(x[0].split(':')[1]==day.replace('-','') for x in rows)
assert scalar("select count(*) from run where day='2026-12-03' and corridor is not null")==5373
print(json.dumps(dict(group_count=len(groups),total=sum(x[1] for x in groups),persisted_motion=scalar('select count(*) from motion'),projection_rows_window=counts,checked_identity_preserved=True),ensure_ascii=False))
