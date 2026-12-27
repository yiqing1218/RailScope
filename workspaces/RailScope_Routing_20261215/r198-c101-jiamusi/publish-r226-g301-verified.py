"""Single-scope G301 formal plan reference publisher, gated by audited R226 signed and native evidence."""
import json,os,runpy,subprocess,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
w=runpy.run_path(str(P/'publish-r226-g301-guarded-dry-run.py'))
for k in ('BASE','IDS','N','opened','prepared','stage','undo','query','h','js','save','graph_sig','old','SOURCE_LABEL'):
 globals()[k]=w[k]
R=P/'r226-g301-formal-reference-v2'
def day_counts(c):
 return c.execute("select day,count(*),sum(corridor is not null) from run where record='dated_plan' and day in ('2026-12-03','2026-12-18') group by day order by day").fetchall()
def checks(c,rows,j):
 original={q['old'][0]:q['stops'] for q in rows}
 for q in j['runs']:
  rid=q['old'][0]
  assert old(c,rid)==tuple(q['new']) and query(c,'stop',rid)==original[rid] and h(query(c,'stop',rid))==q['stops']
  assert query(c,'motion',rid)==[tuple(a) for a in q['motion']]
  reuse=c.execute("select * from train_motion_reuse where target_run=?",[rid]).fetchone()
  assert reuse==(tuple(q['reuse']) if q['reuse'] else None)
  assert c.execute("select evidence from reference_route_recovery where run=?",[rid]).fetchone()==(q['evidence'],)
 assert c.execute("select source from corridor where id=?",[j['corridor'][0]]).fetchone()==(SOURCE_LABEL,)
def main():
 mode=sys.argv[1:]
 native_dry=json.loads((P/'r226-g301-plan-reference-dry-run-v2'/'readback.json').read_text('utf8'))
 assert native_dry['isolated_only'] and native_dry['rollback_rehearsed'] and native_dry['run_ids']==list(IDS)
 graph,proof,rows=prepared()
 with closing(opened(BASE)) as c: before=day_counts(c)
 assert native_dry['native']==proof and proof['native_runs']==2
 print(js(dict(scope=list(IDS),graph=graph,live_baseline=before,
      simulated_plan_reference=True,full_native_isolated=proof,production_write=mode==['--publish'])),flush=True)
 if mode==['--preflight']:return
 assert mode==['--publish'] and not R.exists(), 'explicit --publish required, no stale restart of journal'
 R.mkdir()
 g=runpy.run_path(str(P/'apply-dated-reuse.py')); connect=g['connect']
 j=dict(runs=[],legs=[])
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:
   assert day_counts(c)==before and graph_sig()==graph
   stage(c,graph,proof,rows,j)
   after=[(day,total,old_n+1) for day,total,old_n in before]
   assert day_counts(c)==after
   checks(c,rows,j)
   c.execute('savepoint rollback_rehearsal');undo(c,j);assert day_counts(c)==before
   c.execute('rollback to rollback_rehearsal');c.execute('release rollback_rehearsal')
   checks(c,rows,j);save(R/'rollback.json',j);c.commit()
  except BaseException:c.rollback();raise
 try:
  cases=[]
  for q in rows:
   case=dict(q['samples']); samples=case['samples']; case['samples']=[samples[j] for j in (0,len(samples)//2,len(samples)-1)]
   case['corridor']=j['corridor'][0]; cases.append(case)
  case_file=R/'production-cases.json';save(case_file,cases)
  env=os.environ|dict(RS_PUBLISH_DB=str(BASE),RS_CASES=str(case_file),RS_RECEIPT=str(R/'native.json'),RS_FORMAL_VERIFY='1')
  subprocess.run([str(N)],cwd=R,env=env,check=True,timeout=420)
  native=json.loads((R/'native.json').read_text('utf8'))
  assert not native['isolated_only'] and native['native_runs']==2 and native['original_points']==6 and native['negative_points']==proof['negative_points']==94
  with closing(opened(BASE)) as c: checks(c,rows,j); assert day_counts(c)==after and graph_sig()==graph
  result=dict(before=before,after=after,dated_reads=2,physical_corridors=1,source_run_reuses=1,isolated=proof,native=native,actual_dispatch_not_proven=True)
  save(R/'readback.json',result);print(js(result),flush=True)
 except BaseException:
  with closing(connect()) as c:
   c.execute('begin immediate')
   try:undo(c,j);assert day_counts(c)==before;c.commit()
   except BaseException:c.rollback();raise
  raise
if __name__=='__main__': main()
