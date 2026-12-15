"""Independent validation of a staged whole-run recovery database."""
import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path
from compile_research import read_only
from research_graph import RailGraph, distance


def validate(base, candidate, graph, day):
    baseline=dict(base.execute("SELECT id,corridor FROM run WHERE day=? AND record='dated_plan'",(day,)))
    current=dict(candidate.execute("SELECT id,corridor FROM run WHERE day=? AND record='dated_plan'",(day,)))
    assert baseline.keys()==current.keys()
    assert all(current[k]==v for k,v in baseline.items() if v)
    recovered={k for k in baseline if not baseline[k] and current[k]}
    tracked={k for k, in candidate.execute('SELECT run FROM reference_route_recovery WHERE as_of=?',(day,))}
    assert recovered=={k for k in tracked if not baseline[k]}
    status=Counter()
    for k in sorted(recovered):
        rc=candidate.execute('SELECT edges,verification FROM corridor WHERE id=?',(current[k],)).fetchone()
        assert rc[1]=='automatic_reference'
        oldstops=base.execute('SELECT * FROM stop WHERE run=? ORDER BY seq',(k,)).fetchall()
        assert oldstops==candidate.execute('SELECT * FROM stop WHERE run=? ORDER BY seq',(k,)).fetchall()
        stops=candidate.execute('''SELECT s.station,s.arrival,s.departure,p.x,p.y
                          FROM stop s JOIN station p ON p.id=s.station WHERE s.run=? ORDER BY seq''',(k,)).fetchall()
        record=json.loads(candidate.execute('SELECT evidence FROM reference_route_recovery WHERE run=?',(k,)).fetchone()[0])
        ids=record['ordered_leg_ids']
        assert len(ids)==len(stops)-1
        parts=[]
        expected=[]
        for i, lid in enumerate(ids):
            a,b=stops[i:i+2]
            origin,dest,edges,points=candidate.execute('SELECT origin,destination,edges,points FROM leg WHERE id=?',(lid,)).fetchone()
            assert (origin,dest)==(a[0],b[0])
            points=json.loads(points)
            assert len(points)>=2 and all(u[2] <= v[2] for u,v in zip(points,points[1:]))
            assert distance(a[3:],points[0][:2]) <= 910 and distance(b[3:],points[-1][:2]) <= 910, (k,lid)
            assert a[2]<b[1]
            parts.append([tuple(x) for x in json.loads(edges)])
            expected.extend([(a[2],b[1],lid,0),(a[1],a[2],lid,1)])
        expected.append((stops[-1][1],stops[-1][2],ids[-1],2))
        want=Counter((q,s,e,l,t) for s,e,l,t in expected if e>s for q in range(s//600,(e-1)//600+1))
        have=Counter(candidate.execute('SELECT bucket,start,end,leg,stationary FROM motion WHERE run=?',(k,)))
        assert want==have, k
        rebuilt=graph.corridor(parts)
        assert rebuilt == [tuple(x) for x in json.loads(rc[0])], k
        status['ordered_stops_and_turns']+=1
        status['playback_spans']+=len(want)
    print(json.dumps({'day':day,'preserved_existing':sum(bool(x) for x in baseline.values()),
                      'new_runs':len(recovered),**status},ensure_ascii=False))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('canonical','baseline','candidate'):
        p.add_argument(n,type=Path)
    p.add_argument('--day',required=True)
    a=p.parse_args()
    with closing(read_only(a.canonical)) as can, closing(read_only(a.baseline)) as base, closing(read_only(a.candidate)) as cand:
        validate(base,cand,RailGraph(can),a.day)


if __name__=='__main__':
    main()
