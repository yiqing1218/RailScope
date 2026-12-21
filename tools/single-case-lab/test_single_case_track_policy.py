import unittest
from single_case_track_policy import SixStepGraph
class Fake(SixStepGraph):
 def __init__(self):
  super().__init__(None)
  self.records={}
 def edge(self,e):return self.records.get(e)
class TrackPolicyTest(unittest.TestCase):
 def test_categories_and_direction(self):
  f=Fake()
  def row(role,tags,status="operating",kind="rail"):
   return ("from","to",1,0,90,"way",status,kind,role,tags)
  f.records=dict(main=row("high_speed",{"usage":"main"}),yard=row("yard",{"service":"yard"}),side=row("siding",{"service":"siding"}),industrial=row("yard",{"usage":"industrial"}),future=row("yard",{},"construction"),metro=row("yard",{},"operating","metro"),unknown=row("unknown",{}))
  self.assertTrue(f.mainline("main"))
  for key in ("yard","side"):
   self.assertFalse(f.mainline(key))
   self.assertEqual(f.track(key,True)[3],45)
   self.assertIsNone(f.track(key,False))
  for key in ("industrial","future","metro","unknown"):self.assertIsNone(f.track(key,True))
class MainlineSearchTest(unittest.TestCase):
 def test_bidirectional_search_prefers_mainline_and_keeps_siding_fallback(self):
  from full_six_step_train import meeting_paths
  f=Fake()
  def track(a,b,role):return (a,b,True,False,90.,'way','operating','rail',role,{'usage':'main'} if role!='siding' else {'service':'siding'})
  f.records=dict(left=track('A','B','high_speed'),main=track('B','C','high_speed'),
                 relief=track('B','C','siding'),right=track('C','D','high_speed'))
  f.arcs=lambda n:[(e,z[0]==n) for e,z in f.records.items() if n in z[:2]]
  f.transfer=lambda a,b,n:a!=b
  borders=[[ (('left',True,.3),'exact') ],[ (('right',True,.7),'exact') ]]
  primary,_=meeting_paths(f,*borders,60,50,allowed=f.mainline)
  self.assertTrue(primary)
  self.assertTrue(all('relief' not in [c[0] for c in clips] for clips,_ in primary))
  f.records.pop('main');f.mainline.cache_clear()
  primary,_=meeting_paths(f,*borders,60,50,allowed=f.mainline)
  fallback,_=meeting_paths(f,*borders,60,50)
  self.assertFalse(primary)
  self.assertTrue(fallback)
  self.assertIn('relief',[c[0] for c in fallback[0][0]])
if __name__=="__main__":unittest.main()
