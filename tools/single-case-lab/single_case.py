"""Invoke exactly one native RailScope case, with frozen read-only inputs."""
import argparse, hashlib, json, os, pathlib, sqlite3, subprocess, sys, tempfile, datetime
P=pathlib.Path
ROOT=P(r"D:\RailScope\workspaces\strict-passenger-berth-repair\local-pilot\national-channel-first-audit-v1")
ADAPTER=ROOT/"formal-generator-2044-adapter-v1"
GATED=ADAPTER/"national-2044-facility-donor-7118e5d-v1"
DATA=P(r"D:\RailScope\data\processed\railscope-next")
SCOPE="china-osm-202609-v3"
DB=ADAPTER/"native-batch-donor-enriched-isolated-v1"/"research.sqlite"
def sha(p):
 with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def evaluate(m):
 r=m.get("result") or {}; v=r.get("strict_validation") or {}; w=r.get("windows") or []; g=r.get("geometry") or []
 passed=bool(m.get("ok") and r.get("whole_passed") and v.get("whole_chain") and v.get("all_required_clocks_present") and v.get("all_timetable_calls_required") and not v.get("search_limited") and w and g and all(x.get("clips") for x in g))
 return {"reason":r.get("reason",m.get("error")),"whole_planned_pass":passed,"actual_dispatch_verified":bool(passed and v.get("actual_dispatch_verified")),"local_windows":sum(x.get("status")=="local_candidate" for x in w),"unresolved_windows":[x for x in w if x.get("status")!="local_candidate"], "channel_rows":r.get("channel_rows") or []}
def execute(exe,day,run,work):
 env={k:v for k,v in os.environ.items() if not k.upper().startswith("RAILSCOPE_")}
 env.update(RAILSCOPE_NEXT_RESEARCH=str(DB),RAILSCOPE_NO_FORMAL_WRITE="1",RAILSCOPE_ISOLATED_BATCH="1",RAILSCOPE_NEXT_MCP="0")
 bindings={
 "RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP":P(r"D:\RailScope\railscope-next\target\facility-names-national-v1\endpoint-ownership-china-osm-202609-v3.sqlite"),
 "RAILSCOPE_NEXT_DIRECTION_CORRECTIONS":DATA/"research"/"congjiang-directed-edge-overrides-v1-20261220.sqlite",
 "RAILSCOPE_NEXT_LIFECYCLE_REGISTRY":DATA/"lifecycle-evidence"/"registry.json",
 "RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS":ROOT/"xingquan-opened-mainline-179-release-stage"/"xingquan-lifecycle-witness-and-connected-siblings-179-v1.sqlite"}
 for k,p in bindings.items():
  env[k]=str(p.resolve(strict=True))
  if k.endswith("_CORRECTIONS"):env[k+"_SHA256"]=sha(p)
 fixture=sha(DB)
 expected=json.loads((DB.parent/"fixture-manifest.json").read_bytes())["fixture_sha256"]
 if fixture!=expected:raise ValueError("frozen fixture digest mismatch")
 with sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True) as d:
  stops=d.execute("SELECT s.seq,t.id,t.name,s.arrival,s.departure FROM run r JOIN stop s ON s.run=r.id JOIN station t ON t.id=s.station WHERE r.id=? AND r.day=? AND r.record='dated_plan' ORDER BY s.seq",(run,day)).fetchall()
 if len(stops)<2:raise ValueError("unmatched exact operating-day key")
 result=subprocess.run([str(exe),str(DATA/"packs"),SCOPE,str(work)],input=json.dumps({"day":day,"run":run})+"\n",capture_output=True,text=True,encoding="utf-8",timeout=70,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 if result.returncode:raise RuntimeError(result.stderr[-2500:])
 lines=[s for s in result.stdout.splitlines() if s.strip()]
 if len(lines)!=1:raise RuntimeError("exactly one case receipt required")
 native=json.loads(lines[0])
 if native.get("day")!=day or native.get("run")!=run:raise RuntimeError("native case identity mismatch")
 verdict=evaluate(native)
 names={row[1]:row[2] for row in stops}
 for x in verdict["unresolved_windows"]:
  x.update(from_name=names.get(x.get("from_station")),to_name=names.get(x.get("to_station")))
 return {"built_sha256":sha(exe),"fixture_sha256":fixture,"day":day,"run":run,"stops":stops,"verdict":verdict,"native":native,"formal_writes":0}
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--exe",type=P,default=GATED/"adaptive-batch-facility-gated-fast.exe")
 p.add_argument("--case",choices=("G7842","D7856"))
 p.add_argument("--day");p.add_argument("--run")
 p.add_argument("--label",required=True,choices=("baseline","candidate1","candidate2","regression1","regression2"))
 p.add_argument("--expect-whole",action="store_true");a=p.parse_args()
 keys={"G7842":("2026-12-02","GTFS:20261202:24000G784201"),"D7856":("2026-11-30","GTFS:20261130:38000D785610")}
 if a.case and not (a.day or a.run):day,run=keys[a.case]
 elif not a.case and a.day and a.run:day,run=a.day,a.run
 else:p.error("exactly one case or explicit day and run required")
 datetime.date.fromisoformat(day)
 base=P(__file__).resolve().parent
 with tempfile.TemporaryDirectory(dir=base) as w: out=execute(a.exe.resolve(strict=True),day,run,P(w))
 path=base/(a.label+"-"+run.replace(":","_")+".json")
 with path.open("x",encoding="utf-8") as f:json.dump(out,f,ensure_ascii=False,indent=2)
 v=out["verdict"]
 print(json.dumps({"receipt":str(path),"verdict":v},ensure_ascii=False))
 return 1 if a.expect_whole and not v["whole_planned_pass"] else 0
if __name__=="__main__":sys.exit(main())
