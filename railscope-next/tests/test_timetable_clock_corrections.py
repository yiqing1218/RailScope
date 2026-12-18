import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pipelines"))
from timetable_clock_corrections import corrected_arrival_index, N79_PREFIX, N79_END


class ClockTests(unittest.TestCase):
    def test_affected_signature_only(self):
        rec = (*N79_PREFIX, *(("TEST", 97000+i*100, 97000+i*100) for i in range(14)), N79_END)
        self.assertEqual(corrected_arrival_index("GTFS:20261218:3800000N7900", rec),(1,85740))
        self.assertIsNone(corrected_arrival_index("3800000N8000",rec))
        self.assertIsNone(corrected_arrival_index("3800000N7900",(*rec[:3],("TEST", 97000, 90000),*rec[4:])))
        self.assertIsNone(corrected_arrival_index("3800000N7900",(*rec[:1],("YSF", 172140, None),*rec[2:])))
        self.assertIsNone(corrected_arrival_index("3800000N7900",(*rec[:1],("YSF", 85740, 86700),*rec[2:])))


if __name__ == "__main__":
    unittest.main()
