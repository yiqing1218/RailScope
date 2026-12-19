"""Rebuild display-only history layers from the national infrastructure snapshot."""

import argparse
import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from heapq import heappop, heappush
from pathlib import Path

from shapely import from_wkb
from shapely.geometry import Point
from shapely.ops import linemerge, substring
from shapely.strtree import STRtree

from compile_history import (
    History,
    rail_name,
    urban_name,
    endpoint_matches,
    endpoint_names,
    evidence_date,
)
from compile_research import coverage, digest, link_schedule_stations, read_only, station_name, text_json
from history_evidence import import_evidence, write_gaps
from research_graph import distance

CUT_SOURCE = 'RailScope / OSM · 现状成员按端点裁切'
SERVICE_SOURCE = 'RailScope / OSM · 现状客运关系的轨道成员'

def geometry(parts):
    paths = []
    for part in parts:
        if part.length == 0:
            continue
        pts = [[round(x, 6), round(y, 6)] for x, y, *_ in part.simplify(0.00023).coords]
        if len(pts) >= 2:
            paths.append(pts)
    if not paths:
        return None
    if len(paths) == 1:
        return text_json({"type": "LineString", "coordinates": paths[0]})
    return text_json({"type": "MultiLineString", "coordinates": paths})


def trails(shapes):
    if not shapes:
        return []
    merged = linemerge(shapes)
    return [merged] if merged.geom_type == "LineString" else list(merged.geoms)


class DisplayRoute:
    """Search only in a line's member geometry. Never draw across a gap."""

    def __init__(self, shapes, metro):
        self.parts = trails(shapes)
        self.tree = STRtree(self.parts)
        self.tolerance = 360 if metro else 1600
        self.ends = [Point(part.coords[i]) for part in self.parts for i in (0, -1)]
        self.links = defaultdict(list)
        gap = 70 if metro else 200
        tree = STRtree(self.ends)
        for i, pt in enumerate(self.ends):
            for j in tree.query(pt, predicate="dwithin", distance=gap / 50000):
                j = int(j)
                if i // 2 == j // 2:
                    continue
                error = distance((pt.x, pt.y), (self.ends[j].x, self.ends[j].y))
                if error <= gap:
                    self.links[i].append((j, error * 8 + 1))

    def hits(self, places):
        candidates = []
        for xy in places:
            point = Point(xy)
            for idx in self.tree.query(
                point, predicate="dwithin", distance=self.tolerance / 50000
            ):
                part = self.parts[idx]
                offset = part.project(point)
                at = part.interpolate(offset)
                error = distance(xy, (at.x, at.y))
                if error <= self.tolerance:
                    candidates.append((error, int(idx), offset, xy))
        candidates.sort()
        if not candidates:
            return []
        if any(
            err < candidates[0][0] + 80 and distance(xy, candidates[0][3]) > 2000
            for err, _, _, xy in candidates[1:]
        ):
            return []
        return candidates[:12]

    def path(self, start, end):
        starts, ends = self.hits(start), self.hits(end)
        if not starts or not ends:
            return []
        targets = defaultdict(list)
        costs, previous, queue = {}, {}, []
        best, route = float("inf"), []

        def push(node, cost, parent, part):
            if cost < costs.get(node, float("inf")):
                costs[node] = cost
                previous[node] = parent, part
                heappush(queue, (cost, node))

        for error, i, pos, _ in starts:
            for side, offset in enumerate([0.0, self.parts[i].length]):
                push(
                    2 * i + side,
                    error * 4 + abs(pos - offset) * 100000,
                    None,
                    (i, pos, offset),
                )
        for error, i, pos, _ in ends:
            for side, offset in enumerate([0.0, self.parts[i].length]):
                targets[2 * i + side].append(
                    (error * 4 + abs(pos - offset) * 100000, (i, offset, pos))
                )
            for initial, j, x, _ in starts:
                cost = (initial + error) * 4 + abs(x - pos) * 100000
                if j == i and cost < best:
                    best, route = cost, [(i, x, pos)]
        while queue:
            cost, node = heappop(queue)
            if cost != costs[node] or cost >= best:
                continue
            for extra, tail in targets[node]:
                if cost + extra < best:
                    best = cost + extra
                    path, step = [tail], node
                    while step is not None:
                        step, segment = previous[step]
                        if segment:
                            path.append(segment)
                    route = path[::-1]
            i = node // 2
            length = self.parts[i].length
            push(
                node ^ 1,
                cost + length * 100000,
                node,
                (i, length, 0.0) if node % 2 else (i, 0.0, length),
            )
            for neighbor, gap in self.links[node]:
                push(neighbor, cost + gap, node, None)
        straight = distance(starts[0][3], ends[0][3])
        length = sum(abs(x - y) * 100000 for _, x, y in route)
        if straight < 300 or length < 0.65 * straight or length > 3 * straight + 3500:
            return []
        return [
            substring(self.parts[i], x, y) for i, x, y in route if abs(x - y) > 1e-8
        ]


def current_members(canonical, entities, metro, city='', name=''):
    shapes = {}
    suburban = city == '上海' and name == '金山铁路'
    if suburban:
        entities = [r[0] for r in canonical.execute("""SELECT id FROM entity WHERE kind='line' AND class='train'
          AND name IN ('金山铁路：上海南 -> 金山卫','金山铁路：金山卫 -> 上海南')""")]
    for entity in entities:
        for key, wkb in canonical.execute(
            """
            SELECT e.id,g.wgs84_wkb FROM line_member m CROSS JOIN entity e ON e.id=m.member_id
            CROSS JOIN geometry g ON g.entity_id=e.id CROSS JOIN source_object o ON o.ref=e.source_ref
            WHERE m.line_id=? AND e.kind=? AND e.status='operating'
            AND coalesce(json_extract(o.tags,'$.service'),'')=''""",
            (entity, "metro" if metro and not suburban else "rail"),
        ):
            if wkb and key not in shapes:
                shape = from_wkb(wkb)
                if shape.geom_type == "LineString" and shape.length:
                    shapes[key] = shape
    if city == '上海' and name in ('市域机场线', '磁浮线', '金山铁路'):
        names = {'市域机场线': ['市域铁机场联络线', '市域机场联络线', '市域机场线'],
                 '磁浮线': ['上海磁浮示范运营线'], '金山铁路': ['金山铁路', '金山铁路支线']}[name]
        placeholders = ','.join('?' for _ in names)
        for key, wkb in canonical.execute(f"""SELECT e.id,g.wgs84_wkb FROM spatial s
            CROSS JOIN geometry g ON g.rowid=s.rowid JOIN entity e ON e.id=g.entity_id
            JOIN source_object o ON o.ref=e.source_ref
            WHERE s.max_x>=120.6 AND s.min_x<=122.3 AND s.max_y>=30.5 AND s.min_y<=31.9
              AND e.kind IN ('rail','metro') AND e.name IN ({placeholders})
              AND (e.status='operating' OR (e.status='unknown' AND e.class='monorail'))
              AND coalesce(json_extract(o.tags,'$.service'),'')=''""", names):
            shape = from_wkb(wkb)
            if shape.geom_type == 'LineString' and shape.length:
                shapes.setdefault(key, shape)
    return shapes


def add_context(db, canonical, snapshot):
    """Independent current context. No historical opening is inferred."""
    db.execute("""CREATE TABLE IF NOT EXISTS line_context(
      line TEXT PRIMARY KEY REFERENCES line(id), geometry TEXT NOT NULL,
      snapshot TEXT NOT NULL, source TEXT NOT NULL, verification_status TEXT NOT NULL)""")
    db.execute("DELETE FROM line_context")
    for line, mode, city, name in db.execute("""
        SELECT l.id,l.mode,l.city,l.name FROM line l
        WHERE EXISTS(SELECT 1 FROM line_entity x WHERE x.line=l.id)
          OR (l.city='上海' AND l.name IN ('市域机场线','磁浮线','金山铁路')) ORDER BY l.id"""):
        entities = [
            row[0]
            for row in db.execute(
                "SELECT entity FROM line_entity WHERE line=? ORDER BY entity", (line,)
            )
        ]
        if mode == "rail" and len(entities) > 1:
            continue
        shapes = current_members(canonical, entities, mode == "metro", city, name)
        if geom := geometry(trails(list(shapes.values()))):
            db.execute(
                "INSERT INTO line_context VALUES(?,?,?,?,?)",
                (line, geom, snapshot, "OSM / line_member", "automatic_reference"),
            )
    return dict(
        db.execute(
            "SELECT l.mode,count(*) FROM line_context c JOIN line l ON l.id=c.line GROUP BY l.mode"
        )
    )


def fill_line_metadata(db, canonical):
    """Fill missing archive metadata from consistent, linked map relations."""
    for (line,) in db.execute("SELECT DISTINCT line FROM line_entity ORDER BY line"):
        tag_sets = []
        for (entity,) in db.execute("SELECT entity FROM line_entity WHERE line=?", (line,)):
            row = canonical.execute(
                "SELECT o.tags FROM entity e JOIN source_object o ON o.ref=e.source_ref WHERE e.id=?",
                (entity,),
            ).fetchone()
            if row:
                tag_sets.append(json.loads(row[0]))
        colors, operators, termini = set(), set(), set()
        for tags in tag_sets:
            if re.fullmatch(r"#[\da-fA-F]{6}", tags.get("colour") or ""):
                colors.add(tags["colour"].lower())
            if isinstance(tags.get("operator"), str) and tags["operator"].strip():
                operators.add(tags["operator"].strip())
            a, b = tags.get("from"), tags.get("to")
            if isinstance(a, str) and isinstance(b, str) and a and b:
                termini.add(tuple(sorted((a, b))))
        color = next(iter(colors)) if len(colors) == 1 else None
        operator = next(iter(operators)) if len(operators) == 1 else None
        a, b = next(iter(termini)) if len(termini) == 1 else (None, None)
        db.execute("""UPDATE line
            SET color=coalesce(nullif(color,''),?),operator=coalesce(nullif(operator,''),?),
                origin=CASE WHEN coalesce(origin,'')='' AND coalesce(destination,'')='' THEN ? ELSE origin END,
                destination=CASE WHEN coalesce(origin,'')='' AND coalesce(destination,'')='' THEN ? ELSE destination END
            WHERE id=?""", (color, operator, a, b, line))


def bind_sections(db, canonical):
    stations = defaultdict(list)
    for name, kind, x, y in canonical.execute("""
        SELECT e.name,e.class,(g.min_x+g.max_x)/2,(g.min_y+g.max_y)/2
        FROM entity e CROSS JOIN geometry g ON g.entity_id=e.id WHERE e.kind='station'"""):
        stations[kind, station_name(name)].append((x, y))
    lines = defaultdict(list)
    for line, section, a, b, mode, caption, city, name in db.execute("""
        SELECT l.id,s.id,s.origin,s.destination,l.mode,s.name,l.city,l.name FROM section s JOIN line l ON l.id=s.line
        WHERE s.geometry IS NULL AND s.origin<>'' AND s.destination<>''
        AND EXISTS (SELECT 1 FROM milestone m WHERE m.section=s.id AND m.date IS NOT NULL
                    AND m.status IS NOT NULL AND m.forecast=0)"""):
        lines[line].append((section, a, b, mode, caption, city, name))
    for line, sections in lines.items():
        metro = sections[0][3] == "metro"
        entities = [
            e
            for (e,) in db.execute(
                "SELECT entity FROM line_entity WHERE line=? ORDER BY entity", (line,)
            )
        ]
        if not metro and len(entities) > 1:
            continue
        city, name = sections[0][5:7]
        shapes = current_members(canonical, entities, metro, city, name)
        if not shapes:
            continue
        raw = canonical.execute(
            """SELECT o.tags FROM entity e CROSS JOIN source_object o
                                    ON o.ref=e.source_ref WHERE e.id=?""",
            (entities[0],),
        ).fetchone() if entities else None
        tags = json.loads(raw[0]) if raw else {}
        left, right = endpoint_names(tags.get("from")), endpoint_names(tags.get("to"))
        suburban = city == '上海' and name == '金山铁路'
        graph = DisplayRoute(list(shapes.values()), metro and not suburban)
        kind = "metro_station" if metro else "rail_station"
        aliases = {'国家会展中心':['徐泾东'], '蟠祥路·国家会计学院':['蟠祥路','蟠祥路国家会计学院'],
                   '浦东1号2号航站楼':['浦东国际机场','浦东机场1号2号航站楼','浦东机场'],
                   '上海松江站':['松江南站'], '沈杜公路':['航天博物馆'],
                   '龙阳路':['磁浮龙阳路','龙阳路磁浮'], '虹桥2号航站楼':['虹桥机场2号航站楼']}
        def positions(place):
            places = [place]+(aliases.get(place, []) if city == '上海' else [])
            kinds = [kind,'rail_station'] if city == '上海' and name in ('市域机场线','磁浮线','金山铁路') else [kind]
            return [point for value in places for cls in kinds for point in stations[cls, station_name(value)]]

        for key, a, b, mode, caption, _, _ in sections:
            if re.search("待核|待复核|争议|无法定位", caption or ""):
                continue
            origin, dest = endpoint_names(a), endpoint_names(b)
            exact = (
                endpoint_matches(origin, left)
                and endpoint_matches(dest, right)
                or endpoint_matches(origin, right)
                and endpoint_matches(dest, left)
            )
            starts, ends = positions(a), positions(b)
            parts = graph.path(starts, ends)
            source = CUT_SOURCE
            if not parts and suburban and graph.hits(starts) and graph.hits(ends):
                # Both named termini are supported by the explicit service
                # relations. Keep their disconnected pieces as display geometry.
                parts, source = graph.parts, SERVICE_SOURCE
            if not parts and exact and not metro:
                parts = graph.parts
            if geom := geometry(parts):
                db.execute(
                    "UPDATE section SET geometry=?,geometry_source=? WHERE id=?",
                    (geom, source, key),
                )


def add_snapshot_dates(db, canonical, snapshot):
    """Only operating, dated main tracks with an identifiable line get a layer."""
    ref = "snapshot-dates:" + snapshot
    db.execute(
        "INSERT OR IGNORE INTO source VALUES(?,?,?,?)",
        (
            ref,
            "OpenStreetMap · 轨段启用日期",
            "https://wiki.openstreetmap.org/wiki/Key:start_date",
            snapshot,
        ),
    )
    month = re.search(r"20\d{4}", snapshot).group()
    names, aliases = defaultdict(set), defaultdict(set)

    def identity(mode, city, name):
        if mode == "metro":
            return mode, city, urban_name(name, city)
        return mode, rail_name(name.replace("客专线", "客专"))

    for item in db.execute("SELECT id,city,name,mode FROM line"):
        line, city, name, mode = item
        names[identity(mode, city, name)].add(item)
    mapped = {
        r[0]
        for r in db.execute(
            "SELECT DISTINCT line FROM section WHERE geometry IS NOT NULL"
        )
    }
    for line, entity, city, name, mode in db.execute("""
        SELECT l.id,x.entity,l.city,l.name,l.mode FROM line l JOIN line_entity x ON x.line=l.id"""):
        aliases[entity].add((line, city, name, mode))
    members = defaultdict(set)
    for entity, key in canonical.execute("SELECT line_id,member_id FROM line_member"):
        if entity in aliases:
            members[key].update(aliases[entity])
    grouped = defaultdict(list)
    for key, mode, name, date, wkb in canonical.execute("""
        SELECT e.id,e.kind,e.name,json_extract(o.tags,'$.start_date'),g.wgs84_wkb
        FROM entity e CROSS JOIN source_object o ON o.ref=e.source_ref
        CROSS JOIN geometry g ON g.entity_id=e.id
        WHERE e.kind IN ('rail','metro') AND e.status='operating'
        AND e.class NOT IN ('yard','siding','spur','crossover')
        AND o.tags LIKE '%"start_date"%' AND coalesce(json_extract(o.tags,'$.service'),'')=''
        ORDER BY e.id"""):
        when, precision = evidence_date(str(date))
        if not when or when.replace("-", "")[:6] > month or not wkb:
            continue
        references = {item for item in members.get(key, ()) if item[3] == mode}
        if references:
            if len(references) != 1:
                continue
            line, city, title, _ = next(iter(references))
            if line in mapped:
                continue
        else:
            if not re.fullmatch(
                r"[\u3400-\u9fffA-Za-z0-9]{2,22}(?:铁路|高铁|客专|线)", name or ""
            ):
                continue
            if "地铁" in name:
                mode = "metro"
            if mode == "metro" and not re.search("地铁|轨道交通|轻轨|有轨电车", name):
                continue
            if re.search(
                "联络|专用|牵出|存车|停车|动车所|发车线|货场|疏解|到发|车场|渡线|上行|下行",
                name,
            ):
                continue
            title = name
            city = (
                re.split("地铁|轨道交通|轻轨|有轨电车", name)[0]
                if mode == "metro"
                else "全国"
            )
            if mode == "metro" and len(city) < 2:
                continue
            alias = identity(mode, city, title)
            matches = names[alias]
            if len(matches) > 1:
                continue
            if matches:
                line, city, title, _ = next(iter(matches))
                if line in mapped:
                    continue
            else:
                line = "osmdate:" + digest(list(alias))
                matches.add((line, city, title, mode))
        shape = from_wkb(wkb)
        if shape.geom_type == "LineString" and shape.length:
            grouped[line, mode, city, title, when, precision].append(shape)
    for (line, mode, city, title, date, precision), shapes in grouped.items():
        if sum(s.length for s in shapes) < 0.003:
            continue
        geom = geometry(trails(shapes))
        if not geom:
            continue
        section = "trackdate:" + digest([line, date])
        db.execute(
            "INSERT OR IGNORE INTO line VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                line,
                mode,
                city,
                title,
                "快照轨段",
                "operating",
                None,
                None,
                None,
                None,
                ref,
            ),
        )
        db.execute(
            "INSERT INTO section VALUES(?,?,?,?,?,?,?,?,?)",
            (
                section,
                line,
                "快照中标有启用日期的轨段",
                None,
                None,
                "operating",
                ref,
                geom,
                "OSM · 轨段日期参考",
            ),
        )
        db.execute(
            """INSERT INTO milestone(line,section,date,precision,kind,status,forecast,label,source,locator)
                    VALUES(?,?,?,?,?,'operating',0,?,?,?)""",
            (
                line,
                section,
                date,
                precision,
                "轨段启用",
                "现状轨道参考",
                ref,
                "start_date",
            ),
        )


def expand(db, canonical, manifest, sample=None):
    snapshot = db.execute("SELECT value FROM meta WHERE key='snapshot'").fetchone()[0]
    if (
        manifest["snapshot"] != snapshot
        or not canonical.execute(
            "SELECT 1 FROM source_snapshot WHERE source_sha256=?",
            (manifest["source_sha256"],),
        ).fetchone()
    ):
        raise ValueError("Snapshot mismatch")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='line_context'").fetchone():
        db.execute("DELETE FROM line_context")
    db.execute("DELETE FROM milestone WHERE source LIKE 'snapshot-dates:%'")
    db.execute("DELETE FROM section WHERE source LIKE 'snapshot-dates:%'")
    db.execute("DELETE FROM line WHERE source LIKE 'snapshot-dates:%'")
    db.execute(
        "UPDATE section SET geometry=NULL, geometry_source=NULL WHERE geometry_source IN (?,?)",
        (CUT_SOURCE, SERVICE_SOURCE),
    )
    evidence = import_evidence(db, Path(__file__).with_name('history_evidence.json'), sample)
    fill_line_metadata(db, canonical)
    bind_sections(db, canonical)
    print("Section endpoints matched", flush=True)
    if sample is None:
        add_snapshot_dates(db, canonical, snapshot)
    report = json.loads(
        db.execute("SELECT value FROM meta WHERE key='report'").fetchone()[0]
    )
    report["schedule_station_links"] = link_schedule_stations(db, canonical)
    report["context_only"] = add_context(db, canonical, snapshot)
    report['public_evidence'] = evidence
    report["history"] = History(db, canonical, None, {}, False).summary()
    coverage(db, report)
    db.execute("UPDATE meta SET value=? WHERE key='report'", (text_json(report),))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("canonical", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument('--sample', type=int)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.sample is not None and not args.output:
        parser.error('--sample requires --output')
    output = args.output or args.dataset
    temp = output.with_suffix(".expanding.sqlite")
    if temp.exists():
        raise SystemExit(f"Intermediate file already exists: {temp}")
    with (
        closing(read_only(args.canonical)) as canonical,
        closing(sqlite3.connect(temp)) as db,
    ):
        with closing(read_only(args.dataset)) as original:
            original.backup(db)
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            report = expand(
                db,
                canonical,
                json.loads(
                    args.canonical.with_name("manifest.json").read_text(
                        encoding="utf-8-sig"
                    )
                ),
                args.sample,
            )
            report['history_gaps'] = write_gaps(db, output.with_suffix('.gaps.csv'))
            db.execute("UPDATE meta SET value=? WHERE key='report'", (text_json(report),))
            if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute(
                "PRAGMA quick_check"
            ).fetchone() != ("ok",):
                raise ValueError("History integrity check failed")
    os.replace(temp, output)
    output.with_suffix(".report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(text_json(report))


if __name__ == "__main__":
    main()
