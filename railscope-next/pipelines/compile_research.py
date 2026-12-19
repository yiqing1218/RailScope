"""Compile the three RailScope handoff archives into one indexed read-only dataset."""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from timetable_clock_corrections import corrected_arrival_index

from research_graph import RailGraph, distance


VERSION = 1
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE source(id TEXT PRIMARY KEY,label TEXT,url TEXT,version TEXT);
CREATE TABLE station(id TEXT PRIMARY KEY,name TEXT NOT NULL,rail_id TEXT,x REAL,y REAL,match TEXT NOT NULL);
CREATE TABLE corridor(id TEXT PRIMARY KEY,profile TEXT NOT NULL,edges TEXT NOT NULL,parts TEXT NOT NULL,meters REAL NOT NULL,
                      verification TEXT NOT NULL,source TEXT NOT NULL);
CREATE TABLE leg(id INTEGER PRIMARY KEY,profile TEXT NOT NULL,origin TEXT NOT NULL,destination TEXT NOT NULL,
                 edges TEXT NOT NULL,points TEXT NOT NULL, UNIQUE(profile,origin,destination));
CREATE TABLE run(id TEXT PRIMARY KEY,day TEXT NOT NULL,code TEXT NOT NULL,aliases TEXT,category TEXT,record TEXT NOT NULL,
                origin TEXT NOT NULL,destination TEXT NOT NULL,departure INTEGER,arrival INTEGER,source TEXT,
                corridor TEXT REFERENCES corridor(id),reason TEXT NOT NULL,stop_count INTEGER NOT NULL);
CREATE INDEX run_search ON run(day,record,code,id);
CREATE INDEX run_corridor ON run(day,corridor,code);
CREATE TABLE stop(run TEXT NOT NULL REFERENCES run(id),seq INTEGER NOT NULL,station TEXT NOT NULL REFERENCES station(id),
                 code TEXT,arrival INTEGER,departure INTEGER,evidence TEXT,source TEXT,PRIMARY KEY(run,seq)) WITHOUT ROWID;
CREATE TABLE motion(day TEXT NOT NULL,bucket INTEGER NOT NULL,start INTEGER NOT NULL,end INTEGER NOT NULL,
                   run TEXT NOT NULL REFERENCES run(id),leg INTEGER NOT NULL REFERENCES leg(id),stationary INTEGER NOT NULL);
CREATE INDEX motion_frame ON motion(day,bucket,start,end);
CREATE TABLE line(id TEXT PRIMARY KEY,mode TEXT NOT NULL,city TEXT NOT NULL,name TEXT NOT NULL,class TEXT,
                 status TEXT,origin TEXT,destination TEXT,operator TEXT,color TEXT,source TEXT);
CREATE INDEX line_index ON line(mode,city,name);
CREATE TABLE line_entity(line TEXT NOT NULL REFERENCES line(id),entity TEXT NOT NULL,PRIMARY KEY(line,entity));
CREATE INDEX line_handle ON line_entity(entity,line);
CREATE TABLE section(id TEXT PRIMARY KEY,line TEXT NOT NULL REFERENCES line(id),name TEXT,origin TEXT,destination TEXT,
                     status TEXT,source TEXT,geometry TEXT,geometry_source TEXT);
CREATE INDEX section_line ON section(line);
CREATE TABLE milestone(id INTEGER PRIMARY KEY,line TEXT NOT NULL REFERENCES line(id),section TEXT REFERENCES section(id),
                       date TEXT,precision TEXT,kind TEXT NOT NULL,status TEXT,forecast INTEGER NOT NULL,
                       label TEXT,source TEXT,locator TEXT);
CREATE INDEX milestone_dates ON milestone(line,date,id);
CREATE INDEX milestone_section ON milestone(section,date);
CREATE TABLE profile(line TEXT NOT NULL REFERENCES line(id),section TEXT REFERENCES section(id),
                     date TEXT,label TEXT NOT NULL,value TEXT NOT NULL,source TEXT);
CREATE TABLE line_station(line TEXT NOT NULL REFERENCES line(id),section TEXT REFERENCES section(id),
                          seq INTEGER,name TEXT NOT NULL,x REAL,y REAL,source TEXT);
CREATE INDEX line_station_line ON line_station(line,section,seq);
"""


def rows(archive, name):
    if name not in archive.NameToInfo:
        return []
    with archive.open(name) as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding='utf-8-sig', newline='')))


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)


def text_json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def digest(keys):
    return hashlib.sha256(text_json(keys).encode()).hexdigest()[:32]


def float_or_none(value):
    try:
        return float(value) if value else None
    except ValueError:
        return None


def clock(value):
    if not value:
        return None
    match = re.fullmatch(r'(\d{1,3}):([0-5]\d):([0-5]\d)', value)
    if not match:
        return None
    h, m, s = map(int, match.groups())
    return 3600*h + 60*m + s


def normalized(name):
    return re.sub(r'[\s（）()－—\-·]', '', name).lower()


def station_name(name):
    return normalized(name).removesuffix('站')


@lru_cache(maxsize=10000)
def distance_cache(a, b):
    return distance(a, b)


def canonical_stations(canonical):
    index = defaultdict(list)
    for key, name, x, y in canonical.execute("""
        SELECT e.id,e.name,(g.min_x+g.max_x)/2,(g.min_y+g.max_y)/2
        FROM entity e JOIN geometry g ON g.entity_id=e.id
        WHERE e.kind='station' AND e.class='rail_station' AND e.status IN ('operating','unknown')
    """):
        if name:
            index[station_name(name)].append((key, x, y))
    return index


def match_station(index, name, xy):
    options = index.get(station_name(name), ())
    if xy and options:
        ranked = sorted((distance_cache(xy, (x,y)), key, x, y) for key,x,y in options)
        if len(ranked) and ranked[0][0] <= 2800:
            _, key, x, y = ranked[0]
            return key, *xy, 'name_and_position'
    if not xy and len(options) == 1:
        key,x,y = options[0]
        return key,x,y,'unique_name'
    if xy:
        return None,*xy,'source_position'
    return None,None,None,'unresolved'


def link_schedule_stations(db, canonical):
    """Match dated timetable station codes to nearby same-name map records."""
    index = canonical_stations(canonical)
    db.execute("""CREATE TABLE IF NOT EXISTS station_map_alias(
        station TEXT NOT NULL REFERENCES station(id), entity TEXT NOT NULL,
        PRIMARY KEY(entity,station)) WITHOUT ROWID""")
    db.execute("DELETE FROM station_map_alias")
    stations = db.execute("SELECT id,name,x,y FROM station WHERE x IS NOT NULL AND y IS NOT NULL").fetchall()
    linked = 0
    for key, name, x, y in stations:
        nearest = sorted((distance((x,y),(a,b)), entity,a,b)
                         for entity,a,b in index.get(station_name(name), ()))
        if not nearest or nearest[0][0] > 800:
            continue
        error, entity, a, b = nearest[0]
        if any(gap < error + 150 and distance((a,b),(u,v)) > 350 for gap,_,u,v in nearest[1:]):
            continue
        db.execute("UPDATE station SET rail_id=?,match='name_and_position' WHERE id=?", (entity,key))
        db.executemany("INSERT INTO station_map_alias VALUES(?,?)",
                       [(key, candidate) for _,candidate,u,v in nearest if distance((a,b),(u,v)) <= 300])
        linked += 1
    return linked


def source_id(prefix, ids):
    key = (ids or '').split('|')[0]
    return prefix + key if key else None


def import_sources(out, archive, filename, prefix, group):
    for row in rows(archive, filename):
        level = row.get('来源级别', '')
        suffix = ' · ' + level if level else ''
        out.execute("INSERT OR IGNORE INTO source VALUES(?,?,?,?)", (
            source_id(prefix,row['source_id']), (row.get('标题') or row.get('资料名称') or row.get('provider') or group)+suffix,
            row.get('原文URL') or row.get('URL') or row.get('url') or '',
            row.get('发布日期') or row.get('version') or row.get('整理日期') or '',
        ))


class Schedule:
    def __init__(self, out, canonical, archive=None, sample=None, reuse=False):
        self.out = out
        self.station_index = canonical_stations(canonical) if archive else {}
        self.graph = RailGraph(canonical)
        self.archive = archive
        self.sample = sample
        self.reuse = reuse
        self.search_missing = True
        self.stations = {}
        self.patterns = {}
        self.pairs = {}
        self.report = Counter()

    def station(self, key, name, source):
        key = key or 'name:'+name
        if key in self.stations:
            return key
        x,y = float_or_none(source.get('longitude')),float_or_none(source.get('latitude'))
        xy = (x,y) if x is not None and y is not None and 73<=x<=136 and 17<=y<=55 else None
        match = match_station(self.station_index,name,xy)
        self.stations[key] = match
        self.out.execute("INSERT INTO station VALUES(?,?,?,?,?,?)",(key,name,*match))
        return key

    def pair(self, a, b, profile, direction=None):
        key = (profile,a,b,direction)
        if key in self.pairs:
            return self.pairs[key]
        self.pairs[key] = None
        origin,destination = self.stations[a][1:3],self.stations[b][1:3]
        if None in (*origin,*destination) or a==b:
            return None
        profile_key = profile if direction is None else profile+('+' if direction[1] else '-')+direction[0]
        key_profile = 'turns-v1:' + profile_key
        if self.reuse:
            # A valid archived leg already attaches to these exact station
            # references. Reuse it before performing another graph search.
            rows = self.out.execute("""SELECT id,edges FROM leg WHERE profile IN (?,?)
                AND origin=? AND destination=? ORDER BY (profile=?) DESC""",
                (key_profile, profile_key, a, b, key_profile))
            for row in rows:
                leg, edges = row
                course = [tuple(edge) for edge in json.loads(edges)]
                if course and (not direction or course[0][:2] == direction) and self.graph.corridor([course]):
                    self.pairs[key] = (leg, course)
                    return self.pairs[key]
        if not self.search_missing:
            return None
        path = self.graph.search(origin,destination,profile,departure=direction)
        if not path:
            path = self.graph.search(origin,destination,profile,single=False,departure=direction)
        if not path:
            self.report['unresolved_pairs'] += 1
            return None
        geometry = self.graph.geometry(path)
        if len(geometry)<2:
            return None
        leg = self.out.execute("""
            INSERT INTO leg(profile,origin,destination,edges,points) VALUES(?,?,?,?,?)
            ON CONFLICT(profile,origin,destination) DO UPDATE SET edges=excluded.edges,points=excluded.points
            RETURNING id""", (key_profile, a, b, text_json(path), text_json(geometry))).fetchone()[0]
        self.pairs[key] = (leg,path)
        return self.pairs[key]

    def path(self, stations, profile):
        pattern = (profile,tuple(stations))
        if pattern in self.patterns:
            return self.patterns[pattern]
        pairs=[]
        for a,b in zip(stations,stations[1:]):
            pair=self.pair(a,b,profile)
            if pairs and pairs[-1] and pair:
                prior,following=pairs[-1][1][-1],pair[1][0]
                if prior[:2]!=following[:2]:
                    retry=self.pair(a,b,profile,prior[:2])
                    if retry:
                        pair=retry
            pairs.append(pair)
        course = self.graph.corridor([pair[1] if pair else None for pair in pairs])
        if not course:
            reason = 'incomplete_topology' if any(pair is None for pair in pairs) else 'station_track_discontinuity'
            self.patterns[pattern] = (None, [], reason)
            return self.patterns[pattern]
        key = digest(course)
        length = sum(self.graph.edges[e][2]*abs(b-a) for e,_,a,b in course)
        parts = [pair[0] for pair in pairs]
        self.out.execute("""INSERT INTO corridor VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET parts=excluded.parts,source=excluded.source""",
            (key,profile,text_json(course),text_json(parts),round(length,1),
             'automatic_reference','RailScope/OSM · continuous turns v1'))
        self.patterns[pattern] = (key,parts,'')
        return self.patterns[pattern]

    def build(self):
        files = sorted(n for n in self.archive.namelist() if n.endswith('/runs.csv'))
        if self.sample:
            files = [n for n in files if '/other_dates/' not in n]
        for filename in files:
            base = filename.removesuffix('runs.csv')
            directory = {r['station_id']:r for r in rows(self.archive,base+'stations.csv')}
            import_sources(self.out,self.archive,base+'sources.csv','plan:','时刻来源')
            runs = rows(self.archive,filename)
            if self.sample:
                dated = sorted((r for r in runs if r['record_kind']=='dated_plan'),key=lambda r:(r['train_code'],r['run_id']))
                runs = [dated[i*len(dated)//self.sample] for i in range(self.sample)]
            grouped = defaultdict(list)
            ids = {r['run_id'] for r in runs}
            for record in rows(self.archive,base+'stops.csv'):
                if record['run_id'] in ids:
                    grouped[record['run_id']].append(record)
            for i, run in enumerate(runs,1):
                self.add_run(run,grouped[run['run_id']],directory)
                if i%500 == 0:
                    print(run['service_date'], i, dict(self.report), flush=True)

    def add_run(self, run, raw_stops, directory):
        values = sorted(raw_stops,key=lambda r:int(r['stop_sequence'] or 0))
        key, day, code = run['run_id'],run['service_date'],run['train_code'] or run['train_aliases']
        stops = []
        for i,row in enumerate(values):
            name = row['station_name'] or directory.get(row['station_id'],{}).get('station_name') or '来源无站名'
            station = self.station(row['station_id'],name,directory.get(row['station_id'],{}))
            stops.append((key,i,station,row['reported_train_code'] or code,clock(row['arrival_gtfs']),
                          clock(row['departure_gtfs']),row['evidence_kind'],source_id('plan:',row['source_id'])))
        correction = corrected_arrival_index(key,[(src["station_id"], st[4], st[5]) for src, st in zip(values, stops, strict=True)])
        if correction:
            i, at = correction
            st = stops[i]
            stops[i] = (*st[:4], at, *st[5:])
        times = [x for stop in stops for x in stop[4:6] if x is not None]
        reason = 'no_timetable'
        corridor,parts = None,[]
        record = run['record_kind']
        if record=='dated_plan' and len(stops)>=2:
            if not times or len(times)!=2*len(stops) or any(a>b for a,b in zip(times,times[1:])):
                reason = 'source_time_conflict'
            else:
                profile = 'fast' if code.startswith('G') else 'mixed' if code.startswith(('D','C','S')) else 'classic'
                corridor,parts,reason = self.path([s[2] for s in stops],profile)
        self.out.execute("INSERT INTO run VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            key,day,code,run['train_aliases'],run['category'],record,run['origin_name'],run['destination_name'],
            times[0] if times else None,times[-1] if times else None,source_id('plan:',run['source_id']),corridor,reason,len(stops)))
        self.out.executemany("INSERT INTO stop VALUES(?,?,?,?,?,?,?,?)",stops)
        if corridor:
            for i, part in enumerate(parts):
                self.add_motion(day,key,stops[i][5],stops[i+1][4],part,0)
                self.add_motion(day,key,stops[i][4],stops[i][5],part,1)
            self.add_motion(day,key,stops[-1][4],stops[-1][5],parts[-1],2)
        self.report[reason or 'bound']+=1
        self.report['runs']+=1
        self.report['stops']+=len(stops)

    def add_motion(self, day, run, start, end, leg, stationary):
        if start >= end:
            return
        self.out.executemany("INSERT INTO motion VALUES(?,?,?,?,?,?,?)",
          ((day,bucket,start,end,run,leg,stationary) for bucket in range(start//600,(end-1)//600+1)))


def coverage(out, report):
    report['operating_days']=[{'day':day,'runs':runs,'bound':bound} for day,runs,bound in
       out.execute("SELECT day,count(*),sum(corridor IS NOT NULL) FROM run WHERE record='dated_plan' GROUP BY day")]
    report['archive_cities']=out.execute("SELECT count(DISTINCT city) FROM line WHERE mode='metro'").fetchone()[0]
    report['overlay_stations']=out.execute(
       "SELECT count(*) FROM line_station WHERE source='urban:current-overlay'").fetchone()[0]
    report['routing_final']={reason or 'bound':count for reason,count in
       out.execute("SELECT reason,count(*) FROM run GROUP BY reason")}
    report['display_ready_sections']={mode:count for mode,count in out.execute("""
        SELECT l.mode,count(DISTINCT s.id) FROM line l JOIN section s ON s.line=l.id
        JOIN milestone m ON m.section=s.id WHERE s.geometry IS NOT NULL AND m.date IS NOT NULL
        AND m.status IS NOT NULL AND m.forecast=0 GROUP BY l.mode""")}


def main():
    from compile_history import History

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canonical',required=True,type=Path,help='Path to immutable canonical.sqlite')
    parser.add_argument('--schedule',required=True,type=Path)
    parser.add_argument('--urban',required=True,type=Path)
    parser.add_argument('--rail',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--sample',type=int,default=0,help='Use n evenly distributed dated runs and representative history records')
    options=parser.parse_args()
    start=time.monotonic()
    options.output.parent.mkdir(parents=True,exist_ok=True)
    temp=options.output.with_suffix('.building.sqlite')
    if temp.exists():
        raise SystemExit(f'Existing intermediate database: {temp}')
    with read_only(options.canonical) as canonical, sqlite3.connect(temp) as out, zipfile.ZipFile(options.schedule) as plan, \
            zipfile.ZipFile(options.urban) as urban, zipfile.ZipFile(options.rail) as rail:
        out.executescript(SCHEMA)
        manifest=json.loads(options.canonical.with_name('manifest.json').read_text(encoding='utf-8-sig'))
        for key,value in {'schema':VERSION,'snapshot':manifest['snapshot'],'sample':options.sample,
                          'schedule':options.schedule.name,'urban':options.urban.name,'rail':options.rail.name}.items():
            out.execute("INSERT INTO meta VALUES(?,?)",(key,str(value)))
        schedule=Schedule(out,canonical,plan,options.sample)
        schedule.build()
        history=History(out,canonical,schedule.graph,schedule.station_index,options.sample)
        history.urban(urban)
        history.rail(rail)
        report={'timetable':dict(schedule.report),'history':history.summary(),'seconds':round(time.monotonic()-start,2)}
        coverage(out,report)
        out.execute("INSERT INTO meta VALUES(?,?)",('report',text_json(report)))
        if not options.sample and manifest["snapshot"].startswith("china-osm-"):
            from expand_history import expand
            report = expand(out,canonical,manifest)
        if out.execute("PRAGMA foreign_key_check").fetchone() or out.execute("PRAGMA quick_check").fetchone()!=('ok',):
            raise ValueError('Compiled database failed its integrity checks')
        out.commit()
        out.execute("ANALYZE")
    out.close()
    canonical.close()
    os.replace(temp,options.output)
    options.output.with_suffix('.report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
