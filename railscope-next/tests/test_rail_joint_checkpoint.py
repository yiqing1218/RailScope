import importlib.util
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('checkpoint',Path(__file__).parents[1]/'pipelines'/'rail_joint_checkpoint.py')
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Checkpoints(unittest.TestCase):
    def test_reopen_retains_directed_port_and_candidate_and_failures(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'check.sqlite'
            q=m.JointCheckpoint(p,'revision-a')
            q.save(('fast',('A','B'),('edge-0',True),None),True,[[['fast','A','B'],[['edge-1',True,0.,1.]]]])
            q.save(('fast',('B','A'),('edge-0',False),None),False,[])
            q.save(('fast',('A','B'),('edge-0',True),None),False,[])
            out=m.JointCheckpoint(p,'revision-a').rows()
            self.assertEqual(len(out),2)
            self.assertEqual(out[0][0],('fast',('A','B'),('edge-0',True),None))
            self.assertTrue(out[0][1])
            self.assertFalse(out[1][1])
            self.assertEqual(m.JointCheckpoint(p,'revision-b').rows(),[])

    def test_changed_graph_or_anchor_location_invalidates_reuse(self):
        a={'A':(1.,2.),'B':(3.,4.)}
        b={'B':(3.,4.),'A':(1.,2.)}
        c={'A':(1.,2.0001),'B':(3.,4.)}
        self.assertEqual(m.signature('pack',a),m.signature('pack',b))
        self.assertNotEqual(m.signature('pack',a),m.signature('pack',c))
        self.assertNotEqual(m.signature('pack',a),m.signature('newpack',a))

if __name__=='__main__':
    unittest.main()
