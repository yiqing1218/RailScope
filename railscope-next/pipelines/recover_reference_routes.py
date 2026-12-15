"""Rebind complete, continuous national reference runs from a pinned pack and collected evidence.

Only open existing physical edges. Evidence identifies dated station pairs to retry;
it is not permission to create an edge, ignore a turn, or assert a dispatch route.
An unbound train stays visible as a timetable. Writes a separate candidate database.
"""
import argparse
import csv
import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from math import isfinite
from pathlib import Path

from compile_research import Schedule, coverage, digest, read_only, text_json
from research_graph import RailGraph, distance

EPS = 1e-7


def clock(s, day):
    if not s or day == '':
        return None
    h, m, sec = map(int, s.split(':'))
    return int(day)*86400 + h*3600 + m*60 + sec


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def load_evidence(folder, day):
    calls = {(r['train_code'], int(r['seq'])):r for r in read_csv(folder/'train_calls.csv')
             if r['service_date'] == day}
    candidates = defaultdict(list)
    for r in read_csv(folder/'rail_route_evidence.csv'):
        if not r['source_url'] or not r['via_line'] or (r['valid_from'] and r['valid_from'] > day) or (
                r['valid_to'] and r['valid_to'] < day):
            continue
        code, seq = r['train_code'], int(r['seq'])
        a, b = calls.get((code, seq)), calls.get((code, seq+1))
        if not a or not b or (a['station_name'], b['station_name']) != (r['from_station'], r['to_station']):
            continue
        def call(x):
            return (x['station_name'], clock(x['arrival'], x['arrival_day_offset']),
                    clock(x['departure'], x['departure_day_offset']))
        candidates[code].append((call(a), call(b), r))
    return candidates


def pick_evidence(rows, evidence):
    matches = {}
    pairs = list(zip(rows, rows[1:]))
    for a, b, ev in evidence:
        found = [i for i, (x, y) in enumerate(pairs)
                 if (x[1], x[2], x[3]) == a and (y[1], y[2], y[3]) == b]
        if len(found) == 1 and (found[0] not in matches or matches[found[0]] == ev):
            matches[found[0]] = ev
    return matches


def profile_of(code):
    return 'fast' if code.startswith('G') else 'mixed' if code.startswith(('D','C','S')) else 'classic'


def joinable(graph, a, b):
    if a[0] == b[0]:
        return a[1] == b[1] and abs(a[3]-b[2]) <= EPS
    return (abs(a[3]-int(a[1]))<=EPS and abs(b[2]-int(not b[1]))<=EPS
            and graph.edges[a[0]][int(a[1])] == graph.edges[b[0]][int(not b[1])]
            and graph.permits_turn(a[:2], b[:2]))


def solve(graph, options):
    # DP over validated station anchors. Minimize weighted physical length among
    # paths that connect every stop without teleportation or implicit reversal.
    layer = {None:(0, [])}
    for variants in options:
        nxt = {}
        for leg in variants:
            key, course, score, _ = leg
            for end, (cost, prev) in layer.items():
                if end is not None and not joinable(graph, end, course[0]):
                    continue
                tail = course[-1]
                if tail not in nxt or cost+score < nxt[tail][0]:
                    nxt[tail] = (cost+score, prev+[leg])
        if not nxt:
            return None
        layer = nxt
    legs = min(layer.values(), key=lambda x:x[0])[1]
    course = graph.corridor([x[1] for x in legs])
    return (legs, course) if course else None


def chain_paths(graph, positions, options, neighbors, profile, origin, dest):
    """Bridge a direct archive gap with already compiled directed track clips.
    Intermediate station anchors are geometric and never inserted as train stops.
    """
    from heapq import heappop, heappush
    from itertools import count
    start, end = positions[origin], positions[dest]
    if None in (*start,*end):
        return []
    straight=distance(start,end)
    limit=1.7*straight+5000
    serial=count()
    queue=[(straight,0.0,next(serial),origin,None,(),frozenset({origin}))]
    best={}
    answers=[]
    for _ in range(1100):
        if not queue or len(answers)>=5:
            break
        _,total,_,here,tail,parts,visited=heappop(queue)
        if here==dest:
            path=graph.corridor(parts)
            if path and path not in answers:
                answers.append(path)
            continue
        if len(parts)>=6:
            continue
        for nxt in sorted(neighbors.get((profile,here),())):
            if nxt in visited or (not parts and nxt==dest):
                continue
            pos=positions[nxt]
            if None in pos:
                continue
            remain=distance(pos,end)
            if distance(start,pos)+remain>limit:
                continue
            for option in options(profile,here,nxt):
                path=option[1]
                if tail is not None and not joinable(graph,tail,path[0]):
                    continue
                d=sum(graph.edges[e][2]*abs(y-x) for e,_,x,y in path)
                nd=total+d
                if nd+remain>limit:
                    continue
                state=(nxt,path[-1],len(parts)+1,tuple(sorted(visited)) if len(parts)<2 else ())
                if nd>=best.get(state,float('inf')):
                    continue
                best[state]=nd
                heappush(queue,(nd+remain,nd,next(serial),nxt,path[-1],parts+(path,),visited|{nxt}))
    return answers



def physical_endpoint_variants(graph, cache, options, positions, profile, a, b):
    """Use only archived operating track clips with valid directional joins."""
    out=[]
    for pr in dict.fromkeys((profile,'fast','mixed','classic')):
        for reverse in (False,True):
            for item in options(pr,b,a) if reverse else options(pr,a,b):
                course=item[1]
                if reverse:
                    # This is a candidate only: each edge direction, join, and turn
                    # is checked by the physical graph before it can be used.
                    course=[(k,not f,t,s) for k,f,s,t in reversed(course)]
                checked=graph.corridor([course])
                if not checked or checked in out:
                    continue
                amounts=Counter()
                for k,_,s,t in checked:
                    amounts[graph.edges[k][3]]+=graph.edges[k][2]*abs(t-s)
                length=sum(amounts.values())
                if not length or length>max(8000,1.75*distance(positions[a],positions[b])+8500):
                    continue
                if profile=='fast' and amounts['high_speed']/length<.78:
                    continue
                if profile=='classic' and amounts['high_speed']/length>.10:
                    continue
                if sum(amounts[k] for k in ('yard','siding','freight'))/length>.08:
                    continue
                if any(x[0]==y[0] for x,y in zip(checked,checked[1:])) or len({x[0] for x in checked})!=len(checked):
                    continue
                out.append(checked)
    return out



def rebind(db, canonical, day, evidence, budget, priority_budget=0, priority_mode='graph'):
    graph = RailGraph(canonical)
    schedule = object.__new__(Schedule)
    schedule.out = db
    positions = {k:(x,y) for k,x,y in db.execute('select id,x,y from station')}
    run_rows = db.execute("""SELECT id,code,corridor,reason,stop_count FROM run
                           WHERE day=? AND record='dated_plan' ORDER BY code,id""",(day,)).fetchall()
    stop_rows = defaultdict(list)
    for k, station, name, arr, dep in db.execute("""SELECT s.run,s.station,p.name,s.arrival,s.departure
          FROM run r JOIN stop s ON s.run=r.id JOIN station p ON p.id=s.station
          WHERE r.day=? AND r.record='dated_plan' ORDER BY r.id,s.seq""",(day,)):
        stop_rows[k].append((station,name,arr,dep))

    cache = defaultdict(list)
    for key, profile, a, b in db.execute('SELECT id,profile,origin,destination FROM leg ORDER BY id'):
        p = profile.removeprefix('turns-v1:').removeprefix('evidence-v1:').split(':')[0].split('+')[0].split('-')[0]
        if p in ('fast','mixed','classic'):
            cache[p,a,b].append(key)
    valid = {}
    def validate(key, profile, path=None):
        if key is not None and key in valid:
            return valid[key]
        if path is None:
            edges = db.execute('SELECT edges FROM leg WHERE id=?',(key,)).fetchone()[0]
            path = [tuple(x) for x in json.loads(edges)]
        course = graph.corridor([path])
        result = None
        if course:
            length = sum(graph.edges[e][2]*abs(g-f)*graph.weight(graph.edges[e][3],profile)
                         for e,_,f,g in course)
            if isfinite(length) and length>0:
                result = key,course,length,path
        if key is not None:
            valid[key] = result
        return result

    def options(profile, a, b):
        return [y for k in cache[profile,a,b] if (y:=validate(k,profile))]

    count, detail, already = Counter(), [], {}
    extra = {}
    db.execute('CREATE INDEX IF NOT EXISTS motion_run ON motion(run)')
    db.execute("""CREATE TABLE IF NOT EXISTS reference_route_recovery(
        run TEXT PRIMARY KEY REFERENCES run(id), as_of TEXT NOT NULL, strategy TEXT NOT NULL,
        evidence TEXT NOT NULL)""")
    neighbors = defaultdict(set)
    for pr,a,b in cache:
        neighbors[pr,a].add(b)
    priority = {}
    if priority_budget:
        direct, all_gaps = Counter(), Counter()
        for key,code,prior,reason,expected in run_rows:
            rows=stop_rows[key]
            times=[t for row in rows for t in row[2:]]
            if prior or len(rows)!=expected or len(rows)<2 or None in times or any(x>y for x,y in zip(times,times[1:])):
                continue
            if any({a[1],b[1]} == {'湛江西','海口'} for a,b in zip(rows,rows[1:])):
                continue
            p=profile_of(code)
            missing={(p,a[0],b[0]) for a,b in zip(rows,rows[1:]) if not options(p,a[0],b[0])
                     and a[0]!=b[0] and None not in (*positions[a[0]],*positions[b[0]])}
            all_gaps.update(missing)
            if len(missing)==1:
                direct.update(missing)
        ranked=sorted(all_gaps,key=lambda t:(-direct[t],-all_gaps[t],t))
        for idx,(p,a,b) in enumerate(ranked[:priority_budget],1):
            paths=[]
            if priority_mode=='endpoint':
                candidates=physical_endpoint_variants(graph,cache,options,positions,p,a,b)
                if {a,b} in ({'LAJ','DNJ'},{'VNP','JGK'},{'NXU','ZAU'}):
                    count['focused_directional_pairs']+=1
                    counts=tuple(len(graph.anchors(*positions[x],p)) for x in (a,b))
                    detail.append({'status':'endpoint_probe','profile':p,'from_id':a,'to_id':b,
                                   'anchor_counts':counts,'archived_directional_candidates':len(candidates)})
                    print(f'probe {a} → {b}, {p}, {counts}, archive candidates {len(candidates)}',flush=True)
                candidates=candidates[:8]
            elif priority_mode=='chain':
                candidates=chain_paths(graph,positions,options,neighbors,p,a,b)
            else:
                candidates=[graph.search(positions[a],positions[b],p,extra_budget=True,single=False,nodes=nodes)
                            for nodes in (False,True)]
            for path in candidates:
                if path and (result:=validate(None,p,path)) and graph.geometry(result[1]) and result not in paths:
                    paths.append(result)
            priority[p,a,b]=paths
            count['priority_searches']+=1
            count['priority_pairs_found']+=bool(paths)
            if idx%20==0:
                print(f'priority {idx}/{min(len(ranked),priority_budget)}, physical routes: {count["priority_pairs_found"]}',flush=True)
        detail.extend({'status':'gap_priority','profile':p,'from_id':a,'to_id':b,'one_gap_trains':direct[p,a,b],
                       'affected_trains':all_gaps[p,a,b],'physical_variants':len(priority.get((p,a,b),[])),
                       'searched':(p,a,b) in priority} for p,a,b in ranked[:max(priority_budget,75)])
    for idx,(key,code,prior,reason,expected) in enumerate(run_rows,1):
        rs=stop_rows[key]
        ev=pick_evidence(rs,evidence.get(code,()))
        count['matched_evidence_pairs'] += len(ev)
        count['matched_evidence_runs'] += bool(ev)
        p = profile_of(code)
        if prior:
            if prior not in already:
                edges = db.execute('select edges from corridor where id=?',(prior,)).fetchone()
                already[prior]=bool(edges and graph.corridor([[tuple(x) for x in json.loads(edges[0])]]))
            count['prior_passed']+=already[prior]
            count['prior_failed']+=not already[prior]
            continue
        times=[t for row in rs for t in row[2:]]
        if len(rs)!=expected or len(rs)<2 or any(t is None for t in times) or any(a>b for a,b in zip(times,times[1:])):
            count['missing_or_conflicting_times']+=1
            continue
        if any('轮渡' in row['via_line'] for row in ev.values()) or any(
                {a[1],b[1]} == {'湛江西','海口'} for a,b in zip(rs,rs[1:])):
            count['unsupported_ferry']+=1
            continue
        pairs=[(a[0],b[0]) for a,b in zip(rs,rs[1:])]
        choices=[options(p,a,b) for a,b in pairs]
        result=solve(graph,choices)
        strategy='continuous_cached_legs'
        if not result and priority:
            choices=[v+priority.get((p,a,b),[]) for v,(a,b) in zip(choices,pairs)]
            result=solve(graph,choices)
            strategy={'chain':'existing_directed_leg_chain','endpoint':'validated_endpoint_variants','graph':'prioritized_gap_search'}[priority_mode]
        if not result and ev and budget:
            # Strictly scoped to the corroborated pair; never substitute an unverified
            # interval, alter station identities, or relax physical constraints.
            for i in ev:
                a,b=pairs[i]
                if (p,a,b) not in extra and budget and a!=b and None not in (*positions[a],*positions[b]):
                    budget-=1
                    count['evidence_searches']+=1
                    enriched=[]
                    path=graph.search(positions[a],positions[b],p,extra_budget=True,single=False)
                    if path and (new:=validate(None,p,path)) and graph.geometry(new[1]):
                        enriched.append(new)
                    extra[p,a,b]=enriched
                choices[i]=choices[i]+extra.get((p,a,b),[])
            result=solve(graph,choices)
            strategy='evidence_scoped_research'
        if not result:
            count['still_missing_pair' if any(not v for v in choices) else 'still_discontinuous']+=1
            if ev:
                detail.append({'run':key,'code':code,'status':'unbound','evidence':list(ev.values()),
                    'remaining':[[rs[i][1],rs[i+1][1]] for i,v in enumerate(choices) if not v]})
            continue
        legs, course=result
        # Before shipping any run, prove every interval has actually usable
        # playback geometry and positive movement time (dwells may be zero).
        geoms=[graph.geometry(y[1]) if y[0] is None else json.loads(db.execute(
                'SELECT points FROM leg WHERE id=?',(y[0],)).fetchone()[0]) for y in legs]
        if not all(len(g)>=2 and g[-1][2]>0 for g in geoms) or any(x[3]>=y[2] for x,y in zip(rs,rs[1:])):
            count['invalid_playback']+=1
            continue
        ids=[]
        for (a,b),(lid,path,score,_),geom in zip(pairs,legs,geoms):
            if lid is None:
                tag='evidence-v1:'+p+':'+digest(path)
                db.execute('INSERT OR IGNORE INTO leg(profile,origin,destination,edges,points) VALUES(?,?,?,?,?)',
                           (tag,a,b,text_json(path),text_json(geom)))
                lid=db.execute('SELECT id FROM leg WHERE profile=? AND origin=? AND destination=?',(tag,a,b)).fetchone()[0]
            ids.append(lid)
        scope=digest(course)
        # The corridor is shared across stop patterns. Keep any existing row,
        # never rewrite its per-run timing or overwrite its source attribution.
        length=sum(graph.edges[e][2]*abs(y-x) for e,_,x,y in course)
        db.execute('INSERT OR IGNORE INTO corridor VALUES(?,?,?,?,?,?,?)',
                   (scope,p,text_json(course),text_json(ids),round(length,1),
                    'automatic_reference','RailScope/OSM · directed whole-run checks'))
        db.execute("UPDATE run SET corridor=?,reason='' WHERE id=? AND corridor IS NULL",(scope,key))
        db.execute('DELETE FROM motion WHERE run=?',(key,))
        for i,lid in enumerate(ids):
            schedule.add_motion(day,key,rs[i][3],rs[i+1][2],lid,0)
            schedule.add_motion(day,key,rs[i][2],rs[i][3],lid,1)
        schedule.add_motion(day,key,rs[-1][2],rs[-1][3],ids[-1],2)
        db.execute('INSERT INTO reference_route_recovery VALUES(?,?,?,?)',
                   (key,day,strategy,text_json({'candidates':list(ev.values()),'ordered_leg_ids':ids,
                                                 'status':'automatic_reference','confidence':'medium'})))
        count['added']+=1
        count['added_evidence_matches']+=bool(ev)
        count[strategy]+=1
        detail.append({'run':key,'code':code,'status':'bound','strategy':strategy,'candidate_pairs':len(ev)})
    return dict(count),detail


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('canonical','dataset','evidence','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--day',required=True)
    p.add_argument('--search-budget',type=int,default=30)
    p.add_argument('--priority-budget',type=int,default=0)
    p.add_argument('--priority-mode',choices=('graph','chain','endpoint'),default='graph')
    args=p.parse_args()
    tmp=args.output.with_suffix('.building.sqlite')
    if args.output.resolve()==args.dataset.resolve() or args.output.exists() or tmp.exists():
        p.error('output must be a new file distinct from dataset')
    ev=load_evidence(args.evidence,args.day)
    with tmp.open('xb'):
        pass
    with closing(read_only(args.dataset)) as source, closing(read_only(args.canonical)) as can, closing(sqlite3.connect(tmp)) as db:
        snapshot=source.execute("SELECT value FROM meta WHERE key='snapshot'").fetchone()[0]
        m=json.loads(args.canonical.with_name('manifest.json').read_text(encoding='utf-8-sig'))
        if m['snapshot']!=snapshot or not can.execute('SELECT 1 FROM source_snapshot WHERE source_sha256=?',
                                                      (m['source_sha256'],)).fetchone():
            raise ValueError('snapshot mismatch')
        source.backup(db)
        db.execute('PRAGMA foreign_keys=ON')
        before=db.execute("SELECT count(*),count(corridor) FROM run WHERE day=? AND record='dated_plan'",(args.day,)).fetchone()
        with db:
            result,detail=rebind(db,can,args.day,ev,max(0,args.search_budget),max(0,args.priority_budget),args.priority_mode)
            after=db.execute("SELECT count(*),count(corridor) FROM run WHERE day=? AND record='dated_plan'",(args.day,)).fetchone()
            assert before[0]==after[0] and before[1]+result.get('added',0)==after[1]
            report=json.loads(db.execute("SELECT value FROM meta WHERE key='report'").fetchone()[0])
            output={'day':args.day,'snapshot':snapshot,'evidence_manifest_sha256':hashlib.sha256(
                (args.evidence/'manifest.json').read_bytes()).hexdigest(),'candidate_pairs':sum(map(len,ev.values())),
                'before':before,'after':after,'checks':result,'details':detail}
            report['whole_run_recovery']={k:v for k,v in output.items() if k!='details'}
            coverage(db,report)
            db.execute("UPDATE meta SET value=? WHERE key='report'",(text_json(report),))
            if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA quick_check').fetchone()!=('ok',):
                raise ValueError('candidate failed database integrity checks')
    if args.output.exists():
        raise ValueError('output appeared during run')
    os.rename(tmp,args.output)
    args.output.with_suffix('.report.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print(text_json({k:v for k,v in output.items() if k!='details'}),flush=True)


if __name__=='__main__':
    main()
