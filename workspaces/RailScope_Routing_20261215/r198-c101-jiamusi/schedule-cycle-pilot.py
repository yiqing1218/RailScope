"""A lossless schedule/calendar storage pilot. Does not change the production DB."""
import collections,datetime,hashlib,itertools,json,re,sqlite3,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
O=P/'schedule-cycle-pilot'
GTFS=re.compile(r'^GTFS:(\d{8}):(.+)$')
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def digest(x):return hashlib.sha256(js(x).encode()).hexdigest()
def period(day):return 'pre1228' if day<'2026-12-28' else 'post1228'
def rows(c):return c.execute("select * from run where record='dated_plan' order by id")
STOP_SQL="""select s.run,s.seq,s.station,s.code,s.arrival,s.departure,s.evidence,s.source
 from stop s join run r on r.id=s.run where r.record='dated_plan' order by s.run,s.seq"""
DDL="""
create table generation(id text primary key,value text not null) without rowid;
create table day_index(pos integer primary key,day text not null unique,period text not null);
create table timetable_template(id text primary key,calls text not null) without rowid;
create table operating_calendar(id integer primary key,period text not null,active blob not null,
  unique(period,active));
create table recurring_service(trip text not null,period text not null,
 run_attributes text not null,template text not null references timetable_template(id),
 calendar integer not null references operating_calendar(id),
 primary key(trip,period,run_attributes,template,calendar)) without rowid;
create table dated_exception(id text primary key,day text not null,
 run_attributes text not null,template text not null references timetable_template(id)) without rowid;
"""
class CalendarStore:
 def __init__(self,db):
  self.db=db
  self.days={d:i for i,d in db.execute('select pos,day from day_index')}
 def get(self,run_id,day):
  m=GTFS.fullmatch(run_id)
  if m is None or m[1]!=day.replace('-',''):
   a=self.db.execute("""select e.run_attributes,t.calls from dated_exception e join timetable_template t on t.id=e.template
                     where e.id=? and e.day=?""",(run_id,day)).fetchone()
   return (json.loads(a[0]),json.loads(a[1])) if a else None
  bit = self.days.get(day)
  if bit is None:return None
  matches=[]
  for attr,cal,schedule in self.db.execute("""select r.run_attributes,c.active,t.calls from recurring_service r
      join operating_calendar c on c.id=r.calendar join timetable_template t on t.id=r.template
      where r.trip=? and r.period=?""",(m[2],period(day))):
   if cal[bit//8] & 1<<(bit%8):matches.append((json.loads(attr),json.loads(schedule)))
  assert len(matches)<=1,(run_id,day)
  return matches[0] if matches else None
def build():
 O.mkdir(exist_ok=False)
 with closing(opened(BASE)) as old,sqlite3.connect(O/'normalized.sqlite') as new:
  new.executescript(DDL);new.execute('pragma foreign_keys=on')
  days=sorted({d for d, in old.execute("select distinct day from run where record='dated_plan'")})
  day_i={d:i for i,d in enumerate(days)};nbytes=(len(days)+7)//8
  new.executemany('insert into day_index values (?,?,?)',[(i,d,period(d)) for i,d in enumerate(days)])
  table={r[0]:r[1:] for r in rows(old)}
  templates={};groups=collections.defaultdict(int); exceptions=[]; totals=collections.Counter()
  candidates=itertools.groupby(old.execute(STOP_SQL),key=lambda x:x[0])
  covered=set()
  def add(r,S):
   detail=table[r];day=detail[0];p=period(day); attrs=js(detail[1:]); sk=digest(S)
   if sk not in templates:templates[sk]=js(S)
   else:assert templates[sk]==js(S)
   m=GTFS.fullmatch(r)
   if m and m[1]==day.replace('-',''):
    k=(m[2],p,attrs,sk);bit=1<<day_i[day]
    assert not groups[k]&bit
    groups[k]|=bit
   else:exceptions.append((r,day,attrs,sk))
   totals['dated_count']+=1;totals['stop_rows']+=len(S);totals['expanded_stop_json_bytes']+=len(templates[sk].encode())
  for r,s in candidates:
   ss=[v[1:] for v in s];add(r,ss);covered.add(r)
  for r in sorted(table.keys()-covered):add(r,[])
  new.executemany('insert into timetable_template values (?,?)',templates.items())
  flags={}
  for k,mask in groups.items():
   trip,p,attrs,h=k
   fk=(p,mask)
   if fk not in flags:
    flags[fk]=new.execute('insert into operating_calendar(period,active) values (?,?)',(p,mask.to_bytes(nbytes,'little'))).lastrowid
   new.execute('insert into recurring_service values (?,?,?,?,?)',(trip,p,attrs,h,flags[fk]))
  new.executemany('insert into dated_exception values (?,?,?,?)',exceptions)
  new.execute("insert into generation values ('map_manifest_sha',?)",(graph_sig(),))
  new.commit()
  assert not new.execute('pragma foreign_key_check').fetchone()
  store=CalendarStore(new)
  # Recover exact dated keys independently from stored calendar bits.
  roundtrip={}
  for trip,p,attrs,k,mask in new.execute("""select r.trip,r.period,r.run_attributes,r.template,c.active
      from recurring_service r join operating_calendar c on c.id=r.calendar"""):
   val=int.from_bytes(mask,'little')
   n=json.loads(attrs)
   while val:
    lsb=val&-val;idx=lsb.bit_length()-1;val^=lsb
    d=days[idx];assert period(d)==p
    key='GTFS:'+d.replace('-','')+':'+trip
    assert key not in roundtrip
    roundtrip[key]=(d,n,k)
  for r,d,attr,k in new.execute('select * from dated_exception'):
   assert r not in roundtrip
   roundtrip[r]=(d,json.loads(attr),k)
  assert roundtrip.keys()==table.keys()
  assert all(tuple([v[0],*v[1]])==table[r] for r,v in roundtrip.items())
  # Independently re-read all stop rows from the source; ensure content exact after compression.
  checked=0; saw=set()
  for r,g in itertools.groupby(old.execute(STOP_SQL),key=lambda x:x[0]):
   a=[list(x[1:]) for x in g]; k=roundtrip[r][2]
   assert a==json.loads(templates[k]);checked+=len(a);saw.add(r)
  assert checked==totals['stop_rows'] and all(json.loads(templates[roundtrip[r][2]])==[] for r in table.keys()-saw)
  for i,r in enumerate(roundtrip):
   if i%3000:continue
   d,a,k=roundtrip[r]
   assert store.get(r,d)==(a,json.loads(templates[k]))
   wrong='1999-01-01'
   assert store.get(r,wrong) is None
  dayinfo=collections.Counter(d[0] for d in roundtrip.values())
  baseline=dict(old.execute("select day,count(*) from run where record='dated_plan' group by day"))
  assert dayinfo==baseline
  out=dict(scope='national dated plans only, no geometry/motion duplicated, no production schema change',graph=graph_sig(),
    dated_instances=totals['dated_count'],verified_stop_rows=checked,exact_roundtrip=True,periods=2,
    templates=len(templates),series=len(groups),date_calendars=len(flags),single_day_or_nonstandard_exceptions=len(exceptions),
    expanded_stop_payload_bytes=totals['expanded_stop_json_bytes'],
    single_copy_stop_payload_bytes=sum(len(s.encode()) for s in templates.values()),daily_counts=sorted(baseline.items()))
 out['fixture_db_bytes']=(O/'normalized.sqlite').stat().st_size
 (O/'receipt.json').write_text(js(out)+'\n',encoding='utf8')
 print(js({k:v for k,v in out.items() if k!='daily_counts'}),flush=True)
if __name__=='__main__':build()
