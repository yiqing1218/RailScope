"""Archived routes are reusable hints, never substitutes for target verification."""
from collections import defaultdict
from functools import lru_cache
import json

def cut(clip,arrival):
 return (clip[0],bool(clip[1]),float(clip[3 if arrival else 2]))

def through(parts):
 if not parts or any(not p for p in parts):return []
 for x,y in zip(parts,parts[1:]):
  if cut(x[-1],True)!=cut(y[0],False):return []
 return [clip for p in parts for clip in p]

def collect(db, target_run, day, stops, focus, clean, max_per_leg=8, scan=80):
 """Use indexed operating dates and stop IDs; always keep native release gate."""
 wanted=defaultdict(list)
 for i in focus:wanted[(stops[i][1],stops[i+1][1])].append(i)
 if not wanted:return []
 station_ids=sorted({k for pair in wanted for k in pair})
 args=','.join('?' for _ in station_ids)
 booked={s[1] for s in stops}
 evidence=[];seen=defaultdict(set);count=defaultdict(int)
 # Constrain run by its indexed date before walking the stops. Do not scan
 # free-floating leg geometry or accept any simulated/uncertified corridor.
 rows=db.execute(f"""SELECT r.id,r.code,r.day,c.parts,s.seq,s.station
   FROM run r INDEXED BY run_search
   CROSS JOIN corridor c ON c.id=r.corridor
   CROSS JOIN stop s ON s.run=r.id
   WHERE r.day BETWEEN date(?,'-7 days') AND ?
   AND r.record='dated_plan' AND r.id<>? AND c.verification='automatic_reference'
   AND instr(c.source,char(27169,25311))=0 AND instr(lower(c.source),'simulation')=0
   AND s.station IN ({args})
   ORDER BY r.day DESC,r.code,r.id,s.seq""",(day,day,target_run,*station_ids)).fetchall()
 @lru_cache(None)
 def leg(n):
  q=db.execute('select origin,destination,edges from leg where id=?',(n,)).fetchone()
  return (q[0],q[1],json.loads(q[2])) if q else None
 @lru_cache(None)
 def run_stops(key):
  return dict((s,(x,a,d)) for s,x,a,d in db.execute('select seq,station,arrival,departure from stop where run=?',(key,)))
 @lru_cache(None)
 def supported_motion(key,date,seq,identity):
  m=run_stops(key);left,right=m.get(seq),m.get(seq+1)
  if not left or not right:return False
  depart,arrive=left[2],right[1]
  return depart is not None and arrive is not None and arrive>depart and db.execute(
   'select 1 from motion where run=? and day=? and leg=? and start=? and end=? and stationary=0 limit 1',
   (key,date,identity,depart,arrive)).fetchone() is not None
 matches=defaultdict(list)
 for key,code,date,parts,seq,s in rows:matches[key].append((seq,s,code,date,parts))
 shortlisted=defaultdict(list)
 for key, ss in matches.items():
  for j,(l,a,code,date,parts) in enumerate(ss):
   for r,b,*_ in ss[j+1:j+5]:
    if r-l>4:break
    for i in wanted.get((a,b),()):
     shortlisted[i].append((date!=day,r-l,date,key,l,r,code,parts))
 for i, pool in sorted(shortlisted.items()):
  for _,_,date,key,l,r,code,chunks in sorted(pool,key=lambda q:(q[0],q[1],-int(q[2].replace('-','')),q[6],q[4]))[:scan]:
   parts=json.loads(chunks)
   calls=run_stops(key)
   if len(parts)<r or any(j not in calls for j in range(l,r+1)):continue
   stations=[calls[j][0] for j in range(l,r+1)]
   if stations[0]!=stops[i][1] or stations[-1]!=stops[i+1][1] or len(set(stations))!=len(stations) or any(s in booked for s in stations[1:-1]):continue
   used=[];ids=parts[l:r]
   for j,n in enumerate(ids,l):
    q=leg(n)
    if not q or (q[0],q[1])!=(calls[j][0],calls[j+1][0]) or not supported_motion(key,date,j,n):break
    used.append(q[2])
   if len(used)!=r-l:continue
   clips=clean(through(used))
   if not clips:continue
   sig=tuple((e,bool(d),float(x),float(y)) for e,d,x,y in clips)
   if sig in seen[i]:continue
   seen[i].add(sig);count[i]+=1
   evidence.append(dict(index=i,clips=clips,reference=dict(donor_run=key,donor_code=code,donor_day=date,
    legs=ids,matched_stop_ids=[stations[0],stations[-1]],extra_donor_stops_not_added=stations[1:-1])))
   if count[i]>=max_per_leg:break
 return evidence
