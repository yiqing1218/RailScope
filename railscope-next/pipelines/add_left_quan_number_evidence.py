"""Extend the left-quan train number evidence to identical pre-cutover observations."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import json

PAIR_NOTICE = 'https://www.sxwbs.com/detail/b76ceb514a6f40ddbd361174966eea87?contentType=1&t=MjAyNi0xMS0yNQ%3D%3D'
EVIDENCE = [
    ('V586-V587-yangquanbei','https://weibo.com/2/detail/5374254841332919',
     '太原至左权的同一趟车在阳泉北换号；不推定换向'),
    ('V588-V585-yangquanbei',PAIR_NOTICE,
     '11月25日左权至太原的K588/K585原运行区段及到站时刻不变，改为V588/V585；以原逐站表佐证阳泉北分段：https://train.qunar.com/train/timetable/K588'),
]
CASES = [
    ('270000V58600','太原','左权','V586','V587',1,70800,70980),
    ('260000V58800','左权','太原','V588','V585',5,37800,38040),
]

def augment(db):
    result={}
    with db:
        db.executemany('INSERT OR IGNORE INTO train_identity_evidence VALUES(?,?,?)',EVIDENCE)
        for trip,origin,destination,a,b,boundary,arr,dep in CASES:
            sample='GTFS:20261203:'+trip
            stops=lambda ref: tuple(db.execute('SELECT seq,station,arrival,departure FROM stop WHERE run=? ORDER BY seq',(ref,)))
            ref=stops(sample)
            if len(ref)!=7 or ref[boundary]!=(boundary,'YPP',arr,dep):
                raise ValueError((sample,ref))
            eid=f'{a}-{b}-yangquanbei'
            candidates=db.execute("""SELECT id,day,source FROM run
               WHERE day BETWEEN '2026-11-25' AND '2026-12-27'
                 AND record='dated_plan' AND code=? AND origin=? AND destination=?
                 AND (source='plan:GTFS-PASSENGER' OR source='plan:GTFS-PASSENGER:20261215:pre1228')
               ORDER BY day""",(a,origin,destination)).fetchall()
            matched=[]
            for rid,day,source in candidates:
                if rid!=f"GTFS:{day.replace('-','')}:{trip}" or stops(rid)!=ref:
                    continue
                entity=db.execute('SELECT instance_id FROM train_operating_instance WHERE representative_run=?',(rid,)).fetchone()
                if not entity:
                    svc=db.execute('SELECT service_id FROM train_operating_instance WHERE representative_run=?',(sample,)).fetchone()[0]
                    # This reuse is explicit source-backed equivalence of the full trip,
                    # not an automatic merge by similarity. Each date keeps its own ID.
                    db.execute('INSERT INTO train_operating_instance VALUES(?,?,?,?)',(rid,svc,day,rid))
                    db.execute("INSERT INTO train_identity_observation VALUES(?,?,(SELECT full_schedule_sha256 FROM train_identity_observation WHERE raw_run=?),'individual_source_record')",(rid,rid,sample))
                db.execute('DELETE FROM train_number_section WHERE instance_id=?',(rid,))
                db.executemany('INSERT INTO train_number_section VALUES(?,?,?,?,?)',[
                    (rid,a,ref[0][0],boundary,eid),(rid,b,boundary,ref[-1][0],eid),
                ])
                db.execute('INSERT OR IGNORE INTO train_identity_event VALUES(?,?,?,?)',(rid,boundary,'number_change',eid))
                matched.append(day)
            assert '2026-12-03' in matched,(a,b,matched)
            result[f'{a}/{b}']=matched
        assert db.execute('PRAGMA foreign_key_check').fetchone() is None
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('candidate',type=Path)
    args=p.parse_args()
    if not args.candidate.name.endswith('.sqlite') or not args.candidate.is_file() or args.candidate.name=='research.sqlite':
        p.error('must provide a staged candidate, not research.sqlite')
    with closing(sqlite3.connect(args.candidate)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        print(json.dumps(augment(db),ensure_ascii=False,indent=2))
