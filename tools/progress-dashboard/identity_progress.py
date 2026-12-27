from pathlib import Path
import csv,json,collections,html
def identity_progress(root,c,codes):
 folder=root/'铁路每日情报'/'2026-12-25'/'车次改号对照';f=folder/'train_identity_aliases_20261225.json'
 if not f.exists():return {}
 aliases=json.loads(f.read_text('utf8'))
 pairs=[a for a in aliases if a['old_code'] in codes and a['new_code'] in codes]
 old={a['old_code']:a for a in pairs};new={a['new_code']:a for a in pairs}
 assert len(old)==len(new)==len(pairs) and not (old.keys()&new.keys())
 involved=set(old)|set(new);raw_d=sum(codes[k][0] for k in involved);raw_m=sum(codes[k][1] for k in involved)
 other={k:v for k,v in codes.items() if k not in involved}
 stats={k:[v[0],v[1]] for k,v in other.items()}
 # Aliased dates are counted once on each service identity. In the rare overlap,
 # prefer the number effective on the actual date; never count coverage from a
 # different timetable as coverage of a new unbound run.
 dated={};overlap=0;selected_from_other=0
 qmarks=','.join('?' for _ in involved)
 sql=f"""select r.code,r.day,count(*),sum(case when (r.corridor is null or cr.verification='simulation_reference') and a.run is null then 1 else 0 end) from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.record='dated_plan' and r.code in ({qmarks}) group by r.code,r.day"""
 raw_rows=raw_missing=0
 for code,day,n,m in c.execute(sql,tuple(sorted(involved))):
  raw_rows+=n;raw_missing+=m
  if code in old:
   a=old[code]
   if a['split_old_code_after_cutover'] and day>=a['effective_from']:
    ident=code+'@'+a['effective_from'];priority=2
   else:
    ident=a['new_code'];priority=2 if day<a['effective_from'] else 1
  else:
   a=new[code];ident=code;priority=2 if day>=a['effective_from'] else 1
  key=(ident,day);z=dated.get(key);covered=(m==0)
  if z:
   overlap+=1
   if priority>z[0]:dated[key]=(priority,covered)
   elif priority==z[0]:dated[key]=(priority,z[1] and covered)
  else:dated[key]=(priority,covered)
 assert (raw_rows,raw_missing)==(raw_d,raw_m)
 for (i,d),(priority,ok) in dated.items():
  z=stats.setdefault(i,[0,0]);z[0]+=1;z[1]+=not ok
 total=len(stats);full=sum(m==0 for n,m in stats.values());part=sum(0<m<n for n,m in stats.values());none=sum(m==n for n,m in stats.values());days=sum(n for n,m in stats.values());missing=sum(m for n,m in stats.values());pm=sum(m for n,m in stats.values() if 0<m<n)
 result=dict(total=total,full=full,partial=part,none=none,dated=days,covered=days-missing,missing=missing,partial_missing=pm,pairs=len(pairs),new_uncovered_aliases=sum(a['source_group']=='6788未覆盖号复核' for a in pairs),prior_reuse_aliases=sum(a['source_group']=='已复用径路的精确匹配' for a in pairs),raw_codes=len(codes),raw_dates=sum(n for n,m in codes.values()),raw_covered=sum(n-m for n,m in codes.values()),raw_none=sum(n==m for n,m in codes.values()),raw_full=sum(m==0 for n,m in codes.values()),raw_partial=sum(0<m<n for n,m in codes.values()),old_code_reassigned_instances=sum('@' in k for k in stats),same_identity_date_overlap=overlap,identity_reduction=len(codes)-total)
 assert full+part+none==total and days==result['raw_dates']-overlap and result['raw_codes']-result['pairs']+result['old_code_reassigned_instances']==total
 return result
