import unittest
from route_seam_events import seam_kind, StopReversal

class SeamTests(unittest.TestCase):
    def test_canonical_event(self):
        group=('run','2026-12-18','graph',2,'PUK')
        event=StopReversal(*group,31380,32880,'edge',.36,False,'owner confirmed this movement','simulation_reference')
        a=[('to_berth',False,1.,0.),('edge',False,1.,.36)]
        z=[('edge',True,.36,1.),('to_berth',True,0.,1.)]
        k=lambda x,y,**p:seam_kind(x,y,arrival=31380,departure=32880,connected=lambda *a:False,**p)
        self.assertEqual(k(a,z),'reversal_candidate')
        self.assertEqual(k(a,z,event=event,scope=group),'authorized_simulation_reference')
        self.assertEqual(k(a,z,event=event,scope=('run','2026-12-19','graph',2,'PUK')),'reversal_scope_mismatch')
        self.assertEqual(k(a,z+[('extra',True,0.,1.),('to_berth',True,0.,1.)],event=event,scope=group),'reversal_unrelated_repeat')
    def test_zero_and_crossing(self):
        self.assertEqual(seam_kind([('e',False,0.,0.)],[('e',True,0.,0.)],arrival=1,departure=2,connected=lambda *a: True),'insufficient_nonzero_track')
        for linked in (True,False):
            self.assertEqual(seam_kind([('e',True,0.,1.)],[('f',False,1.,0.)],arrival=1,departure=1,connected=lambda *a:linked),'directed_connection' if linked else 'track_seam_conflict')
    def test_dwell_required(self):
        a=[('e',True,0.,.5)];z=[('e',False,.5,0.)]
        self.assertEqual(seam_kind(a,z,arrival=42,departure=42,connected=lambda *a:False),'reversal_without_dwell')

if __name__=='__main__':unittest.main()
