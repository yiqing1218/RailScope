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
def _train_family(code):
 """No EMU/conventional crossover in the fast tier."""
 code=(code or '').upper()
 if code[:1] in ('G','D','C'):return 'emu'
 if code[:1] in ('Z','T','K','V','N','Y','S') or code[:1].isdigit():return 'ordinary'
 return code[:1]

def collect_indexed(db,target_run,day,stops,focus,clean,map_sha,native_sha,target_code,max_per_leg=8):
 """Deterministic current-map/native direct-leg index, only signed witnesses.

 At most the small signed recovery table is scanned, not dated runs x stops.
 All source coordinates are candidates; independent target native gate remains.
 """
 wanted=defaultdict(list)
 for i in focus:wanted[(stops[i][1],stops[i+1][1])].append(i)
 if not wanted or not map_sha or not native_sha or not target_code:return []
 # Read the strict current-map anchors. Old/foreign proof does not enter this tier.
 rows=db.execute("""SELECT r.id,r.code,r.day,c.parts,c.id
   FROM reference_route_recovery v JOIN run r ON r.id=v.run
   JOIN corridor c ON c.id=r.corridor
   WHERE v.strategy='signed_single_case_v2'
   AND json_extract(v.evidence,'$.map_sha256')=?
   AND json_extract(v.evidence,'$.native_verifier_sha256')=?
   AND json_extract(v.evidence,'$.reference_class')='planned_reference'
   AND r.record='dated_plan' AND r.id<>?
   AND c.verification='automatic_reference'
   AND instr(c.source,char(27169,25311))=0
   AND instr(lower(c.source),'simulation')=0
   AND instr(lower(c.id),'simulat')=0
   ORDER BY r.day=? DESC,r.day DESC,r.code,r.id""",(map_sha,native_sha,target_run,day))
 @lru_cache(None)
 def metadata(n):
  q=db.execute('select origin,destination from leg where id=?',(n,)).fetchone()
  return tuple(q) if q else None
 @lru_cache(None)
 def geometry(n):
  q=db.execute('select edges from leg where id=?',(n,)).fetchone()
  return clean(json.loads(q[0])) if q else []
 evidence=defaultdict(list)
 for key,code,date,parts,corridor in rows:
  if _train_family(code)!=_train_family(target_code):continue
  ids=json.loads(parts)
  matches=[]
  for j,n in enumerate(ids):
   pair=metadata(n)
   for i in wanted.get(pair,()):
    matches.append((i,j,n,pair))
  if not matches:continue
  calls={seq:(station,arrival,departure) for seq,station,arrival,departure in db.execute('select seq,station,arrival,departure from stop where run=?',(key,))}
  valid={}
  for i,j,n,pair in matches:
   a,b=calls.get(j),calls.get(j+1)
   if not a or not b or (a[0],b[0])!=pair:continue
   dep,arr=a[2],b[1]
   if dep is None or arr is None or arr<=dep:continue
   if not db.execute('select 1 from motion where run=? and day=? and leg=? and start=? and end=? and stationary=0 limit 1',(key,date,n,dep,arr)).fetchone():continue
   clips=geometry(n)
   if clips:valid[(i,j)]=(n,pair,clips)
  # Count contiguous exact same-direction berth chains before sorting individual paths.
  for (i,j),(n,pair,clips) in valid.items():
   left=right=0;k=i-1;s=j-1;previous=clips
   while (k,s) in valid:
    z=valid[(k,s)][2]
    if cut(z[-1],True)!=cut(previous[0],False):break
    left+=1;k-=1;s-=1;previous=z
   k=i+1;s=j+1;previous=clips
   while (k,s) in valid:
    z=valid[(k,s)][2]
    if cut(previous[-1],True)!=cut(z[0],False):break
    right+=1;k+=1;s+=1;previous=z
   chain=1+left+right
   ref=dict(donor_run=key,donor_code=code,donor_day=date,legs=[n],matched_stop_ids=list(pair),extra_donor_stops_not_added=[],current_signed=True,donor_corridor=corridor,contiguous_exact_cut_legs=chain,map_sha256=map_sha,native_verifier_sha256=native_sha)
   rank=(-chain,code[:1]!=target_code[:1],date!=day,-int(date.replace('-','')),code,key,n)
   evidence[i].append((rank,clips,ref))
 out=[]
 for i,pool in sorted(evidence.items()):
  seen=set()
  for _,clips,ref in sorted(pool,key=lambda z:z[0]):
   sig=tuple((e,bool(d),float(x),float(y)) for e,d,x,y in clips)
   if sig in seen:continue
   seen.add(sig);out.append(dict(index=i,clips=clips,reference=ref))
   if len(seen)>=max_per_leg:break
 return out

def choose_preflight_blocks(options,focus):
 """Choose only current-signed exact-cut continuous blocks with fixed seed
 boundary cuts. Empty or conflicting boundaries deliberately force legacy
 search; candidate paths never imply a passed leg until independent native.
 """
 pool={i:[q for q in options[i] if q.get('source')=='automatic_verified_similar_route' and (q.get('reference') or {}).get('current_signed') and q.get('clips')] for i in focus}
 eligible=sorted(i for i,v in pool.items() if v)
 if not eligible:return {}
 groups=[]
 for i in eligible:
  if not groups or i!=groups[-1][-1]+1:groups.append([i])
  else:groups[-1].append(i)
 chosen={}
 n=len(options)
 def seed(i):
  return next((q['clips'] for q in options[i] if q.get('source')=='seed' and q.get('clips')),[])
 def exact(l,r):
  return bool(l and r) and cut(l[-1],True)==cut(r[0],False)
 for g in groups:
  # Try longest bounded exact chain first; if a conflicting berth breaks it,
  # try shorter runs without changing the prescribed outer seed cuts.
  for size in range(len(g),0,-1):
   for a in g[:len(g)-size+1]:
    b=a+size-1
    if any(k in chosen for k in range(a,b+1)):continue
    left=chosen.get(a-1,{}).get('clips') or (seed(a-1) if a>0 else [])
    right=chosen.get(b+1,{}).get('clips') or (seed(b+1) if b+1<n else [])
    if (a>0 and not left) or (b+1<n and not right):continue
    states=[(q,[q]) for q in pool[a] if a==0 or exact(left,q['clips'])]
    for i in range(a+1,b+1):
     nxt=[]
     for q in pool[i]:
      # First candidate follows deterministic indexed ranking.
      chain=next((c for prev,c in states if exact(prev['clips'],q['clips'])),None)
      if chain:nxt.append((q,chain+[q]))
     states=nxt
     if not states:break
    chain=next((ch for q,ch in states if b+1==n or exact(q['clips'],right)),None)
    if chain:chosen.update({i:q for i,q in zip(range(a,b+1),chain)})
 return chosen

def native_reuse_locks(trial,verdict):
 """Lock a complete preflight block only after actual target native proof
 confirms every leg and the two adjacent booked station seams."""
 legs={r['index']:r.get('strict') is True for r in verdict['legs']}
 joins={r['stop_seq']:r.get('same_port_and_supported') is True for r in verdict['joins']}
 out=set();groups=[]
 for i in sorted(trial):
  if not groups or i!=groups[-1][-1]+1:groups.append([i])
  else:groups[-1].append(i)
 for g in groups:
  if all(legs.get(i,False) for i in g) and all(joins.get(k,False) for k in range(g[0],g[-1]+2) if 0<k<len(legs)):out.update(g)
 return out

def whole_native_verified(verdict,n):
 return (n>0 and verdict.get('strict_track_and_clock_chain') is True and verdict.get('station_seams_compatible') is True
  and len(verdict.get('legs',[]))==n and len(verdict.get('joins',[]))==n-1
  and {r.get('index') for r in verdict['legs'] if r.get('strict') is True}==set(range(n))
  and {r.get('stop_seq') for r in verdict['joins'] if r.get('same_port_and_supported') is True}==set(range(1,n)))


def same_run_proof_eligible(before,after,verdict,n):
 required={'proposal_sha','map_sha','map_stat','native_sha','clock_signature','run','day'}
 return (isinstance(before,dict) and isinstance(after,dict) and required<=before.keys()
  and all(before[k] for k in required) and before==after
  and whole_native_verified(verdict,n))
