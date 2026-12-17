"""Classify Phase 02 calls by exact directed berth agreement and geometry evidence."""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

EPS = 1e-7


def shared_contacts(left, right):
    """Only the same physical edge and direction at the same clip fraction."""
    keyed = defaultdict(list)
    for k, d, f, src in right:
        keyed[k, d, src].append(float(f))
    return [
        q for q in left
        if any(math.isclose(float(q[2]), f, rel_tol=0, abs_tol=EPS)
               for f in keyed[q[0], q[1], q[3]])
    ]


def describe_call(row, pairs, evidence):
    if not row["entity"]:
        return "station_identity_unresolved", []
    left, right = row["prev"], row["next"]
    a = pairs.get((left, row["station"]), ([], []))[1]
    b = pairs.get((row["station"], right), ([], []))[0]
    if not left and not right:
        return "no_adjacent_calls", []
    if (left and not a) or (right and not b):
        return "catalog_missing_one_or_more_sides", []
    candidates = shared_contacts(a, b) if left and right else a or b
    if not candidates:
        return "no_same_clip_candidate_check_throat_or_reversal", []
    status = {evidence.get((row["station"], *q), "not_screened") for q in candidates}
    if "direct_geometry_candidate" in status:
        return "direct_geometry_candidate_needs_service_proof", candidates
    if status & {"not_screened", "missing_platform_geometry", "unavailable_rail_geometry"}:
        return "platform_evidence_missing_or_incomplete", candidates
    return "geometry_conflict_requires_review", candidates


def run(out):
    platform_report = out / "platform-geometry-evidence.json"
    records = json.loads((out / "platform-berth-ports.json").read_text("utf8"))
    pairs = {(r["a"], r["z"]): (r["departures"], r["arrivals"]) for r in records}
    evidence = {}
    if platform_report.is_file():
        for station, contacts in json.loads(platform_report.read_text("utf8")).items():
            evidence.update({(station, *q["contact"]): q["status"] for q in contacts})
    breakdown = Counter()
    trains = defaultdict(set)
    staged = []
    seen = set()
    with (out / "platform-berth-coverage.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            call = row["run"], row["seq"]
            if call in seen:
                raise ValueError(f"Duplicate stop call: {call}")
            seen.add(call)
            status, contacts = describe_call(row, pairs, evidence)
            breakdown[status] += 1
            trains[status].add(row["run"])
            staged.append(dict(row, contact_status=status, exact_candidates=len(contacts),
                               candidate_contacts=json.dumps(contacts, separators=(",", ":"))))
    scope = json.loads((out / "platform-berth-summary.json").read_text("utf8"))
    if (len(staged) != scope["covered_stop_calls"]
            or len({r["run"] for r in staged}) != scope["covered_runs"]):
        raise ValueError("Joint contact analysis did not cover the full pending cohort")
    with (out / "platform-contact-join.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(staged[0]) if staged else [])
        writer.writeheader()
        writer.writerows(staged)
    summary = dict(dataset_day=scope["dataset_day"], runs=scope["covered_runs"],
                   calls=len(staged), calls_by_status=dict(breakdown),
                   runs_by_status={k: len(v) for k, v in trains.items()},
                   geometry_evidence_available=platform_report.is_file(), formal_routes_changed=0,
                   note="Run counts can overlap; contact evidence is not a dated service or replay proof.")
    (out / "platform-contact-join-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().out), indent=2))
