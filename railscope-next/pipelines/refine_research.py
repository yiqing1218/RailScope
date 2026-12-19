"""Retry unresolved corridors using nearby shared physical switch/track nodes."""
import argparse
import json
import os
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

from compile_research import Schedule, canonical_stations, coverage, digest, read_only, text_json
from research_graph import RailGraph
from compile_history import History, bind_current_rail_display, lifecycle, merge_station_overlay


def repair(db, graph):
    stations = {key:(x,y) for key,x,y in db.execute("SELECT id,x,y FROM station")}
    legs, patterns = {}, {}
    recovered = 0
    schedule = object.__new__(Schedule)
    schedule.out = db

    def pair(a,b,profile):
        key=(profile,a,b)
        if key in legs:
            return legs[key]
        origin,destination=stations[a],stations[b]
        legs[key]=None
        if None in (*origin,*destination):
            return None
        path=graph.search(origin,destination,profile,nodes=True)
        if not path:
            return None
        points=graph.geometry(path)
        if len(points)<2:
            return None
        db.execute("INSERT OR IGNORE INTO leg(profile,origin,destination,edges,points) VALUES(?,?,?,?,?)",
                   (profile+':nodes',a,b,text_json(path),text_json(points)))
        leg_id=db.execute("SELECT id FROM leg WHERE profile=? AND origin=? AND destination=?",
                          (profile+':nodes',a,b)).fetchone()[0]
        legs[key]=(leg_id,path)
        return legs[key]

    unresolved=db.execute("""SELECT id,day,code,reason FROM run
      WHERE corridor IS NULL AND reason IN ('station_track_discontinuity','incomplete_topology')
      ORDER BY reason='incomplete_topology',code,id""").fetchall()
    for i,(key,day,code,_) in enumerate(unresolved,1):
        stops=db.execute("SELECT station,arrival,departure FROM stop WHERE run=? ORDER BY seq",(key,)).fetchall()
        profile='fast' if code.startswith('G') else 'mixed' if code.startswith(('D','C','S')) else 'classic'
        pattern=(profile,tuple(stop[0] for stop in stops))
        if pattern not in patterns:
            parts=[]
            for first,second in zip(stops,stops[1:]):
                leg=pair(first[0],second[0],profile)
                if not leg: break
                parts.append(leg)
            course=graph.corridor([item[1] for item in parts]) if len(parts)==len(stops)-1 else None
            patterns[pattern]=None
            if course:
                scope=digest(course)
                pieces=[item[0] for item in parts]
                length=sum(graph.edges[e][2]*abs(b-a) for e,_,a,b in course)
                db.execute("INSERT OR IGNORE INTO corridor VALUES(?,?,?,?,?,?,?)",
                           (scope,profile,text_json(course),text_json(pieces),round(length,1),
                            'automatic_reference','RailScope/OSM · station node'))
                patterns[pattern]=scope,pieces
        if patterns[pattern]:
            scope,pieces=patterns[pattern]
            db.execute("UPDATE run SET corridor=?,reason='' WHERE id=?",(scope,key))
            for j,part in enumerate(pieces):
                schedule.add_motion(day,key,stops[j][2],stops[j+1][1],part,0)
                schedule.add_motion(day,key,stops[j][1],stops[j][2],part,1)
            schedule.add_motion(day,key,stops[-1][1],stops[-1][2],pieces[-1],2)
            recovered+=1
        if i%1000==0:
            print(f'{i}/{len(unresolved)} · {recovered} additional corridors bound',flush=True)
    return recovered


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('canonical',type=Path)
    parser.add_argument('dataset',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--urban',type=Path,help='Also integrate the explicit present-day station overlay')
    parser.add_argument('--history-only',action='store_true',help='Refresh display geometry without recomputing train paths')
    args=parser.parse_args()
    output=args.output or args.dataset
    temp=output.with_suffix('.refining.sqlite')
    if temp.exists():
        raise SystemExit(f'Existing intermediate database: {temp}')
    with closing(read_only(args.canonical)) as canonical,closing(sqlite3.connect(temp)) as db:
        with closing(read_only(args.dataset)) as source:
            source.backup(db)
        report=json.loads(db.execute("SELECT value FROM meta WHERE key='report'").fetchone()[0])
        if not args.history_only:
            graph=RailGraph(canonical)
            report['refined_routes']=repair(db,graph)
        db.executemany("UPDATE milestone SET status=? WHERE id=?",
                       [(lifecycle(kind),key) for key,kind in db.execute("SELECT id,kind FROM milestone")])
        history=History(db,canonical,None,canonical_stations(canonical),False)
        bind_current_rail_display(db,canonical,history.stations)
        report['history']=history.summary()
        if args.urban:
            with zipfile.ZipFile(args.urban) as urban:
                merge_station_overlay(db,urban)
        coverage(db,report)
        db.execute("UPDATE meta SET value=? WHERE key='report'",(text_json(report),))
        if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute("PRAGMA quick_check").fetchone()!=('ok',):
            raise ValueError('Refined database failed its integrity checks')
        db.commit()
        db.execute("ANALYZE")
        db.commit()
    os.replace(temp,output)
    output.with_suffix('.report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(text_json(report))


if __name__=='__main__':
    main()
