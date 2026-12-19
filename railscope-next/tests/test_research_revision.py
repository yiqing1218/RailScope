import json
import sqlite3
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipelines'))

from compile_research import SCHEMA, Schedule, match_station
from history_evidence import coverage_rows, import_evidence
from research_graph import RailGraph, distance


class ReferenceRoutes(TestCase):
    def test_audit_reuses_current_version_legs_without_graph_search(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO leg VALUES(1,'turns-v1:fast','a','b','[[\"edge\",true,0,1]]','[]')")
            schedule = object.__new__(Schedule)
            schedule.out, schedule.reuse, schedule.search_missing = db, True, False
            schedule.pairs = {}
            schedule.stations = {'a': (None,121.,31.,'match'), 'b': (None,121.1,31.,'match')}
            schedule.graph = type('Graph', (), {'corridor': lambda self, paths: paths[0]})()
            self.assertEqual(schedule.pair('a','b','fast'), (1,[('edge',True,0,1)]))

    def test_switch_uses_incoming_bearing_and_finds_a_continuous_alternative(self):
        graph = object.__new__(RailGraph)
        graph.nodes = {'A': (0., 0.), 'J': (.01, 0.), 'B': (.001, .001), 'K': (.012, .006),
                       'L': (.005, .009), 'M': (-.002, .005)}
        graph.edges = {}
        graph.adjacency = defaultdict(list)
        ends = [('in', 'A', 'J'), ('hairpin', 'J', 'B'), ('curve1', 'J', 'K'), ('curve2', 'K', 'L'),
                ('curve3', 'L', 'M'), ('curve4', 'M', 'B')]
        for key, a, b in ends:
            graph.edges[key] = (a, b, distance(graph.nodes[a], graph.nodes[b]), 'high_speed', True, False)
            graph.adjacency[a].append((b, key, True))
        graph.shape = lambda edge: [graph.nodes[node] for node in graph.edges[edge][:2]]
        graph.anchors = lambda *args: []
        graph.station_node = lambda x, y, _: next(key for key, xy in graph.nodes.items() if xy == (x, y))
        old = [('in', True, 0., 1.), ('hairpin', True, 0., 1.)]
        self.assertIsNone(graph.corridor([old]))
        selected = graph.search(graph.nodes['A'], graph.nodes['B'], 'fast', nodes=True)
        self.assertEqual([edge[0] for edge in selected], ['in', 'curve1', 'curve2', 'curve3', 'curve4'])
        self.assertEqual(graph.corridor([selected]), selected)

    def test_homonymous_station_without_coordinates_stays_unresolved(self):
        index = {'城北': [('left', 121., 31.), ('right', 113., 28.)]}
        self.assertEqual(match_station(index, '城北站', None), (None, None, None, 'unresolved'))
        self.assertEqual(match_station(index, '城北站', (113., 28.))[0], 'right')


class HistoryEvidence(TestCase):
    def test_month_precision_and_gap_flags_survive_reimport(self):
        with sqlite3.connect(':memory:') as db, tempfile.TemporaryDirectory() as temp:
            db.executescript(SCHEMA)
            file = Path(temp) / 'public.json'
            file.write_text(json.dumps({'version': 'demo', 'sources': {'agency': ['https://example.org/date', '公示']},
                'events': [['城市', 'metro', '1号线', '甲站', '乙站', '2023-04', '开通', 'operating', 'agency'],
                           ['城市', 'metro', '2号线', '', '', '2024', '规划材料', None, 'agency']]}), encoding='utf-8')
            self.assertEqual(import_evidence(db, file), {'added': 2})
            self.assertEqual(import_evidence(db, file), {'existing': 2})
            self.assertEqual(db.execute('SELECT date,precision FROM milestone ORDER BY date').fetchall(),
                             [('2023-04', 'month'), ('2024', 'year')])
            rows = list(coverage_rows(db))
            self.assertEqual(rows[0][8:12], (0, 0, 1, 0))
            self.assertEqual(rows[1][8:12], (0, 1, 1, 0))
