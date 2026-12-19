"""Read-only audit of the geometry and timed motion used by Run and Frame."""
import argparse
from functools import lru_cache
import json
import math
from pathlib import Path
import sqlite3


def normalize(clips):
    result = []
    for clip in clips:
        edge, forward, start, end = clip
        if abs(end-start) <= 1e-8:
            continue
        if result and result[-1][:2] == [edge, forward] and abs(result[-1][3]-start) < 1e-8:
            result[-1][3] = end
        else:
            result.append(list(clip))
    return result


def run_audit(research, manifest, output):
    connection = sqlite3.connect(research.resolve().as_uri()+'?mode=ro', uri=True)
    connection.execute('BEGIN')

    @lru_cache(maxsize=4096)
    def leg(leg_id):
        row = connection.execute('SELECT origin,destination,edges,points FROM leg WHERE id=?', (leg_id,)).fetchone()
        if row is None:
            return None
        origin, destination, edges, points = row
        values = json.loads(points)
        valid = (len(values) >= 2 and all(len(p) == 3 and all(math.isfinite(x) for x in p) for p in values)
                 and values[-1][2] > 0 and all(a[2] <= b[2] for a, b in zip(values, values[1:])))
        return origin, destination, json.loads(edges), valid

    @lru_cache(maxsize=256)
    def corridor(corridor_id):
        return connection.execute('SELECT edges,parts FROM corridor WHERE id=?', (corridor_id,)).fetchone()

    def inspect(item):
        run, day = item['run'], item['day']
        row = connection.execute('SELECT corridor,code FROM run WHERE id=? AND day=?', (run, day)).fetchone()
        issues = []
        if row is None or bool(row[0]) != item['formal'] or row[1] != item['code']:
            return [{'reason': 'dated_reference_changed'}]
        corridor_id = row[0]
        motion_run, motion_day = run, day
        actual = connection.execute('SELECT EXISTS(SELECT 1 FROM motion WHERE run=? AND day=?)', (run, day)).fetchone()[0]
        if not actual:
            reuse = connection.execute('SELECT source_run,source_day FROM train_motion_reuse WHERE target_run=? AND target_day=?', (run, day)).fetchone()
            if reuse:
                motion_run, motion_day = reuse
                previous = connection.execute('SELECT corridor FROM run WHERE id=? AND day=?', reuse).fetchone()
                if previous is None or previous[0] != corridor_id:
                    issues.append({'reason': 'motion_reuse_reference_mismatch'})
        motion = connection.execute('''SELECT start,end,leg,COUNT(DISTINCT bucket),MIN(bucket),MAX(bucket)
             FROM motion WHERE run=? AND day=? AND stationary=0 GROUP BY start,end,leg ORDER BY start,end''',
                                    (motion_run, motion_day)).fetchall()
        if not corridor_id:
            if motion:
                issues.append({'reason': 'unbound_run_has_playback_motion'})
            return issues
        raw = corridor(corridor_id)
        if raw is None:
            return issues + [{'reason': 'missing_corridor_reference'}]
        calls = item['stops']
        if len(motion) != len(calls)-1:
            issues.append({'reason': 'motion_stop_count_mismatch', 'motion': len(motion), 'intervals': len(calls)-1})
        route = []
        for slot, ((start,end,leg_id,count,first,last), a, b) in enumerate(zip(motion, calls, calls[1:])):
            if start != a[3] or end != b[2] or end <= start:
                issues.append({'slot': slot, 'reason': 'motion_time_mismatch'})
            if count != (end-1)//600-start//600+1 or first != start//600 or last != (end-1)//600:
                issues.append({'slot': slot, 'reason': 'playback_bucket_gap'})
            value = leg(leg_id)
            if not value or value[:2] != (a[0],b[0]):
                issues.append({'slot': slot, 'reason': 'motion_leg_endpoint_mismatch'})
            else:
                route.extend(value[2])
                if not value[3]:
                    issues.append({'slot': slot, 'reason': 'motion_geometry_not_interpolable'})
        if normalize(route) != normalize(json.loads(raw[0])):
            issues.append({'reason': 'motion_corridor_clip_mismatch'})
        return issues

    with manifest.open(encoding='utf-8') as source, output.open('x', encoding='utf-8') as target:
        for number, line in enumerate(source, 1):
            item = json.loads(line)
            try:
                issues = inspect(item)
            except Exception as error:
                issues = [{'reason': 'read_error', 'detail': str(error)}]
            target.write(json.dumps({**{k:item[k] for k in ('pattern','run','day','code','formal')},
                                     'pass': not issues, 'issues': issues}, ensure_ascii=False)+'\n')
            if number % 500 == 0:
                target.flush()
                print(number, flush=True)
    connection.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('research', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    run_audit(args.research, args.manifest, args.output)
