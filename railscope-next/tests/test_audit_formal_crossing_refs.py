import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipelines'))
from audit_formal_crossing_refs import violations, summarize

class ScopeCrossingTests(unittest.TestCase):
    def setUp(self):
        self.index={'a':[('x','w1',True)],'b':[('x','w2',False)],'c':[('x','w1',False)],'d':[('y','w2',False)]}
        self.a=['a',True,0,1]
        self.b=['b',True,0,1]
        self.back_b=['b',False,1,0]

    def test_only_forbidden_transfer(self):
        self.assertEqual(violations([self.a,self.b],self.index),[
            {'step':1,'node':'x','edges':['a','b'],'sources':['w1','w2']}])
        self.assertEqual(violations([self.a,['c',True,0,1]],self.index),[])
        self.assertEqual(violations([self.a,self.back_b],self.index),[])
        self.assertEqual(violations([self.a,['d',True,0,1]],self.index),[])

    def test_stop_split_and_non_contact(self):
        z=['a',True,.8,.8]
        self.assertEqual(len(violations([self.a,z,self.b],self.index)),1)
        self.assertEqual(violations([['a',True,.2,.9],self.b],self.index),[])
        self.assertEqual(violations([self.a,['b',True,.1,1]],self.index),[])
        self.assertEqual(len(violations([self.back_b,['a',False,1,0]],self.index)),1)

    def test_shared_crossing_not_counted_as_separate_cause(self):
        hits={'q':[{'step':1,'node':'x','edges':['a','b'],'sources':['w1','w2']},
                   {'step':2,'node':'x','edges':['b','a'],'sources':['w2','w1']}],
              'z':[{'step':1,'node':'y','edges':['d','f'],'sources':['w4','w5']}]}
        r=summarize(hits,{'q':[('u1','2026-12-03','V1'),('u2','2026-12-03','V2')],'z':[]})
        self.assertEqual(r['total_violations'],3)
        self.assertEqual(r['affected_runs'],2)
        self.assertEqual(r['shared_causes'],1)
        self.assertEqual(r['archived_unreferenced_hits'],1)

if __name__=='__main__':
    unittest.main()
