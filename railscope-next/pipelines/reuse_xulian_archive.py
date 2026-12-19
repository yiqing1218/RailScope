"""Precisely backfill archived Xuzhoudong–Xulian same-trip plans; preserve raw timetable."""
import argparse, collections, hashlib, json, re, sqlite3
from contextlib import closing
from pathlib import Path

DONOR='2026-12-03'
DATES=('2026-12-02','2026-12-04')
STATION='UUH/'
EAST=set(('PIU','XYU','UIH','DQH'))
def trips(db, day):
    sql="""WITH calls AS (
        SELECT s.run,s.station,lead(s.station) OVER(PARTITION BY s.run ORDER BY s.seq) AS following
        FROM stop s JOIN run r ON r.id=s.run WHERE r.day=? AND r.record='dated_plan'
      ), candidates AS (
        SELECT DISTINCT run FROM calls WHERE
        (station='UUH/' AND following IN ('PIU','XYU','UIH','DQH'))
        OR (following='UUH/' AND station IN ('PIU','XYU','UIH','DQH'))
      )
      SELECT r.id,r.code,r.source,r.corridor FROM candidates c JOIN run r ON r.id=c.run ORDER BY r.id"""
    return db.execute(sql,(day,)).fetchall()

def calls(db,rid):
    return db.execute('SELECT seq,station,arrival,departure FROM stop WHERE run=? ORDER BY seq',(rid,)).fetchall()

def apply(d,pack):
    actual=collections.Counter(); skipped=collections.defaultdict(list); recovered=[]
    expect=pack.execute("SELECT source_sha256 FROM source_snapshot LIMIT 1").fetchone()[0]
    edge_cache={}
    def safe_course(corridor):
        if corridor in edge_cache:return edge_cache[corridor]
        row=d.execute('SELECT edges,verification FROM corridor WHERE id=?',(corridor,)).fetchone()
        if not row or row[1]!='automatic_reference':return False
        edges=json.loads(row[0]); names=set()
        for edge,_,_,_ in edges:
            track=pack.execute('SELECT name,class,status FROM entity WHERE id=?',(edge,)).fetchone()
            if not track or track[2]!='operating' or track[1] in ('spur','unknown'):
                edge_cache[corridor]=False;return False
            names.add(track[0])
        v=bool(edges) and bool(names.intersection({'徐连高速线','徐连高铁'}))
        edge_cache[corridor]=v
        return v
    with d:
        for day in DATES:
            for target,code,source,cn in trips(d,day):
                if cn:continue
                code_match=re.fullmatch(r'GTFS:\d{8}:(.+)',target)
                if not code_match or source!='plan:GTFS-PASSENGER':
                    skipped[day].append((code,'unmatched_origin'));continue
                src='GTFS:20261203:'+code_match[1]
                r=d.execute("SELECT day,code,source,corridor FROM run WHERE id=? AND record='dated_plan'",(src,)).fetchone()
                if not r or r[:3]!=(DONOR,code,source) or not r[3] or not safe_course(r[3]):
                    skipped[day].append((code,'no_verified_donor'));continue
                moments=calls(d,target)
                if len(moments)<2 or moments!=calls(d,src):
                    skipped[day].append((code,'different_full_timetable'));continue
                if not d.execute("SELECT 1 FROM motion WHERE run=? AND day=? AND stationary=0",(src,DONOR)).fetchone():
                    skipped[day].append((code,'missing_donor_motion'));continue
                assert not d.execute('SELECT 1 FROM motion WHERE run=?',(target,)).fetchone()
                proof=hashlib.sha256(json.dumps([expect,src,target,moments,r[3]],separators=(',',':')).encode()).hexdigest()
                d.execute('INSERT INTO train_motion_reuse VALUES(?,?,?,?,?)',(target,day,src,DONOR,proof))
                assert d.execute("UPDATE run SET corridor=?,reason='' WHERE id=? AND corridor IS NULL",(r[3],target)).rowcount==1
                actual[day]+=1; recovered.append((day,code,target,src,r[3]))
        assert d.execute('PRAGMA foreign_key_check').fetchone() is None
    return {'added_per_day':dict(actual),'still_missing':dict(skipped),'verified_references':recovered}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('baseline','pack','candidate'):parser.add_argument(key,type=Path)
    args=parser.parse_args()
    if not args.baseline.is_file() or not args.pack.is_file() or args.candidate.exists() or args.candidate.resolve()==args.baseline.resolve():
        parser.error('requires existing two inputs and new output')
    def read(path):return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    with closing(read(args.baseline)) as before, closing(read(args.pack)) as pack, closing(sqlite3.connect(args.candidate)) as after:
        before.backup(after)
        after.execute('PRAGMA foreign_keys=ON')
        result=apply(after,pack)
        assert after.execute('PRAGMA quick_check').fetchone()==('ok',)
        for table in ('stop','leg','motion','corridor','line','source','train_number_section'):
            assert before.execute(f'SELECT COUNT(*) FROM {table}').fetchone()==after.execute(f'SELECT COUNT(*) FROM {table}').fetchone()
        for day,code,target,src,cn in result['verified_references']:
            assert calls(before,target)==calls(after,target)==calls(after,src)
            assert after.execute('SELECT corridor,reason FROM run WHERE id=?',(target,)).fetchone()==(cn,'')
        result['archive_day_counts']=[(day,*after.execute("select count(*),count(corridor) from run where day=? and record='dated_plan'",(day,)).fetchone()) for day in (*DATES,DONOR)]
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
