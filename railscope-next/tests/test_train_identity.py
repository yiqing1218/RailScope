import importlib.util
from pathlib import Path
import sqlite3
import unittest

spec = importlib.util.spec_from_file_location(
    'identity', Path(__file__).parents[1] / 'pipelines' / 'build_train_identity.py')
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


class TrainIdentityTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('pragma foreign_keys=on')
        self.db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY);
            INSERT INTO source VALUES('official-note');
            CREATE TABLE run(id TEXT PRIMARY KEY, day TEXT, record TEXT, source TEXT, origin TEXT,
              destination TEXT, code TEXT, corridor TEXT);
            CREATE TABLE stop(run TEXT, seq INTEGER, station TEXT, arrival INTEGER, departure INTEGER,
              code TEXT, PRIMARY KEY(run,seq));
            CREATE TABLE motion(day TEXT,run TEXT,leg INTEGER,start INTEGER,end INTEGER,stationary INTEGER);
        """)

    def tearDown(self):
        self.db.close()

    def add(self, id, code, calls, corridor=None, origin='太原', destination='左权'):
        self.db.execute('INSERT INTO run VALUES(?,?,?,?,?,?,?,?)',
                        (id, '2026-12-03', 'dated_plan', 'official-note', origin, destination, code, corridor))
        self.db.executemany('INSERT INTO stop VALUES(?,?,?,?,?,?)',
                            [(id,i,st,a,d,code) for i,(st,a,d) in enumerate(calls)])

    def test_number_transition_does_not_split_instance_or_mutate_raw_source(self):
        self.add(identity.EXAMPLE, 'V586',
                 [('TYV',70700,70700),('YPP',70800,70980)]+[(str(i),71000+i,71000+i) for i in range(5)])
        r=identity.build(self.db,'2026-12-03')
        self.assertEqual((r['source_records'],r['operating_instances'],r['explicit_number_changes']),(1,1,1))
        self.assertEqual(self.db.execute(
            'SELECT reported_code,arrival_code,departure_code FROM train_operating_stop WHERE seq=1').fetchone(),
            ('V586','V586','V587'))
        self.assertEqual(self.db.execute('SELECT kind FROM train_identity_event').fetchall(),[('number_change',)])
        self.assertEqual(self.db.execute('SELECT DISTINCT code FROM stop').fetchall(),[('V586',)])

    def test_exact_candidates_are_not_merged_and_similar_numbers_are_not_evidence(self):
        self.add('a','K111',[('A',30,30),('B',90,90)])
        self.add('b','K112',[('A',30,30),('B',90,90)])
        self.add('c','K113',[('A',40,40),('B',99,99)])
        r=identity.build(self.db,'2026-12-03')
        self.assertEqual(r['exact_complete_candidate_groups'],[['a','b']])
        self.assertEqual(r['operating_instances'],3)
        self.assertEqual(r['confirmed_duplicates'],0)

    def test_reuse_metric_counts_independent_directed_legs(self):
        calls=[('A',30,30),('B',90,90)]
        self.add('a','K111',calls,'path')
        self.add('b','K112',calls,'path')
        self.db.executemany('INSERT INTO motion VALUES(?,?,?,?,?,?)',[
            ('2026-12-03','a',1,30,90,0), ('2026-12-03','a',1,30,90,0),
            ('2026-12-03','b',1,30,90,0), ('2026-12-03','b',2,90,100,1)])
        r=identity.build(self.db,'2026-12-03')
        self.assertEqual((r['independent_corridors_used'],r['verified_directed_legs_used'],
                          r['movement_leg_references'],r['leg_repeat_fraction']),(1,1,2,0.5))


if __name__=='__main__':
    unittest.main()