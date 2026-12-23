"""Reuse one strictly published anchor within its existing service epoch, with per-day native gate.
Default read-only census; --apply requires an explicit result folder. No cross-regime inference."""
import argparse,pathlib,sys,json,subprocess,os,hashlib,re
sys.path.insert(0,r'D:\RailScope\tools\single-case-lab')
import discover_exact_date_reuse as d
import validate_exact_date_reuse as v
import apply_exact_date_reuse as a
from active_formal_map import resolve_map
def read(f):return json.loads(f.read_bytes())
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--publication',type=pathlib.Path,required=True)
 p.add_argument('--proposal',type=pathlib.Path,required=True)
 p.add_argument('--verdict',type=pathlib.Path,required=True)
 p.add_argument('--out',type=pathlib.Path)
 p.add_argument('--apply',action='store_true')
 p.add_argument('--only-plan',type=pathlib.Path,help='Exact approved missing run/day pairs, including the published anchor')
 p.add_argument('--grouped',action='store_true',help='Exact same timetable, path, motion and track effectivity: native first/last per sub-period; fallback to per-date checks if either fails')
 args=p.parse_args()
 pub,q,j=map(read,(args.publication,args.proposal,args.verdict))
 s,sd,co=pub['run'],pub['day'],pub['corridor']
 allowed=None
 if args.only_plan:
  allowed={tuple(x) for x in read(args.only_plan)['pending']};assert (s,sd) in allowed;allowed.remove((s,sd))
  assert all(d.period(td)==d.period(sd) and t.split(':',2)[-1]==s.split(':',2)[-1] for t,td in allowed)
 assert pub['status']=='formal_readback_pass' and (q['run'],q['day'])==(s,sd)==(j['run'],j['day']) and j['strict_track_and_clock_chain'] is True and j['station_seams_compatible'] is True
 m=resolve_map(verify=True);assert a.CANONICAL==m['canonical'];pin=pathlib.Path(r'D:\RailScope\RailScope-Formal-Release.json');pin_hash=hashlib.sha256(pin.read_bytes()).hexdigest();rr=[z['clips'] for z in q['legs']]
 with d.ro() as c:
  row=c.execute("select code,corridor from run where id=? and day=? and record='dated_plan'",(s,sd)).fetchone();assert row and row[1]==co;code=row[0]
  saved=[json.loads(r[0]) for r in c.execute("select l.edges from corridor c join json_each(c.parts) j join leg l on l.id=j.value where c.id=? order by cast(j.key as integer)",(co,))]
  assert saved==rr,'published anchor physical geometry does not match supplied proposal'
  sig=d.hash_(d.load_calls(c,s));md=d.hash_(v.moves(c,s,sd));bind=a.binding_data(c,s,sd,co);assert bind;items=[]
  # Never republish dates already covered by accepted legacy formal evidence.
  c.execute('attach database ? as legacy',((d.D.parent/'legacy-reference.sqlite').as_uri()+'?mode=ro',))
  # Timetable dates are data, not a hard-coded end-of-window. The service epoch is still mandatory.
  for t,td,why in c.execute("select r.id,r.day,r.reason from run r left join legacy.formal_reference_accepted l on l.run=r.id and l.day=r.day where r.code=? and r.record='dated_plan' and r.corridor is null and l.run is null order by r.day",(code,)):
   if d.period(td)!=d.period(sd) or (allowed is not None and (t,td) not in allowed):continue
   r=[t,td,co,why,sig,s,sd,s,md]
   if v.candidate_state(c,r):items.append(r)
  if allowed is not None:assert {tuple(x[:2]) for x in items}==allowed,'exact missing-date allowlist changed'
 print(json.dumps(dict(code=code,anchor=sd,eligible=len(items),apply=args.apply)),flush=True)
 if not args.apply:return
 assert args.out and not args.out.exists()
 B=args.out;B.mkdir();a.E=B;a.PLAN=B/'ready.json';a.NATIVE=v.NATIVE.with_name('single_case_verify_mainline.exe')
 with v.conn(m['canonical']) as can:
  for eid in {z[0] for cc in rr for z in cc}:
   state,raw=can.execute('select e.status,s.tags from entity e join source_object s on s.ref=e.source_ref where e.id=?',(eid,)).fetchone();assert state=='operating';tags=json.loads(raw)
   for r in items:
    for k in ('start_date','opening_date','railway:opening_date'):
     w=tags.get(k);assert not(isinstance(w,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',w) and w>r[1])
    for k in ('end_date','closed:date','disused:date','abandoned:date'):
     w=tags.get(k);assert not(isinstance(w,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',w) and w<=r[1])
 ready=[];checks=[];group_proofs=[]
 def native(r):
  t,td=r[:2];f=B/(td+'.proposal.json');f.write_text(d.compact(dict(day=td,run=t,legs=[dict(clips=z) for z in rr])),encoding='utf8')
  z=json.loads(subprocess.check_output([str(a.NATIVE),str(a.CANONICAL),str(d.D),str(f)],encoding='utf8',timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
  vf=f.with_suffix('.verdict.json');vf.write_text(d.compact(z),encoding='utf8')
  ok=z.get('run')==t and z.get('day')==td and z.get('read_only') is True and z.get('strict_track_and_clock_chain') is True and z.get('station_seams_compatible') is True and len(z.get('legs',[]))==len(rr) and all(x['strict'] for x in z['legs']) and len(z.get('joins',[]))==len(rr)-1 and all(x['same_port_and_supported'] for x in z['joins'])
  rec=dict(run=t,day=td,passed=ok,verdict_sha=hashlib.sha256(vf.read_bytes()).hexdigest())
  checks.append(rec);print(td,ok,flush=True);return ok,rec
 if args.grouped:
  import collections
  groups=collections.defaultdict(list)
  for r in items:groups[0 if r[1]<'2026-12-28' else 1 if r[1]<'2027-03-01' else 2].append(r)
  for epoch,g in groups.items():
   reps=[g[0]] if len(g)==1 else [g[0],g[-1]]
   verified={r[0]:native(r) for r in reps}
   if all(z[0] for z in verified.values()):
    ready.extend(g)
    group_proofs.append(dict(epoch=epoch,dates=[r[1] for r in g],same_signed_path_sha=d.hash_(rr),exact_calls_sha=sig,motion_sha=md,representatives=[z[1] for z in verified.values()],all_dates_effectivity_checked=True))
   else:
    for r in g:
     ok,_=verified[r[0]] if r[0] in verified else native(r)
     if ok:ready.append(r)
 else:
  for r in items:
   ok,_=native(r)
   if ok:ready.append(r)
 assert hashlib.sha256(pin.read_bytes()).hexdigest()==pin_hash
 a.PLAN.write_text(d.compact(dict(graph_manifest_sha=hashlib.sha256(a.CANONICAL.with_name('manifest.json').read_bytes()).hexdigest(),native_sha=hashlib.sha256(a.NATIVE.read_bytes()).hexdigest(),stage_summary={'source':code+' strict published anchor, same trip epoch exact clocks','grouped':args.grouped,'groups':group_proofs,'checked_dates':len(items),'actual_native_checks':len(checks)},native=checks,rows=ready,bindings={d.hash_([s,sd,co]):bind})),encoding='utf8')
 print('ready',len(ready),flush=True)
 if ready:a.apply()
if __name__=='__main__':main()
