"""Read-only national GTFS corridor reuse planning. Writes only the requested report or sidecar."""
import argparse,csv,io,json,hashlib,sqlite3,zipfile,re,time
from collections import defaultdict,Counter
from pathlib import Path
P=Path(__file__).resolve().parent
FORMAL=Path('D:/RailScope/data/processed/railscope-next/research/research.sqlite')
MANIFEST=Path('D:/RailScope/data/processed/railscope-next/packs/china-osm-202609-v3/manifest.json')
OLD_DAYS=('2026-12-02','2026-12-03','2026-12-04')
OLD_SOURCE='plan:GTFS-PASSENGER'
ID=re.compile(r'^GTFS:(\d{8}):([^:]+)$')
HEADER=('run_id','day','template_run','corridor','motion_rows','schedule_hash')
def ro(p):
 c=sqlite3.connect(Path(p).resolve().as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON');return c
def check(condition,msg):
 if not condition:raise ValueError(msg)
def clock(t):
 if not t:return None
 h,m,s=map(int,t.split(':'));check(h>=0 and 0<=m<60 and 0<=s<60,'bad GTFS clock');return h*3600+m*60+s
def trip_ref(run,day):
 m=ID.fullmatch(run);return m[2] if m and m[1]==day.replace('-','') else None
def digest(v):
 return hashlib.sha256(json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def filehash(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def raw(p,want):
 with zipfile.ZipFile(p) as z:
  def rows(n):return csv.DictReader(io.TextIOWrapper(z.open(n+'.txt'),encoding='utf-8-sig'))
  trips={x['trip_id']:x for x in rows('trips') if x['trip_id'] in want}
  add=defaultdict(set);remove=defaultdict(set)
  for x in rows('calendar_dates'):
   d=x['date'];d=d[:4]+'-'+d[4:6]+'-'+d[6:]
   (add if x['exception_type']=='1' else remove)[d].add(x['service_id'])
  check('calendar.txt' not in z.namelist(),'unsupported weekly calendar needs explicit parser')
  active={d:s-remove[d] for d,s in add.items()}
  stops=defaultdict(list)
  for x in rows('stop_times'):
   if x['trip_id'] in trips:stops[x['trip_id']].append((int(x['stop_sequence']),x['stop_id'],clock(x['arrival_time']),clock(x['departure_time'])))
  return {k:(v['service_id'],v['trip_short_name'],tuple(x[1:] for x in sorted(stops[k]))) for k,v in trips.items()},active
def run_stops(c,rid):
 return tuple(c.execute('select station,arrival,departure from stop where run=? order by seq',(rid,)))
def validate_clock_run(dep,arr,n,seq):
 return (len(seq)==n and n>=2 and dep==seq[0][2] and arr==seq[-1][1] and all(
  a is not None and b is not None and 0<=a<=b and (i==0 or seq[i-1][2]<a) for i,(s,a,b) in enumerate(seq)))
def template_motion(c,rid,day,dep,arr):
 rows=tuple(sorted(set(c.execute('select day,bucket,start,end,leg,stationary from motion where run=?',(rid,)))))
 if not rows:return None
 intervals=defaultdict(set)
 for d,b,s,e,l,stationary in rows:
  if not (d==day and dep<=s<e<=arr and s//600<=b<=(e-1)//600 and stationary in (0,1)):return None
  intervals[s,e,l,stationary].add(b)
 seq=sorted(intervals)
 if seq[0][0]!=dep or seq[-1][1]!=arr or any(b[0]!=a[1] for a,b in zip(seq,seq[1:])):return None
 if any(bs!=set(range(s//600,(e-1)//600+1)) for (s,e,l,st),bs in intervals.items()):return None
 return tuple((b,s,e,l,st) for d,b,s,e,l,st in rows)
def candidate_unchanged(base,cand,table,column,ids):
 # Compare actual shared data, not just key existence or a pack-name label.
 for k in ids:
  sql=f'select * from {table} where {column}=?'
  a=base.execute(sql,(k,)).fetchone()
  b=cand.execute(sql,(k,)).fetchone()
  check(a is not None and a==b,f'{table} reference changed: {k}')
def match_destination(c, rid, n, seq):
 return len(seq)==n and run_stops(c,rid)==seq
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--candidate',type=Path,required=True);ap.add_argument('--new-source',action='append',required=True);ap.add_argument('--new-feed',type=Path,required=True)
 ap.add_argument('--formal',type=Path,default=FORMAL);ap.add_argument('--old-feed',type=Path,default=P/'gtfs.zip');ap.add_argument('--manifest',type=Path,default=MANIFEST)
 ap.add_argument('--verify-pack-bytes',action='store_true');ap.add_argument('--output-prefix',type=Path,default=P/'national_reuse_R29')
 args=ap.parse_args();start=time.time()
 check(args.output_prefix.parent.resolve()==P,'sidecar/report may only be written in script staging directory')
 prefix=args.output_prefix; c=ro(args.formal);d=ro(args.candidate)
 pack=json.loads(args.manifest.read_text(encoding='utf-8-sig')); snap=pack['snapshot'];sha=pack['files']['canonical.sqlite']
 check(snap=='china-osm-202609-v3','unexpected pack')
 for b in (c,d):
  check(b.execute("select value from meta where key='snapshot'").fetchone()==(snap,),'snapshot changed')
 if args.verify_pack_bytes:
  check(filehash(args.manifest.parent/'canonical.sqlite')==sha,'active canonical SHA256 mismatch')
 formal=[]
 for day in OLD_DAYS:
  formal.extend(c.execute("select r.id,r.day,r.code,r.departure,r.arrival,r.stop_count,r.corridor from run r join corridor co on co.id=r.corridor where r.day=? and r.source=? and r.record='dated_plan' and co.verification='automatic_reference' and r.reason=''",(day,OLD_SOURCE)))
 refs={trip_ref(rid,day) for rid,day,*_ in formal}
 old,oldactive=raw(args.old_feed,refs)
 new,newactive=raw(args.new_feed,refs)
 templates={}; conflict=set(); drops=Counter()
 for rid,day,code,dep,arr,n,co in formal:
  t=trip_ref(rid,day); seq=run_stops(c,rid)
  rawold=old.get(t);rawnew=new.get(t)
  if not rawold or rawold[0] not in oldactive.get(day,set()) or rawold[1]!=code or rawold[2]!=seq:
   drops['old_feed_or_stop_identity_mismatch']+=1;continue
  if not rawnew or rawnew[1]!=code or rawnew[2]!=seq:
   drops['new_feed_changed_or_missing_schedule']+=1;continue
  if not validate_clock_run(dep,arr,n,seq):
   drops['invalid_clocks']+=1;continue
  mm=template_motion(c,rid,day,dep,arr)
  if not mm:
   drops['invalid_motion_or_intervals']+=1;continue
  if t in templates:
   v=templates[t]
   if (co,mm)!=(v[1],v[2]):conflict.add(t)
   if day!='2026-12-03':continue
  templates[t]=(rid,co,mm,seq,dep,arr,n,code,rawnew[0],digest(seq))
 for t in conflict:templates.pop(t,None)
 check(bool(templates),'no strictly matching templates')
 corridor_ids={v[1] for v in templates.values()};leg_ids={x[3] for v in templates.values() for x in v[2]}
 candidate_unchanged(c,d,'corridor','id',corridor_ids)
 candidate_unchanged(c,d,'leg','id',leg_ids)
 byday=defaultdict(Counter); reason=Counter(); output=[];src_marks=','.join('?' for _ in args.new_source)
 days=[x[0] for x in d.execute('select distinct day from run where source in ('+src_marks+')',args.new_source) if x[0] not in OLD_DAYS]
 for day in sorted(days):
  for rid,code,dep,arr,n in d.execute('select id,code,departure,arrival,stop_count from run where day=? and record=? and corridor is null and source in ('+src_marks+')',(day,'dated_plan',*args.new_source)):
   byday[day]['unbound_plan']+=1; t=trip_ref(rid,day); z=templates.get(t)
   if not z:reason['no_exact_template']+=1;continue
   template,co,mm,seq,dep0,arr0,n0,code0,service,fp=z
   if service not in newactive.get(day,set()):
    reason['not_source_calendar_active']+=1;continue
   if (code,dep,arr,n)!=(code0,dep0,arr0,n0) or not match_destination(d,rid,n,seq):
    reason['candidate_run_or_stop_mismatch']+=1;continue
   byday[day]['eligible_runs']+=1;byday[day]['motion_rows']+=len(mm)
   output.append((rid,day,template,co,len(mm),fp))
 with prefix.with_suffix('.csv').open('w',encoding='utf-8',newline='') as f:
  w=csv.writer(f);w.writerow(HEADER);w.writerows(output)
 report=dict(verification='automatic_reference (unchanged; not actual operation)',formal=str(args.formal),candidate=str(args.candidate),
  snapshot=snap,canonical_expected_sha256=sha,canonical_bytes_verified=args.verify_pack_bytes,
  old_feed_sha256=filehash(args.old_feed),new_feed_sha256=filehash(args.new_feed),old_verified_rows=len(formal),matching_templates=len(templates),template_drops=drops,
  ambiguous_template_ids=sorted(conflict),verified_unchanged_corridors=len(corridor_ids),verified_unchanged_legs=len(leg_ids),
  by_day=byday,results_count=len(output),motion_rows=sum(x[4] for x in output),unmatched_reason=reason,
  elapsed_seconds=round(time.time()-start,2))
 prefix.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print({k:v for k,v in report.items() if k not in ('by_day','ambiguous_template_ids')})
if __name__=='__main__':main()
