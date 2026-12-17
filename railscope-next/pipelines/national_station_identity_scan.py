import sqlite3,json,csv,math,collections,unicodedata,hashlib,sys
from pathlib import Path
import argparse
from datetime import date
ap=argparse.ArgumentParser(description='Read-only national station identity coverage scan')
ap.add_argument('--root',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--day',required=True)
args=ap.parse_args()
P=args.root.resolve()/'data/processed/railscope-next'
R=P/'research/research.sqlite';G=P/'packs/china-osm-202609-v3/canonical.sqlite'
o=args.out.resolve();o.mkdir(exist_ok=True,parents=True)
def ro(a): return sqlite3.connect(a.as_uri()+'?mode=ro',uri=True)
def dist(x,y,a,b):return math.hypot((x-a)*math.cos(math.radians((y+b)/2)),y-b)*111195
def norm(s):return ''.join(z for z in unicodedata.normalize('NFKC',s or '').casefold() if z.isalnum()).removesuffix('\u7ad9')
r=ro(R);g=ro(G);r.execute('begin')
day=date.fromisoformat(args.day).isoformat()
counts=r.execute('select count(*),count(corridor) from run where day=? and record=?',(day,'dated_plan')).fetchone()
runs=dict(r.execute('select id,code from run where day=? and record=? and corridor is null',(day,'dated_plan')))
assert len(runs)==counts[0]-counts[1]
calls=list(r.execute('select s.run,s.seq,s.station from run x join stop s on s.run=x.id where x.day=? and x.record=? and x.corridor is null order by s.run,s.seq',(day,'dated_plan')))
S={x[0]:x[1:] for x in r.execute('select id,name,rail_id,x,y,match from station')}
actual={s for _,_,s in calls}
E={};generic=collections.defaultdict(set);names=collections.defaultdict(set);codes=collections.defaultdict(set)
for eid,name,kind,cl,ref,tags,mx,xx,my,xy in g.execute('select e.id,e.name,e.kind,e.class,e.source_ref,o.tags,g.min_x,g.max_x,g.min_y,g.max_y from entity e left join source_object o on o.ref=e.source_ref left join geometry g on g.entity_id=e.id where e.kind=?',('station',)):
 try:t=json.loads(tags or '{}')
 except ValueError:t={}
 E[eid]=(name,cl,ref,(mx,xx,my,xy),t)
 if cl!='rail_station':continue
 for n in [name,t.get('name:zh'),t.get('alt_name'),t.get('name:zh-Hans'),t.get('name:zh-Hant'),t.get('official_name')]:
  for k in str(n or '').split(';'):
   if (v:=norm(k)):names[v].add(eid)
 n=t.get('ref')
 if n and len(str(n))==3 and str(n).isascii() and str(n).isalpha():generic[str(n).upper()].add(eid)
 for n in (t.get('ref:CR'),t.get('ref:cr'),t.get('ref:telecode'),t.get('railway:station_code'),t.get('railway:telecode')):
  if n and len(str(n))==3 and str(n).isascii() and str(n).isalpha():codes[str(n).upper()].add(eid)
for k in {S[s][1] for s in actual if s in S and S[s][1]}-E.keys():
 e=g.execute('select id,name,kind,class,source_ref from entity where id=?',(k,)).fetchone()
 if e:E[k]=(e[1],e[3],e[4],(None,)*4,{'_kind':e[2]})
shared=collections.defaultdict(list)
for st,(n,k,*_) in S.items():
 if k:shared[k].append(st)
def info(eid,x,y):
 n,cl,ref,bb,t=E[eid]
 a,b,c,d=bb
 gap=None if None in (a,b,c,d,x,y) else dist(x,y,min(max(x,a),b),min(max(y,c),d))
 return dict(entity=eid,reference=ref,name=n,kind=cl,gap_m=None if gap is None else round(gap,1),station_telecode_evidence={k:t[k] for k in ('ref','ref:CR','ref:cr','ref:telecode','railway:station_code','railway:telecode') if k in t},tags={k:t[k] for k in ('railway','name:zh','operator','network','train','disused','proposed','usage') if k in t})
find={}; discarded=[]
for st in sorted(actual):
 s=S.get(st)
 if not s:find[st]=dict(station=st,name='',rail_id=None,flags=['absent_station_row'],candidates=[]);continue
 name,k,x,y,how=s; key=st.rsplit(':',1)[-1]; possible=set(names[norm(name)])|set(codes[key])
 for eid in sorted(generic[key]-possible):
  xinfo=info(eid,x,y)
  discarded.append(dict(station=st,candidate=xinfo,reason='OSM generic ref not a namespace-verified station telecode'))
 if key!=st and key in S and norm(S[key][0])==norm(name) and S[key][1] in E: possible.add(S[key][1])
 alt=[info(e,x,y) for e in possible]
 alt.sort(key=lambda v:(v['entity'] not in codes[key], v['gap_m'] if v['gap_m'] is not None else 9999999,v['name'],v['reference']))
 z=info(k,x,y) if k in E else None
 flags=[]
 if None in (x,y):flags.append('station_coordinate_absent')
 elif not(-180<=x<=180 and -90<=y<=90):flags.append('station_coordinate_invalid')
 if not k:flags.append('no_canonical_binding')
 elif not z:flags.append('canonical_entity_not_found')
 else:
  if z['kind']!='rail_station':flags.append('binding_not_national_rail_station')
  if z['gap_m'] is None:flags.append('canonical_geometry_absent')
  elif z['gap_m']>2000:flags.append('coordinate_geometry_diverges_over_2km')
  if norm(name)!=norm(z['name']) and k not in possible:flags.append('binding_name_alias_requires_evidence')
  if codes[key] and k not in codes[key]:flags.append('binding_conflicts_with_telecode_candidate')
  if any(norm(S[t][0])!=norm(name) for t in shared[k] if t!=st):flags.append('shared_entity_distinct_station_names')
 if not flags:continue
 find[st]=dict(station=st,name=name,rail_id=k,x=x,y=y,match=how,flags=flags,canonical=z,entity_alias_codes=shared[k] if k else [],candidates=alt)
by=collections.defaultdict(set); affected=collections.defaultdict(list)
for u,i,s in calls:
 if s in find:
  for f in find[s]['flags']:by[f].add(u)
  affected[s].append([u,runs[u],i])
assert len(actual) and len(calls) and set(u for u,_,_ in calls)==runs.keys()
summary=dict(snapshot=day,formal_count=counts[1],denominator=counts[0],screened_runs=len(runs),screened_calls=len(calls),distinct_stations=len(actual),flagged_stations=len(find),flagged_runs=len({u for rr in affected.values() for u,_,_ in rr}),flag_station_counts=collections.Counter(f for d in find.values() for f in d['flags']),flag_run_counts={k:len(v) for k,v in by.items()},generic_ref_collisions_rejected=len(discarded),sample_hash=hashlib.sha256(json.dumps(calls,separators=(',',':')).encode()).hexdigest(),scope='station identity and geometry triage; no inferred identities applied; no routes published')
detail=[dict(find[s],affected_calls=len(affected[s]),affected_runs=len({r[0] for r in affected[s]}),calls=affected[s]) for s in find]
detail.sort(key=lambda q:(-q['affected_runs'],q['station']))
(o/'station-identity-v2-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
(o/'station-identity-v2-evidence.json').write_text(json.dumps(detail,ensure_ascii=False,indent=2),encoding='utf8')
with (o/'station-identity-v2-coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
 t=csv.writer(f);t.writerow(['run_id','code','call_count','flagged_station_ids'])
 callsby=collections.defaultdict(list)
 for u,_,s in calls:callsby[u].append(s)
 for u in sorted(runs):t.writerow([u,runs[u],len(callsby[u]),';'.join(dict.fromkeys(s for s in callsby[u] if s in find))])
(o/'generic-ref-collisions.json').write_text(json.dumps(discarded,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(summary,ensure_ascii=False))
print([(a['station'],a['name'],a['affected_runs'],a['flags'],len(a['candidates'])) for a in detail][:30])
