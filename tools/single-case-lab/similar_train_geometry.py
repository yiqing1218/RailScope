"""Read-only similar-train geometry discovery and exact target-time verification.

Use a different formally accepted service only as a geometry donor. Never reuse
its time, write its corridor binding, or claim an actual dispatch track.
The formal publisher still independently checks all dates and macro evidence.
"""
from pathlib import Path
import argparse,collections,hashlib,json,sqlite3,subprocess,sys,ctypes
from discover_exact_date_reuse import D,ro,load_calls,hash_,clock_ok,period,strong
from single_case_workbench import CANONICAL,NATIVE
from publish_verified_case import conn,track_effectivity_errors,valid_proof
from active_formal_map import resolve_map, ROOT as RAIL_ROOT

def dump(path,x):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,separators=(',',':'))
def accepted(c):c.execute('attach database ? as L',((D.parent/'legacy-reference.sqlite').as_uri()+'?mode=ro',))
def missing(c,code):
    return c.execute("select r.id,r.day from run r left join L.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.code=? and r.record='dated_plan' and r.corridor is null and a.run is null order by r.day",(code,)).fetchall()
def is_simulated(c,r):
    return c.execute("select 1 from reference_route_recovery where run=? and (lower(strategy) like '%simulat%' or lower(strategy) like '%counterfactual%' or lower(strategy) like '%isolated%' or json_extract(evidence,'$.model') in ('simulation_reference','simulation'))",(r,)).fetchone() is not None
def geometry(c,co,expected=None):
    row=c.execute('select parts,verification,source from corridor where id=?',(co,)).fetchone()
    if not row or not strong(row[1],row[2]):return None
    rr=[];seq=[]
    for lid in json.loads(row[0]):
        x=c.execute('select origin,destination,edges from leg where id=?',(lid,)).fetchone()
        if not x or (seq and seq[-1]!=x[0]):return None
        if not seq:seq.append(x[0])
        seq.append(x[1]);rr.append([z for z in json.loads(x[2]) if abs(z[2]-z[3])>1e-8])
    if not rr or any(not l for l in rr) or (expected is not None and seq!=list(expected)):return None
    return seq,rr
def active():
    m=resolve_map(verify=True);assert m['canonical']==CANONICAL
    n=NATIVE.with_name('single_case_verify_mainline.exe')
    return m,n,hashlib.sha256(n.read_bytes()).hexdigest()
def discover(codes,exclude,alternatives):
    m,n,ns=active();known=collections.defaultdict(set)
    if exclude:
        for f in exclude.glob('*/proposal.json'):
            if not ((f.parent/'verdict.json').exists() or (f.parent/'held.json').exists()):continue
            try:q=json.loads(f.read_bytes());known[q['run'].split(':')[-1]].add(hash_([l['clips'] for l in q['legs']]))
            except (OSError,ValueError,KeyError,TypeError):continue
    result=[];summary=collections.Counter()
    with ro() as c:
        accepted(c);leg_st={i:(o,z) for i,o,z in c.execute('select id,origin,destination from leg')}
        current={co for co, in c.execute("select distinct r.corridor from reference_route_recovery v join run r on r.id=v.run where v.strategy='signed_single_case_v2' and json_extract(v.evidence,'$.map_sha256')=?",(m['sha256'],))}
        byseq=collections.defaultdict(list)
        for co,parts,ver,src in c.execute('select id,parts,verification,source from corridor'):
            if not strong(ver,src):continue
            try:lids=json.loads(parts);pairs=[leg_st[i] for i in lids]
            except (TypeError,ValueError,KeyError):continue
            if not pairs or any(a[1]!=b[0] for a,b in zip(pairs,pairs[1:])):continue
            byseq[tuple([pairs[0][0]]+[b for a,b in pairs])].append((co,co in current))
        for code in sorted(codes):
            groups=collections.defaultdict(list);seqs={}
            for r,day in missing(c,code):
                if c.execute('select 1 from reference_route_recovery where run=?',(r,)).fetchone():continue
                sc=load_calls(c,r)
                if not clock_ok(sc):summary['invalid_clock']+=1;continue
                k=(r.split(':')[-1],period(day),hash_(sc));groups[k].append([r,day]);seqs[k]=tuple(x[1] for x in sc)
            for k,pending in groups.items():
                gt,epoch,sig=k;seq=seqs[k];pool=[]
                for co,cur in sorted(byseq.get(seq,[]),key=lambda z:(not z[1],z[0])):
                    source=c.execute("select id,day,code from run where corridor=? and record='dated_plan' and code<>? order by day limit 1",(co,code)).fetchone()
                    if not source or is_simulated(c,source[0]):continue
                    geom=geometry(c,co,seq)
                    if geom is None:continue
                    _,rr=geom;rh=hash_(rr)
                    if rh in known[gt] or rh in {a['geometry_sha'] for a in pool}:continue
                    pool.append(dict(code=code,target=pending[0],pending=pending,target_clock_signature=sig,source=source[0],source_day=source[1],source_code=source[2],source_corridor=co,verified_source_current=cur,legs=len(rr),geometry_sha=rh))
                    if len(pool)>=alternatives:break
                result.extend(pool)
    result.sort(key=lambda a:(-len(a['pending']),not a['verified_source_current'],a['legs'],a['code']))
    return dict(map_sha=m['sha256'],map_data_version=m['map_data_version'],native_sha=ns,summary=dict(candidate_count=len(result),target_groups=len({tuple(x['target']) for x in result}),**summary),candidates=result)
def validate(c,p):
    t,td=p['target'];s,sd,co=p['source'],p['source_day'],p['source_corridor']
    assert c.execute("select code,day,corridor from run where id=? and record='dated_plan'",(s,)).fetchone()==(p['source_code'],sd,co) and p['source_code']!=p['code'] and not is_simulated(c,s),'donor identity changed or is not independent formal reference'
    rows=[(r,day) for r,day in missing(c,p['code']) if r.split(':')[-1]==t.split(':')[-1] and period(day)==period(td) and hash_(load_calls(c,r))==p['target_clock_signature']]
    assert [list(z) for z in rows]==p['pending'] and (t,td) in rows,'exact actual missing dates changed'
    calls=load_calls(c,t);assert clock_ok(calls),'target clock'
    result=geometry(c,co,[x[1] for x in calls]);assert result,'target station order differs'
    _,rr=result;assert len(rr)==p['legs']==len(calls)-1 and hash_(rr)==p['geometry_sha'],'physical donor geometry changed'
    return rows,rr
def verify(plan,out,limit):
    m,n,ns=active();assert plan['map_sha']==m['sha256'] and plan['native_sha']==ns,'stale map/native source'
    results=[];count=0
    pin=RAIL_ROOT/'RailScope-Formal-Release.json';pin_sha=hashlib.sha256(pin.read_bytes()).hexdigest();gstat=CANONICAL.stat()
    def unchanged():
        z=CANONICAL.stat();assert (z.st_size,z.st_mtime_ns)==(gstat.st_size,gstat.st_mtime_ns) and hashlib.sha256(pin.read_bytes()).hexdigest()==pin_sha and hashlib.sha256(n.read_bytes()).hexdigest()==ns,'formal map or native changed during verification'
    for p in plan['candidates']:
        unchanged()
        if count>=limit:break
        t,td=p['target'];prefix=t.replace(':','_');b=out/(prefix+'-'+p['geometry_sha'][:10])
        if b.exists() or any((x/'ready-for-macro-review.json').exists() for x in out.glob(prefix+'-*')):continue
        class Mem(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(s,ctypes.c_ulonglong) for s in ('total','free','page','freepage','virtual','freevirtual','extended')]
        if sys.platform=='win32':
            ms=Mem();ms.length=ctypes.sizeof(ms);assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            if ms.free<2*1024**3:break
        with ro() as c:
            accepted(c)
            try:rows,rr=validate(c,p)
            except AssertionError as e:results.append(dict(code=p['code'],status='stale_or_invalid',reason=str(e)));continue
        b.mkdir(parents=True,exist_ok=False);q=dict(run=t,day=td,legs=[dict(clips=x) for x in rr]);f=b/'proposal.json';dump(f,q);dump(b/'similar-source.json',p)
        with conn(CANONICAL) as g:issues=track_effectivity_errors(g,rr,[day for _,day in rows])
        if issues:dump(b/'held.json',dict(reason='track_effectivity',issues=issues));count+=1;continue
        v=json.loads(subprocess.check_output([str(n),str(CANONICAL),str(D),str(f)],encoding='utf8',timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
        unchanged();dump(b/'verdict.json',v);good=valid_proof(v,t,td,len(rr));results.append(dict(code=p['code'],status='native_passed' if good else 'native_rejected',target=t));count+=1
        if good:dump(b/'ready-for-macro-review.json',dict(**p,run=t,day=td,native_full=True,map=m['map_data_version'],map_sha=m['sha256'],native_sha=ns,requires_macro_review=True))
        print(p['code'],len(rows),'native',good,flush=True)
    return results
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);sub=a.add_subparsers(dest='op',required=True)
    x=sub.add_parser('discover');x.add_argument('--codes',nargs='+');x.add_argument('--codes-json',type=Path);x.add_argument('--exclude-reviewed',type=Path);x.add_argument('--alternatives',type=int,default=2);x.add_argument('--out',type=Path,required=True)
    x=sub.add_parser('verify');x.add_argument('--plan',type=Path,required=True);x.add_argument('--out',type=Path,required=True);x.add_argument('--limit',type=int,default=1)
    a=a.parse_args()
    if a.op=='discover':
        codes=set(a.codes or [])
        if a.codes_json:
            q=json.loads(a.codes_json.read_bytes());codes.update(q['codes'] if isinstance(q,dict) else q)
        assert codes and 1<=a.alternatives<=5;z=discover(codes,a.exclude_reviewed,a.alternatives);dump(a.out,z);print(z['summary'])
    else:
        assert a.limit>0;z=verify(json.loads(a.plan.read_bytes()),a.out,a.limit);print(json.dumps(z,ensure_ascii=False))
