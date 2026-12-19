"""Manual, issue-first RailScope reference-route workbench (read-only diagnostics)."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
REGISTRY = HERE / "national_issue_tools.json"

def load_registry(path=REGISTRY):
    stages = json.loads(path.read_text(encoding="utf-8-sig"))
    if [x["order"] for x in stages] != list(range(1, 21)) or len({x["id"] for x in stages}) != 20:
        raise ValueError("Expected exactly the fixed, unique 01–20 stage order")
    if not all(all(x.get(k) for k in ("scan", "verify", "fix", "status", "reuse")) for x in stages):
        raise ValueError("A stage is missing a scan / verification / fix contract")
    return stages

def verify_station_output(path):
    info = json.loads((path / "station-identity-v2-summary.json").read_text(encoding="utf-8"))
    affected = json.loads((path / "station-identity-v2-evidence.json").read_text(encoding="utf-8"))
    with (path / "station-identity-v2-coverage.csv").open(encoding="utf-8-sig", newline="") as fp:
        coverage = list(csv.DictReader(fp))
    ids = {q["run_id"] for q in coverage}
    suspects = {q["run_id"] for q in coverage if q["flagged_station_ids"]}
    recorded = {c[0] for q in affected for c in q["calls"]}
    if not (len(ids) == len(coverage) == info["screened_runs"] == info["denominator"] - info["formal_count"]
            and sum(int(q["call_count"]) for q in coverage) == info["screened_calls"]
            and len({q["station"] for q in affected}) == len(affected) == info["flagged_stations"]
            and suspects == recorded and len(suspects) == info["flagged_runs"]):
        raise ValueError("Station report has incomplete or inconsistent full-cohort coverage")
    return dict(stage=1, completed_scan_and_coverage_check=True, **{k: info[k] for k in
        ("snapshot", "denominator", "formal_count", "screened_runs", "screened_calls", "flagged_stations", "flagged_runs")})

def verify_platform_output(path):
    info = json.loads((path / "platform-berth-summary.json").read_text(encoding="utf8"))
    with (path / "platform-berth-coverage.csv").open(encoding="utf-8-sig", newline="") as fp:
        rows = list(csv.DictReader(fp))
    pairs = {(r["run"], r["seq"]) for r in rows}
    if not (len(rows) == len(pairs) == info["covered_stop_calls"] == sum(info["calls_by_availability"].values())
            and len({r["run"] for r in rows}) == info["covered_runs"] == info["denominator"] - info["formally_bound"]):
        raise ValueError("Platform audit has incomplete full-cohort coverage")
    from national_platform_contact_join import run as join_contacts
    joined = join_contacts(path)
    geom = path / "platform-geometry-summary.json"
    return dict(**info, contact_join=joined, geometry_loaded=geom.is_file(), geometry=(json.loads(geom.read_text(encoding="utf8")) if geom.is_file() else None))



def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    for cmd in ("describe","scan","verify","propose-fix"):
        a=sub.add_parser(cmd)
        a.add_argument("stage", type=int, choices=range(1, 21))
        if cmd in ("scan","verify"): a.add_argument("--out",required=True,type=Path)
        if cmd=="scan":
            a.add_argument("--root",default=ROOT,type=Path)
            a.add_argument("--day",default="2026-12-03")
            a.add_argument("--geometry",action="store_true",help="Run the slower, optional Phase 02 facility geometry screen")
    args=p.parse_args(argv)
    stages=load_registry()
    def emit(x): print(json.dumps(x,ensure_ascii=False,indent=2))
    if args.command=="list": emit(stages); return 0
    stage=stages[args.stage-1]
    if args.command=="describe": emit(stage);return 0
    if args.command=="propose-fix":
        emit(dict(stage=stage["id"], contract=stage["fix"], applied=False, note="No patch is generated without validated, case-specific evidence"))
        return 3
    if stage["status"]!="ready" or args.stage not in (1, 2):
        emit(dict(stage=stage["id"],status="not-integrated", executed=False));return 3
    if args.stage==2:
        if args.command=="scan":
            subprocess.run([sys.executable,str(HERE/"national_platform_berth_inventory.py"),"--root",str(args.root),"--day",args.day,"--out",str(args.out)],check=True)
            if args.geometry:
                pack=args.root/"data/processed/railscope-next/packs/china-osm-202609-v3/canonical.sqlite"
                subprocess.run([sys.executable,str(HERE/"national_platform_geometry_scan.py"),"--pack",str(pack),"--out",str(args.out)],check=True)
        emit(verify_platform_output(args.out));return 0
    if args.command=="scan":
        subprocess.run([sys.executable, str(HERE/"national_station_identity_scan.py"), "--root",
                        str(args.root), "--day",args.day,"--out",str(args.out)], check=True)
    emit(verify_station_output(args.out))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
