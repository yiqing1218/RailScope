import sqlite3,unittest
from schedule_line_first import classify,blocks,line_predicate,should_expand,change_call_candidates
class LineFirstTest(unittest.TestCase):
 def test_station_schedule_distinguishes_runs_from_line_change(self):
  st=[(0,1,'A',0,10),(1,2,'B',110,130),(2,3,'C',300,330),(3,4,'D',500,500)]
  ms=classify(st,[{'line-1':'one'},{'line-1':'one'},{'line-1':'one'},{'line-2':'two'}],[None]*4)
  self.assertEqual([x['mode'] for x in ms],['same_line','same_line','line_change'])
  self.assertEqual(len(blocks(ms)),2);self.assertEqual(blocks(ms)[0]['last_interval'],1)
  self.assertFalse(should_expand(ms[0]));self.assertTrue(should_expand(ms[2]))
 def test_clock_is_not_proof_and_missing_source_is_not_a_switch(self):
  st=[(0,1,'A',0,10),(1,2,'B',110,110)]
  self.assertEqual(classify(st,[{}, {'b':'B'}],[None]*2)[0]['mode'],'unresolved_station_lines')
  self.assertEqual(classify(st,[{'a':'A'},{'a':'A'}],[(1,1),(2,2)])[0]['mode'],'clock_review')
 def test_corridor_does_not_open_parallel_line_or_siding(self):
  db=sqlite3.connect(':memory:')
  db.executescript("""create table entity(id,name,kind,class,status);create table line_member(member_id,line_id);
  insert into entity values('l','L','line','railway','operating'),('z','Z','line','railway','operating');
  insert into line_member values('main','l'),('neighbor','z'),('sidetrack','l');""")
  class G:
   def mainline(self,e):return e!='sidetrack'
  x=line_predicate(db,G(),'l',{'stop_berth'})
  self.assertTrue(x('main'));self.assertTrue(x('stop_berth'));self.assertFalse(x('neighbor'));self.assertFalse(x('sidetrack'))


class BoundaryChangeTest(unittest.TestCase):
 def test_change_between_same_line_rows_is_a_station_approach_hint(self):
  st=[(0,1,'A',0,10),(1,2,'B',110,130),(2,3,'C',300,330)]
  a={'l':'Left'}; b={'r':'Right'}
  choices=classify(st,[a,a|b,b],[None]*3)
  self.assertEqual([c['mode'] for c in choices],['same_line','same_line'])
  self.assertEqual([c['station'] for c in change_call_candidates(choices)],['B'])
  same=classify(st,[a,a,a],[None]*3)
  self.assertEqual(change_call_candidates(same),[])
