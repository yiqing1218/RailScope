"""Build an additive national train-identity layer in a NEW research DB copy."""
import argparse
import collections
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

SCHEMA = """
CREATE TABLE train_service_identity(service_id TEXT PRIMARY KEY, source_trip_ref TEXT NOT NULL,
  source_id TEXT REFERENCES source(id), origin TEXT NOT NULL, destination TEXT NOT NULL) STRICT;
CREATE TABLE train_operating_instance(instance_id TEXT PRIMARY KEY,
  service_id TEXT NOT NULL REFERENCES train_service_identity(service_id), operating_date TEXT NOT NULL,
  representative_run TEXT NOT NULL UNIQUE REFERENCES run(id)) STRICT;
CREATE TABLE train_identity_observation(raw_run TEXT PRIMARY KEY REFERENCES run(id),
  instance_id TEXT NOT NULL REFERENCES train_operating_instance(instance_id),
  full_schedule_sha256 TEXT, identity_status TEXT NOT NULL CHECK(identity_status IN
    ('individual_source_record','verified_duplicate'))) STRICT;
CREATE TABLE train_identity_evidence(evidence_id TEXT PRIMARY KEY, source_url TEXT NOT NULL, note TEXT NOT NULL) STRICT;
CREATE TABLE train_number_section(instance_id TEXT NOT NULL REFERENCES train_operating_instance(instance_id),
  code TEXT NOT NULL, from_seq INTEGER NOT NULL, to_seq INTEGER NOT NULL CHECK(to_seq>=from_seq),
  evidence_id TEXT REFERENCES train_identity_evidence(evidence_id), PRIMARY KEY(instance_id,from_seq)) STRICT;
CREATE INDEX train_number_section_lookup ON train_number_section(code,instance_id);
CREATE TABLE train_identity_event(instance_id TEXT NOT NULL REFERENCES train_operating_instance(instance_id),
  seq INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('number_change','direction_change')),
  evidence_id TEXT NOT NULL REFERENCES train_identity_evidence(evidence_id),
  PRIMARY KEY(instance_id,seq,kind)) STRICT;
CREATE VIEW train_operating_stop AS
SELECT i.instance_id, s.seq, s.station, s.arrival, s.departure, s.code AS reported_code,
  COALESCE((SELECT n.code FROM train_number_section n WHERE n.instance_id=i.instance_id
    AND n.from_seq<s.seq AND n.to_seq>=s.seq),(SELECT n.code FROM train_number_section n
    WHERE n.instance_id=i.instance_id AND n.from_seq=s.seq),s.code) AS arrival_code,
  COALESCE((SELECT n.code FROM train_number_section n WHERE n.instance_id=i.instance_id
    AND n.from_seq<=s.seq AND n.to_seq>s.seq),(SELECT n.code FROM train_number_section n
    WHERE n.instance_id=i.instance_id AND n.to_seq=s.seq),s.code) AS departure_code
FROM train_operating_instance i JOIN stop s ON s.run=i.representative_run;
"""

REPORT_URL = "https://www.sxwbs.com/detail/b76ceb514a6f40ddbd361174966eea87?contentType=1&t=MjAyNi0xMS0yNQ%3D%3D"
POLICE_URL = "https://weibo.com/2/detail/5374254841332919"
EXAMPLE = "GTFS:20261203:270000V58600"

def fingerprint(calls):
    if len(calls) < 2 or any(a is None or d is None for _, _, a, d in calls):
        return None
    raw=json.dumps([(station,a,d) for _,station,a,d in calls],separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()

def source_trip(run_id):
    match=re.fullmatch(r'GTFS:\d{8}:(.+)',run_id)
    return 'GTFS:'+match[1] if match else run_id

def build(db, day):
    db.executescript(SCHEMA)
    calls=collections.defaultdict(list)
    for r,s,n,a,d in db.execute("""SELECT s.run,s.seq,s.station,s.arrival,s.departure
      FROM stop s JOIN run r ON r.id=s.run WHERE r.day=? AND r.record='dated_plan' ORDER BY s.run,s.seq""",(day,)):
        calls[r].append((s,n,a,d))
    runs=db.execute("SELECT id,source,origin,destination,code,corridor FROM run WHERE day=? AND record='dated_plan' ORDER BY id",(day,)).fetchall()
    candidates=collections.defaultdict(list)
    schedules=collections.defaultdict(list)
    for rid,source,origin,destination,code,_ in runs:
        stops=calls[rid]
        ref=source_trip(rid)
        service='srv:'+hashlib.sha256(json.dumps([source,ref,origin,destination],ensure_ascii=False).encode()).hexdigest()[:36]
        db.execute('INSERT OR IGNORE INTO train_service_identity VALUES(?,?,?,?,?)',(service,ref,source,origin,destination))
        db.execute('INSERT INTO train_operating_instance VALUES(?,?,?,?)',(rid,service,day,rid))
        f=fingerprint(stops)
        db.execute('INSERT INTO train_identity_observation VALUES(?,?,?,?)',(rid,rid,f,'individual_source_record'))
        if f:
            candidates[(origin,destination,f)].append(rid)
        elif len(stops)>=2:
            schedules[(origin,destination,tuple(stops))].append(rid)
        if stops:
            db.execute('INSERT INTO train_number_section VALUES(?,?,?,?,?)',(rid,code,stops[0][0],stops[-1][0],None))
    if day=='2026-12-03' and EXAMPLE in calls:
        c=calls[EXAMPLE]
        assert len(c)==7 and c[1]==(1,'YPP',70800,70980),c
        db.executemany('INSERT INTO train_identity_evidence VALUES(?,?,?)',[
          ('V586-V587-renumbered',REPORT_URL,'11月25日起左权号调整为V586/7'),
          ('V586-V587-yangquanbei',POLICE_URL,'太原至左权同一趟车在阳泉北换号；不推定换向'),
        ])
        db.execute('UPDATE train_number_section SET to_seq=1,evidence_id=? WHERE instance_id=?',('V586-V587-yangquanbei',EXAMPLE))
        db.execute('INSERT INTO train_number_section VALUES(?,?,?,?,?)',(EXAMPLE,'V587',1,c[-1][0],'V586-V587-yangquanbei'))
        db.execute('INSERT INTO train_identity_event VALUES(?,?,?,?)',(EXAMPLE,1,'number_change','V586-V587-yangquanbei'))
    groups=db.execute("""SELECT count(*),count(DISTINCT leg) FROM
      (SELECT DISTINCT m.run,m.leg,m.start,m.end FROM motion m JOIN run r ON r.id=m.run
       WHERE m.day=? AND r.record='dated_plan' AND r.corridor IS NOT NULL AND m.stationary=0)""",(day,)).fetchone()
    return {
      'day':day,'source_records':len(runs),'operating_instances':len(runs),
      'explicit_number_changes':db.execute("SELECT count(DISTINCT instance_id) FROM train_identity_event WHERE kind='number_change'").fetchone()[0],
      'confirmed_duplicates':0,'exact_complete_candidate_groups':[x for x in candidates.values() if len(x)>1],
      'incomplete_candidate_groups':[x for x in schedules.values() if len(x)>1],
      'independent_corridors_used':len({r[5] for r in runs if r[5]}),
      'verified_directed_legs_used':groups[1],'movement_leg_references':groups[0],
      'leg_repeat_fraction':round(1-groups[1]/groups[0],8) if groups[0] else None,
      'no_automatic_merges':True,
    }

def main():
    parse=argparse.ArgumentParser(description=__doc__)
    parse.add_argument('input',type=Path)
    parse.add_argument('output',type=Path)
    parse.add_argument('--day',default='2026-12-03')
    p=parse.parse_args()
    if not p.input.is_file() or p.input.resolve()==p.output.resolve() or p.output.exists():
        parse.error('input must exist, output must not exist, and paths must differ')
    with p.output.open('xb'):
        pass
    with closing(sqlite3.connect(p.input.resolve().as_uri()+'?mode=ro',uri=True)) as source, closing(sqlite3.connect(p.output)) as dst:
        source.backup(dst)
        dst.execute('PRAGMA foreign_keys=ON')
        with dst:
            result=build(dst,p.day)
            for table in ('run','stop','corridor','leg','motion','source','station'):
                assert dst.execute(f'SELECT count(*) FROM {table}').fetchone()==source.execute(f'SELECT count(*) FROM {table}').fetchone()
            assert dst.execute('PRAGMA foreign_key_check').fetchone() is None
            assert dst.execute('PRAGMA quick_check').fetchone()==('ok',)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()