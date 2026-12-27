import sqlite3,unittest,json
from similar_route_donor import collect,through
def route(e,x=0.,y=1.,d=True):return [[e,d,x,y]]
class SimilarDonorTests(unittest.TestCase):
 def setUp(self):
  self.c=sqlite3.connect(':memory:')
  self.c.executescript("""CREATE TABLE run(id TEXT,code TEXT,day TEXT,record TEXT,corridor TEXT);
  CREATE INDEX run_search ON run(day,record,code,id);
  CREATE TABLE corridor(id TEXT,parts TEXT,verification TEXT,source TEXT);
  CREATE TABLE stop(run TEXT,seq INTEGER,station TEXT,arrival INTEGER,departure INTEGER);
  CREATE TABLE leg(id INTEGER,origin TEXT,destination TEXT,edges TEXT);
  CREATE TABLE motion(run TEXT,day TEXT,leg INTEGER,start INTEGER,end INTEGER,stationary INTEGER);""")
  self.st=[(0,"A"),(1,"B"),(2,"Z"),(3,"C")]
 def add(self,name,day,stations,paths,kind='automatic_reference',source='formal signed',motion=True):
  ids=[];c=self.c
  c.execute("INSERT INTO run VALUES(?,?,?,?,?)",(name,name,day,'dated_plan',name))
  for i,s in enumerate(stations):c.execute('INSERT INTO stop VALUES(?,?,?,?,?)',(name,i,s,i*100,i*100+10))
  for i,p in enumerate(paths):
   jid=c.execute("SELECT COUNT(*)+1 FROM leg").fetchone()[0];ids.append(jid)
   c.execute('INSERT INTO leg VALUES(?,?,?,?)',(jid,stations[i],stations[i+1],json.dumps(p)))
   if motion:c.execute('INSERT INTO motion VALUES(?,?,?,?,?,0)',(name,day,jid,i*100+10,(i+1)*100))
  c.execute('INSERT INTO corridor VALUES(?,?,?,?)',(name,json.dumps(ids),kind,source))
 def collect(self):
  return collect(self.c,'target','2026-12-05',self.st,[0],lambda p:p)
 def test_exact_and_forward_through_only(self):
  self.add('old','2026-12-04',['A','B'],[route('older')])
  self.add('direct','2026-12-05',['A','B'],[route('direct')])
  self.add('via','2026-12-05',['A','X','B'],[route('shared',0,.4),route('shared',.4,1)])
  self.add('reversed','2026-12-05',['B','A'],[route('reverse',1,0,False)])
  self.add('target','2026-12-05',['A','B'],[route('self')])
  self.add('duplicate_target_stop','2026-12-05',['A','Z','B'],[route('k',0,.4),route('k',.4,1)])
  self.add('simulated','2026-12-05',['A','B'],[route('mock')],source='simulation')
  self.add('unverified','2026-12-05',['A','B'],[route('bad')],kind='pending')
  self.add('unwitnessed','2026-12-05',['A','B'],[route('u')],motion=False)
  self.add('bad_cut','2026-12-05',['A','X','B'],[route('c',0,.4),route('c',.5,1)])
  a=self.collect()
  self.assertEqual([x['reference']['donor_code'] for x in a],['direct','via','old'])
  self.assertEqual(a[1]['reference']['extra_donor_stops_not_added'],['X'])
 def test_through_rejects_opposite_and_nearby_positions(self):
  self.assertFalse(through([route('q',0,.5),route('q',.5,0,False)]))
  self.assertFalse(through([route('q',0,.5),route('q',.5000001,1)]))
