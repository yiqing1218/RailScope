import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))
from national_platform_contact_join import describe_call, shared_contacts


class PlatformContactJoin(unittest.TestCase):
    def setUp(self):
        self.row = dict(station="TGP", entity="station", prev="TSP", next="TJP")
        self.port = ["track-a", 1, .456, "osm:way:1"]

    def test_exact_directed_clip_not_merely_same_way(self):
        self.assertEqual(shared_contacts([self.port], [["track-b", 1, .456, "osm:way:1"]]), [])
        self.assertEqual(shared_contacts([self.port], [["track-a", 0, .456, "osm:way:1"]]), [])
        self.assertEqual(shared_contacts([self.port], [["track-a", 1, .456000001, "osm:way:1"]]), [self.port])

    def test_no_exact_join_is_not_a_proven_gap(self):
        pairs = {("TSP", "TGP"): ([], [self.port]),
                 ("TGP", "TJP"): ([["track-b", 1, .456, "osm:way:2"]], [])}
        self.assertEqual(describe_call(self.row, pairs, {})[0],
                         "no_same_clip_candidate_check_throat_or_reversal")

    def test_geometry_does_not_prove_service(self):
        pairs = {("TSP", "TGP"): ([], [self.port]), ("TGP", "TJP"): ([self.port], [])}
        evidence = {("TGP", *self.port): "direct_geometry_candidate"}
        self.assertEqual(describe_call(self.row, pairs, evidence),
                         ("direct_geometry_candidate_needs_service_proof", [self.port]))
        self.assertEqual(describe_call(self.row, pairs, {})[0], "platform_evidence_missing_or_incomplete")

    def test_missing_identity_remains_separate(self):
        self.assertEqual(describe_call(dict(self.row, entity=""), {}, {})[0], "station_identity_unresolved")


if __name__ == "__main__":
    unittest.main()
