"""Audit existing national reference routes and rebuild unresolved or unsafe courses."""

import argparse
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from compile_research import Schedule, coverage, read_only, text_json


def samples(db):
    cases = [
        ("G824", "code='G824'"),
        ("高速", "code GLOB 'G*'"),
        ("动车", "code GLOB '[DC]*'"),
        ("普速", "code GLOB '[ZTK]*'"),
        ("跨线长途候选", "code GLOB 'G*' AND arrival-departure>=16200"),
        ("跨午夜", "arrival>=86400"),
        ("同名站", "EXISTS(SELECT 1 FROM stop s JOIN station p ON p.id=s.station "
         "JOIN station q ON q.name=p.name AND q.id<>p.id WHERE s.run=r.id "
         "AND (abs(p.x-q.x)>.03 OR abs(p.y-q.y)>.03))"),
    ]
    chosen = {}
    for name, predicate in cases:
        for condition, limit in [("corridor IS NOT NULL", 5), ("corridor IS NULL", 5)]:
            rows = db.execute(f"""SELECT id FROM run r WHERE record='dated_plan'
                AND {condition} AND ({predicate}) ORDER BY day,code,id""")
            count = 0
            for (key,) in rows:
                if key in chosen:
                    continue
                chosen[key] = name
                count += 1
                if count == limit or name == 'G824':
                    break
    return chosen


def audit(db, canonical, sample=False, existing_legs_only=False, cache_only=False):
    snapshot = db.execute("SELECT value FROM meta WHERE key='snapshot'").fetchone()[0]
    manifest = json.loads(Path(canonical.execute('PRAGMA database_list').fetchone()[2])
                          .with_name('manifest.json').read_text(encoding='utf-8-sig'))
    if manifest['snapshot'] != snapshot or not canonical.execute(
        'SELECT 1 FROM source_snapshot WHERE source_sha256=?', (manifest['source_sha256'],)
    ).fetchone():
        raise ValueError('Snapshot mismatch')
    chosen = samples(db) if sample or existing_legs_only else {}
    schedule = Schedule(db, canonical, reuse=True)
    schedule.stations = {key: (rail_id, x, y, match) for key, rail_id, x, y, match in db.execute(
        'SELECT id,rail_id,x,y,match FROM station')}
    graph = schedule.graph
    counts, details, audited = Counter(), [], {}
    db.execute('CREATE INDEX IF NOT EXISTS motion_run ON motion(run)')
    runs = db.execute("""SELECT id,day,code,corridor,reason FROM run WHERE record='dated_plan'
                         ORDER BY corridor IS NULL,day,code,id""").fetchall()
    if existing_legs_only:
        runs.sort(key=lambda row: row[0] not in chosen)
    for number, (key, day, code, prior, reason) in enumerate(runs, 1):
        if sample and key not in chosen:
            continue
        if prior and prior not in audited:
            edges = json.loads(db.execute('SELECT edges FROM corridor WHERE id=?', (prior,)).fetchone()[0])
            audited[prior] = bool(graph.corridor([edges]))
        if reason in ('source_time_conflict', 'no_timetable'):
            action = '时刻资料未齐'
        elif prior and audited[prior]:
            action = '原径路通过复核'
        else:
            stops = db.execute('SELECT station,arrival,departure FROM stop WHERE run=? ORDER BY seq',
                               (key,)).fetchall()
            profile = 'fast' if code.startswith('G') else 'mixed' if code.startswith(('D','C','S')) else 'classic'
            schedule.search_missing = not cache_only and (not existing_legs_only or key in chosen)
            course, parts, failure = schedule.path([row[0] for row in stops], profile)
            if prior and not course:
                failure = 'unresolved_track_turn'
            elif cache_only and not course and reason:
                failure = reason
            db.execute('UPDATE run SET corridor=?,reason=? WHERE id=?', (course, failure, key))
            db.execute('DELETE FROM motion WHERE run=?', (key,))
            if course:
                for i, leg in enumerate(parts):
                    schedule.add_motion(day, key, stops[i][2], stops[i+1][1], leg, 0)
                    schedule.add_motion(day, key, stops[i][1], stops[i][2], leg, 1)
                schedule.add_motion(day, key, stops[-1][1], stops[-1][2], parts[-1], 2)
            action = { (True, True): '修正原径路', (True, False): '撤除不连续径路',
                       (False, True): '新增完整径路', (False, False): '仍待核验' }[bool(prior), bool(course)]
        counts[action] += 1
        if sample or code == 'G824':
            details.append({'case': chosen.get(key), 'day': day, 'code': code, 'result': action})
        if not sample and number % 2000 == 0:
            print(number, text_json(counts), flush=True)
    return {'counts': dict(counts), 'cases': details, 'used_existing_legs': existing_legs_only}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('canonical', type=Path)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--existing-legs-only', action='store_true',
                        help='Search for alternatives in the sample, then reuse valid compiled legs for the complete archive audit')
    parser.add_argument('--cache-only', action='store_true',
                        help='Reuse compiled legs and validate complete paths without a new graph search')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.sample:
        with closing(read_only(args.canonical)) as canonical, closing(sqlite3.connect(':memory:')) as db:
            with closing(read_only(args.dataset)) as source:
                source.backup(db)
            print(text_json(audit(db, canonical, sample=True)), flush=True)
        return
    output = args.output or args.dataset
    temp = output.with_suffix('.routing.sqlite')
    with temp.open('xb'):
        pass
    try:
        with closing(read_only(args.canonical)) as canonical, closing(sqlite3.connect(temp)) as db:
            with closing(read_only(args.dataset)) as source:
                source.backup(db)
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                report = json.loads(db.execute("SELECT value FROM meta WHERE key='report'").fetchone()[0])
                report['route_audit'] = audit(db, canonical, existing_legs_only=args.existing_legs_only,
                                              cache_only=args.cache_only)
                coverage(db, report)
                db.execute("UPDATE meta SET value=? WHERE key='report'", (text_json(report),))
                if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA quick_check').fetchone() != ('ok',):
                    raise ValueError('Route integrity check failed')
        os.replace(temp, output)
    finally:
        temp.unlink(missing_ok=True)
    output.with_suffix('.report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
