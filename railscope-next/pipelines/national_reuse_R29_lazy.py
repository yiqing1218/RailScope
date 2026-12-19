"""Build an independent scratch DB with lazy cross-date motion; never modify input DBs."""
import argparse,csv,json,sqlite3,time
from collections import Counter
from pathlib import Path
from national_reuse_R29 import check,ro,digest,P,candidate_unchanged,OLD_DAYS,filehash
from national_reuse_R29_materialize import verify_row
def attach(dst,targets,cache,meta):
 canonical=meta['canonical_expected_sha256']
 with dst:
  dst.execute('''CREATE TABLE train_motion_reuse(target_run TEXT PRIMARY KEY REFERENCES run(id),
    target_day TEXT NOT NULL, source_run TEXT NOT NULL REFERENCES run(id), source_day TEXT NOT NULL,
    proof_sha256 TEXT NOT NULL CHECK(length(proof_sha256)=64), CHECK(target_day<>source_day)) WITHOUT ROWID''')
  dst.execute('create index train_motion_reuse_by_day on train_motion_reuse(target_day,source_run,target_run)')
  update=[]; insert=[]; mmd={k:digest(v[2]) for k,v in cache.items()}
  for row in targets:
   rid,day,co,old,fp=(row[k] for k in ('run_id','day','corridor','template_run','schedule_hash'))
   b,seq,mm=cache[old]
   proof=digest(('GTFS-EXACT-MOTION-REUSE-V1',rid,day,old,b[0],co,fp,canonical,meta['old_feed_sha256'],meta['new_feed_sha256'],mmd[old]))
   update.append((co,rid))
   insert.append((rid,day,old,b[0],proof))
  dst.executemany("update run set corridor=?,reason='' where id=? and corridor is null",update)
  dst.executemany('insert into train_motion_reuse values(?,?,?,?,?)',insert)
  check(not dst.execute('''select 1 from train_motion_reuse x join run r on r.id=x.target_run join run s on s.id=x.source_run
    where r.day<>x.target_day or s.day<>x.source_day or r.corridor is null or s.corridor is null or r.corridor<>s.corridor limit 1''').fetchone(),'target/source corridor mismatch')
  check(not dst.execute('''select 1 from train_motion_reuse x join motion m on m.run=x.target_run limit 1''').fetchone(),'target must not own a duplicated motion row')
  check(dst.execute('select count(*) from train_motion_reuse').fetchone()==(len(targets),),'map count verification failed')
 return Counter(row['day'] for row in targets)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--mapping',type=Path,required=True);ap.add_argument('--candidate',type=Path,required=True)
 ap.add_argument('--output-copy',type=Path,required=True);ap.add_argument('--day',action='append');ap.add_argument('--allow-rechecked-additive-base',action='store_true')
 args=ap.parse_args();t=time.time(); out=args.output_copy.resolve()
 check(out.parent==P and not out.exists() and out.suffix=='.sqlite','requires fresh scratch file in script directory')
 meta=json.loads(args.mapping.with_suffix('.json').read_text(encoding='utf-8'))
 check(meta['canonical_bytes_verified'],'plan missing canonical byte validation')
 check(Path(meta['candidate']).resolve()==args.candidate.resolve() or args.allow_rechecked_additive_base,'mapping prepared for different candidate; explicit rebasing required')
 with args.mapping.open(encoding='utf-8',newline='') as f:
  targets=[r for r in csv.DictReader(f) if not args.day or r['day'] in args.day]
 check(targets and not (set(x['day'] for x in targets)&set(OLD_DAYS)),'invalid plans')
 if not args.day:check(len(targets)==meta['results_count'],'map was truncated or changed')
 inp=ro(args.candidate); inp.execute('BEGIN'); check(inp.execute("select value from meta where key='snapshot'").fetchone()==(meta['snapshot'],),'snapshot changed'); cache={}; corr=set(); source_motion_before=inp.execute('select count(*) from motion').fetchone()[0]
 for r in targets:
  verify_row(inp,r,cache);corr.add(r['corridor'])
 c=ro(meta['formal'])
 candidate_unchanged(c,inp,'corridor','id',corr)
 candidate_unchanged(c,inp,'leg','id',{x[3] for _,_,mm in cache.values() for x in mm})
 dst=sqlite3.connect(out);inp.backup(dst);dst.execute('pragma foreign_keys=on')
 counts=attach(dst,targets,cache,meta)
 check(dst.execute('select count(*) from motion').fetchone()[0]==source_motion_before,'existing motion count changed')
 check(not dst.execute('select 1 from pragma_foreign_key_check limit 1').fetchone(),'foreign key regression')
 sample=dst.execute('''select x.target_run, x.source_run, count(*) from train_motion_reuse x join motion m on m.run=x.source_run and m.day=x.source_day
  where x.target_day=? group by x.target_run order by x.target_run limit 3''',(min(counts),)).fetchall()
 check(bool(sample),'no mapped source clock intervals')
 report=dict(output=str(out),base=str(args.candidate),total=len(targets),motion_rows_physically_added=0,
   deduped_copy_equivalent_rows=sum(int(x['motion_rows']) for x in targets),days=counts,base_rechecked_against=meta['candidate'],projected_sample=sample,elapsed_seconds=round(time.time()-t,2))
 out.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 dst.close();inp.close();c.close()
 print({k:v for k,v in report.items() if k!='days'})
if __name__=='__main__':main()
