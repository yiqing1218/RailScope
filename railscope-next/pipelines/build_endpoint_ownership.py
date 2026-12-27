"""Materialize source-proven station and line-office rail endpoints for one pack.

Only exact source identity and stop_area membership become unconditional owners.
Audited directed turns remain conditional on their signed incoming/outgoing pair.
"""
import argparse
import json
import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE place_endpoint(
 place_id TEXT NOT NULL,node_id TEXT NOT NULL,evidence TEXT NOT NULL,
 PRIMARY KEY(place_id,node_id)) WITHOUT ROWID;
CREATE INDEX endpoint_place_node ON place_endpoint(node_id);
CREATE TABLE signed_endpoint(
 place_id TEXT NOT NULL,node_id TEXT NOT NULL,in_edge TEXT NOT NULL,in_forward INTEGER NOT NULL,
 out_edge TEXT NOT NULL,out_forward INTEGER NOT NULL,relation TEXT NOT NULL,evidence TEXT NOT NULL,
 PRIMARY KEY(node_id,in_edge,in_forward,out_edge,out_forward)) WITHOUT ROWID;
CREATE INDEX signed_endpoint_place ON signed_endpoint(place_id,node_id);
CREATE TABLE ownership_conflict(node_id TEXT PRIMARY KEY,candidates TEXT NOT NULL) WITHOUT ROWID;
"""
OWNER = """(e.kind='station' AND e.class='rail_station' OR
 e.kind='facility' AND instr(e.name,'线路所')>0 AND
 e.class IN ('junction','crossover','spur_junction','signal_box'))
 AND e.status NOT IN ('planned','construction','disused') AND e.name<>''"""


def build(pack: Path, junctions: Path, output: Path):
    manifest = json.loads((pack / 'manifest.json').read_text(encoding='utf-8'))
    scope = manifest['snapshot'] + ':' + manifest['files']['canonical.sqlite']
    if output.exists():
        raise FileExistsError(output)
    canonical = sqlite3.connect(f"file:{(pack / 'canonical.sqlite').as_posix()}?mode=ro", uri=True)
    canonical.executescript("""CREATE TEMP TABLE rail_nodes AS
        SELECT source_ref,id FROM node WHERE network='rail';
        CREATE INDEX rail_nodes_source ON rail_nodes(source_ref);""")
    names = sqlite3.connect(f"file:{junctions.as_posix()}?mode=ro", uri=True) if junctions.exists() else None
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(output) as result:
            result.executescript(SCHEMA)
            result.execute("INSERT INTO metadata VALUES('scope',?)", (scope,))
            candidates = {}
            direct = canonical.execute(f"""
                SELECT e.id,n.id FROM rail_nodes n JOIN entity e ON e.source_ref=n.source_ref
                WHERE {OWNER}
            """)
            for place, node in direct:
                candidates.setdefault(node, {})[place] = 'same_source_ref'
            if canonical.execute("SELECT 1 FROM sqlite_schema WHERE name='source_relation_member'").fetchone():
                stops = canonical.execute(f"""
                    SELECT DISTINCT e.id,n.id FROM entity e
                    JOIN source_relation_member a ON a.member_ref=e.source_ref
                    JOIN source_object rel ON rel.ref=a.relation_ref
                    JOIN source_relation_member b ON b.relation_ref=rel.ref
                      AND b.role IN ('stop','stop_entry_only','stop_exit_only')
                    JOIN rail_nodes n ON n.source_ref=b.member_ref
                    WHERE {OWNER} AND e.kind='station'
                      AND json_extract(rel.tags,'$.public_transport')='stop_area'
                """)
                for place, node in stops:
                    candidates.setdefault(node, {}).setdefault(place, 'stop_area_member')
            for node, owners in candidates.items():
                if len(owners) == 1:
                    place, evidence = next(iter(owners.items()))
                    result.execute('INSERT INTO place_endpoint VALUES(?,?,?)', (place, node, evidence))
                else:
                    result.execute('INSERT INTO ownership_conflict VALUES(?,?)',
                                   (node, json.dumps(sorted(owners), ensure_ascii=False)))
            if names and names.execute("SELECT 1 FROM sqlite_schema WHERE name='junction_name'").fetchone():
                valid = names.execute("SELECT 1 FROM junction_meta WHERE scope=?", (scope,)).fetchone()
                if not valid:
                    raise ValueError('Junction name scope does not match pack')
                known = set(row[0] for row in canonical.execute(f'SELECT e.id FROM entity e WHERE {OWNER}'))
                for node, in_edge, in_forward, out_edge, out_forward, place, relation, evidence in names.execute(
                    'SELECT node,in_edge,in_forward,out_edge,out_forward,place_id,relation,evidence FROM junction_name'):
                    if place in known and relation in ('exact_turnout_of', 'inside_named_station_yard') and evidence:
                        result.execute('INSERT INTO signed_endpoint VALUES(?,?,?,?,?,?,?,?)',
                                       (place,node,in_edge,in_forward,out_edge,out_forward,relation,evidence))
            result.execute('INSERT INTO metadata VALUES(?,?)', ('source', 'exact OSM source identity and audited signed turn'))
            result.execute('INSERT INTO metadata VALUES(?,?)', ('snapshot', manifest['snapshot']))
            counts = {table: result.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
                      for table in ('place_endpoint','signed_endpoint','ownership_conflict')}
        return counts
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    finally:
        canonical.close()
        if names:
            names.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pack', type=Path)
    parser.add_argument('junctions', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(build(args.pack, args.junctions, args.output))
