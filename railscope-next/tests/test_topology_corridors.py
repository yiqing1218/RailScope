import sqlite3,unittest
from topology_corridors import Scopes, gate

class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.d=sqlite3.connect(':memory:')
        self.d.executescript("""CREATE TABLE source_object(ref,tags); CREATE TABLE entity(id,source_ref,name);
        CREATE TABLE line_member(line_id,member_id); INSERT INTO source_object VALUES
        ('osm:relation:1','{"route":"railway"}'),('osm:relation:2','{"route":"train"}'),
        ('osm:relation:3','{"route":"subway"}');
        INSERT INTO entity VALUES ('R','osm:relation:1','Physical'),('T','osm:relation:2','Train'),
        ('M','osm:relation:3','Metro');
        INSERT INTO line_member VALUES ('R','a'),('R','b'),('R','closed'),('T','a'),('T','b'),
        ('M','a'),('M','b');""")
    def test_whitelist_must_be_physical(self):
        s=Scopes(self.d,{'a':(), 'b':()})
        self.assertEqual(s.shared([(0,'a')],[(0,'b')]),['R'])
        self.assertEqual(s.edges('R'),{'a','b'})
        self.assertEqual(s.shared([(0,'closed')],[(0,'b')]),[])
    def test_invalid_geometry_and_loop_never_accepted(self):
        distance=lambda a,b:abs(a[0]-b[0])
        a,b=(0,0),(2000,0)
        self.assertTrue(gate([('e',True,0,1)],[(0,0,0),(2000,0,2200)],a,b,distance))
        self.assertFalse(gate([('e',True,0,1),('e',False,1,0)],[(0,0,0),(2000,0,2200)],a,b,distance))
        self.assertFalse(gate([('e',True,0,1)],[(1200,0,0),(2000,0,2200)],a,b,distance))
