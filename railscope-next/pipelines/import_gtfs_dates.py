from pathlib import Path
import argparse,csv,io,zipfile,collections,datetime as dt,hashlib,sqlite3,json,os,math,time,shutil
from timetable_clock_corrections import corrected_arrival_index
def file_hash(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def clock(s):
 if not s:return None
 h,m,x=map(int,s.split(':')); assert h>=0 and 0<=m<60 and 0<=x<60
 return h*3600+m*60+x
def install(base,feed,out,manifest):
 assert all(not p.exists() for p in (out,manifest))
 build=out.with_suffix('.building.sqlite');assert not build.exists() and feed.is_file() and base.resolve()!=out.resolve()
 out.parent.mkdir(parents=True,exist_ok=True)
 z=zipfile.ZipFile(feed)
 assert not any(n.rsplit('/',1)[-1]=='calendar.txt' for n in z.namelist())
 def rows(name):
  with z.open(name+'.txt') as rf,io.TextIOWrapper(rf,encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
 fi=list(rows('feed_info'));assert len(fi)==1
 version=fi[0]['feed_version'];assert version=='20261215'
 hashfeed=file_hash(feed)
 sid0='plan:GTFS-PASSENGER:20261215:pre1228';sid1='plan:GTFS-PASSENGER:20261215:post1228-partial'
 url='https://github.com/wensimehrp/chinese-railway-gtfs/releases/tag/gtfs-20261215-092506'
 bound='2026-12-28'
 dates=collections.defaultdict(set)
 for a in rows('calendar_dates'):
  assert a['exception_type']=='1',a
  day=dt.datetime.strptime(a['date'],'%Y%m%d').date().isoformat()
  assert a['service_id'] not in dates[day],a
  dates[day].add(a['service_id'])
 assert len(dates)==97 and min(dates)=='2026-11-30' and max(dates)=='2027-03-06'
 tripsets=collections.defaultdict(list);keys=set()
 for a in rows('trips'):
  t=a['trip_id']; assert t not in keys,t
  keys.add(t);tripsets[a['service_id']].append((t,a['trip_short_name'] or a['route_id']))
 stops=collections.defaultdict(list)
 for r in rows('stop_times'):
  assert r['trip_id'] in keys,r
  stops[r['trip_id']].append((int(r['stop_sequence']),r['stop_id'],clock(r['arrival_time']),clock(r['departure_time'])))
 feed_stations={}
 for r in rows('stops'):
  code=r['stop_id'];name=r['stop_name'].strip()
  assert code and name and code not in feed_stations,r
  x,y=float(r['stop_lon']),float(r['stop_lat']); assert math.isfinite(x) and math.isfinite(y)
  feed_stations[code]=(name,x,y)
 templates={}; time_conflicts=set()
 for t,rec in stops.items():
  rec.sort()
  assert len(rec)>=2 and len({q[0] for q in rec})==len(rec) and all(q[1] in feed_stations for q in rec),t
  correction=corrected_arrival_index(t,[x[1:] for x in rec])
  if correction:
   j,at=correction;seq,st,_,dep=rec[j];rec[j]=(seq,st,at,dep)
  known=[v for _,_,a,b in rec for v in (a,b) if v is not None]
  if known!=sorted(known) or len(known)!=2*len(rec):time_conflicts.add(t)
  templates[t]=(feed_stations[rec[0][1]][0],feed_stations[rec[-1][1]][0],known[0] if known else None,known[-1] if known else None,rec)
 assert set(templates)==keys, len(keys)-len(templates)
 print('feed preflight',len(dates),len(templates),len(feed_stations),flush=True)
 src=sqlite3.connect(base.resolve().as_uri()+'?mode=ro',uri=True)
 dst=sqlite3.connect(build)
 src.backup(dst)
 dst.execute('pragma journal_mode=off');dst.execute('pragma synchronous=off');dst.execute('pragma foreign_keys=ON')
 archived={d:(n,c) for d,n,c in dst.execute('select day,count(*),count(corridor) from run group by day')}
 print('copied archive',archived,flush=True)
 n0=dst.execute('select count(*) from stop').fetchone()[0]; oldmotion=dst.execute('select count(*) from motion').fetchone()[0]
 destination={}
 known_stations={k:n for k,n in dst.execute('select id,name from station')}
 for s,(n,x,y) in feed_stations.items():
  if known_stations.get(s)==n:
   destination[s]=s
  else:
   k=f'gtfs:{version}:{s}'
   assert k not in known_stations
   destination[s]=k
   dst.execute('insert into station values(?,?,?,?,?,?)',(k,n,None,x,y,'gtfs_new_feed_position_not_bound'))
 new_station_count=len(set(destination.values())-set(known_stations))
 dst.executemany('insert into source values(?,?,?,?)',[(sid0,'中国铁路 GTFS 2026-12-15 · 计划数据',url,version),(sid1,'中国铁路 GTFS 2026-12-15 · 12-28 后换图期部分计划',url,version+' partial >= '+bound)])
 schedule={}
 cats={'G':'高速动车(G)','D':'动车(D)','C':'城际动车(C)','Z':'直达特快(Z)','T':'特快(T)','K':'快速(K)','S':'市郊(S)'}
 for day,sv in sorted(dates.items()):
  active=[item for s in sorted(sv) for item in tripsets[s]]
  if day in archived:
   schedule[day]={'status':'archived_unchanged','feed_runs':len(active),'retained_runs':archived[day][0],'retained_corridors':archived[day][1]}
   continue
  partial=day>=bound;si=sid1 if partial else sid0; rs=[]; ss=[]
  for t,c in active:
   a,b,d,e,rect=templates[t]; rid='GTFS:'+day.replace('-','')+':'+t
   rs.append((rid,day,c,'',cats.get(c[:1],'其他'), 'dated_plan',a,b,d,e,si,None,'missing_or_conflicting_times' if t in time_conflicts else 'incomplete_topology',len(rect)))
   ss.extend((rid,j,destination[x],c,at,dp,'published_calling_stop_not_passage',si) for j,(_,x,at,dp) in enumerate(rect))
  dst.executemany('insert into run values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',rs)
  dst.executemany('insert into stop values(?,?,?,?,?,?,?,?)',ss)
  schedule[day]={'status':'partial_plan' if partial else 'planned_snapshot','feed_runs':len(rs),'new_stops':len(ss)}
  if len(schedule)%10==0: print('materialized through',day,len(rs),flush=True)
 dst.commit()
 stats=dst.execute('select day,count(*),count(corridor) from run group by day').fetchall()
 assert set(d for d,*_ in stats)==set(archived)|set(dates)
 newruns=newstops=0
 for day,n,c in stats:
  if day in archived:assert (n,c)==archived[day]
  else:
   a=schedule[day];assert (n,c)==(a['feed_runs'],0)
   newruns+=n;newstops+=a['new_stops']
 assert (n0+newstops,oldmotion)==(dst.execute('select count(*) from stop').fetchone()[0],dst.execute('select count(*) from motion').fetchone()[0])
 assert not dst.execute('pragma foreign_key_check').fetchone()
 assert dst.execute('pragma quick_check').fetchone()==('ok',)
 dst.close();src.close()
 for attempt in range(5):
  try:
   os.replace(build,out);break
  except PermissionError:
   time.sleep(attempt+1)
 else:
  partial=out.with_suffix('.copying.sqlite');assert not partial.exists()
  shutil.copy2(build,partial)
  assert file_hash(build)==file_hash(partial)
  os.replace(partial,out)
 result=dict(source_archive=feed.name,source_sha256=hashfeed,source_release=url,coverage_range=[min(dates),max(dates)],feed_service_days=len(dates),archive_days=len(archived),new_days=len(dates.keys()-archived.keys()),new_stations=new_station_count,timing_conflict_templates=len(time_conflicts),new_runs=newruns,new_stop_records=newstops,partial_from=bound,count_is_not_exhaustive_on_or_after=bound,base_size=base.stat().st_size,dates=schedule)
 manifest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 print('verified',result['new_days'],newruns,newstops,new_station_count,flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('base','feed','out','manifest'):p.add_argument(k,type=Path)
 a=p.parse_args();install(a.base,a.feed,a.out,a.manifest)
