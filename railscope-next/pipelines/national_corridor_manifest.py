"""Freeze one representative of each exact dated timetable pattern, read-only."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sqlite3


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def freeze(research, partial, output):
    with read_only(research) as db, read_only(partial) as evidence:
        db.execute("BEGIN")
        evidence.execute("BEGIN")
        runs = {r[0]: r[1:] for r in db.execute(
            "SELECT id,day,code,corridor FROM run WHERE record='dated_plan'")}
        scores = dict(evidence.execute("""SELECT r.run,count(DISTINCT d.slot)
            FROM run_ref r JOIN draft d ON d.group_id=r.group_id GROUP BY r.run"""))
        patterns = {}
        for run, stop_rows in itertools.groupby(db.execute("""SELECT s.run,s.station,s.code,s.arrival,s.departure
            FROM stop s JOIN run r ON r.id=s.run WHERE r.record='dated_plan' ORDER BY s.run,s.seq"""),
                key=lambda row: row[0]):
            day, code, corridor = runs[run]
            calls = [list(row[1:]) for row in stop_rows]
            key = json.dumps([code, calls], ensure_ascii=False, separators=(",", ":"))
            pattern = hashlib.sha256(key.encode()).hexdigest()
            candidate = dict(pattern=pattern, day=day, run=run, code=code, formal=bool(corridor),
                             slots=max(0, len(calls)-1), stops=calls, sidecar_slots=scores.get(run, 0))
            rank = (-int(bool(corridor)), -scores.get(run, 0), day, run)
            if pattern not in patterns or rank < patterns[pattern][0]:
                patterns[pattern] = rank, candidate
        rows = [entry[1] for entry in patterns.values()]
    rows.sort(key=lambda r: (not r["formal"], r["pattern"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        for r in rows:
            stream.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + '\n')
    print(json.dumps(dict(dated_instances=len(runs), patterns=len(rows), formal=sum(r['formal'] for r in rows),
                          no_formal=sum(not r['formal'] for r in rows), manifest=str(output),
                          manifest_sha256=hashlib.sha256(output.read_bytes()).hexdigest()), ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('research', type=Path)
    parser.add_argument('partial', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    freeze(args.research, args.partial, args.output)
