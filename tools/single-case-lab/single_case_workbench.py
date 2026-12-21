"""Read-only one-case orchestration. Never starts a batch or publishes a route."""
import argparse, hashlib, json, pathlib, subprocess, tempfile, time
from single_case import DB,DATA,SCOPE,execute,GATED
from wide_pilot import conn,solve as gap_search
from explicit_stop import solve as stop_search
from corridor_plan import solve as corridor_search
from reference_diagnostics import diagnosis
from signed_overlap import run as signed_overlap
from through_donor import probe as through_donor
from repair_existing import repair
from wide_pilot import Graph
P=pathlib.Path
ROOT=P(__file__).resolve().parent
CANONICAL=DATA/"packs"/SCOPE/"canonical.sqlite"
NATIVE=ROOT/"native-verify-7118e5d"/"target"/"debug"/"examples"/"single_case_verify.exe"
SEED=GATED/"adaptive-batch-facility-gated-fast.exe"
def read(p):return json.loads(P(p).read_bytes())
def valid_time_chain(r):return bool(r.get("strict_track_and_clock_chain") and r.get("station_seams_compatible") and all(z["strict"] for z in r.get("legs",[])))
def manifest_path(value):
 p=(ROOT/value).resolve()
 if not p.is_relative_to(ROOT):raise ValueError("path outside case files")
 return p
def verify(case,proposal,work,approved_direction=False):
 q={"day":case["day"],"run":case["run"],"legs":[{"clips":z["clips"]} for z in proposal["legs"]]}
 artifact=work/"one-proposal.json";artifact.write_text(json.dumps(q,separators=(",",":")),encoding="utf-8")
 cmd=[str(NATIVE),str(CANONICAL),str(DB),str(artifact)]
 if approved_direction:cmd.append(str(DATA/"research"/"congjiang-directed-edge-overrides-v1-20261220.sqlite"))
 r=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",timeout=95 if approved_direction else 35,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
 if r.returncode:raise RuntimeError(r.stderr[-2500:])
 return json.loads(r.stdout)
def work(spec,outdir,refresh=False):
 a=time.monotonic()
 if not refresh and not spec.get("baseline"):
  with conn(DB) as d:
   st=d.execute("SELECT s.seq,t.id,t.name,s.arrival,s.departure FROM run r JOIN stop s ON s.run=r.id JOIN station t ON t.id=s.station WHERE r.id=? AND r.day=? AND r.record='dated_plan' ORDER BY s.seq",(spec["run"],spec["day"])).fetchall()
  if len(st)<2:raise ValueError("unmatched exact operating-day key")
  b={"day":spec["day"],"run":spec["run"],"stops":st,"verdict":{"reason":"existing_first"}}
 elif refresh:
  with tempfile.TemporaryDirectory(dir=ROOT) as td:b=execute(SEED,spec["day"],spec["run"],P(td))
 else:
  b=read(manifest_path(spec["baseline"]))
  if (b["day"],b["run"])!=(spec["day"],spec["run"]):raise ValueError("baseline day/run mismatch")
 proof=[];proposal=None;v=None
 with tempfile.TemporaryDirectory(dir=ROOT) as td:
  w=P(td); retained=spec.get("reverse_witness")
  # Supplied complete geometry is tried first. Legacy diagnostic fixtures without
  # supplied geometry follow their specialised searches after this front gate.
  existing=read(manifest_path(spec["existing_route"])) if spec.get("existing_route") else None
  base=spec.get("repair_existing") or {}
  fixed,dv,trace=repair(b,base,lambda p:verify(b,p,w,approved_direction=spec.get("use_approved_direction_overlay") is True),existing)
  proof.append({"step":"verify_existing_repair_only_failed","trace":trace})
  if valid_time_chain(dv):proposal,v=fixed,dv
  elif existing is not None or spec.get("repair_existing") is not None or not spec.get("baseline"):proposal,v=fixed,dv
  if not proposal and retained:
   reverse=read(manifest_path(retained))
   if (reverse["day"],reverse["run"])!=(b["day"],b["run"]):raise ValueError("reversed proposal day/run mismatch")
   v=verify(b,reverse,w)
   proof.append({"step":"exact_reversed_station_sequence_witness","strict":valid_time_chain(v),"role_holds":[x["reason"] for x in v["legs"] if not x["strict"]]})
   if valid_time_chain(v):proposal=reverse
  if not proposal and spec.get("through_donor"):
   candidate,dv,trace=through_donor(b,spec["through_donor"],lambda p:verify(b,p,w))
   proof.append({"step":"same_day_donor_through_unbooked_stop","trace":trace})
   if dv is not None:
    v=dv
    if valid_time_chain(v):proposal=candidate
  if not proposal and spec.get("historical_geometry_candidate"):
   candidate=read(manifest_path(spec["historical_geometry_candidate"]))
   if (candidate["day"],candidate["run"])!=(b["day"],b["run"]):raise ValueError("historical geometry day/run mismatch")
   v=verify(b,candidate,w)
   proof.append({"step":"historical_geometry_independent_validation","strict":valid_time_chain(v),"held_legs":[x["index"] for x in v["legs"] if not x["strict"]]})
   if valid_time_chain(v):proposal=candidate
  if not proposal and spec.get("signed_overlap"):
   o=signed_overlap(b,spec["signed_overlap"])
   proof.append({"step":"signed_donors_common_directed_overlap","candidate":{k:v for k,v in o.items() if k!="legs"}})
   if o.get("legs"):
    v=verify(b,o,w,approved_direction=spec.get("use_approved_direction_overlay") is True)
    if valid_time_chain(v):proposal=o
  if not proposal and spec.get("corridor"):
   vals=[]
   for key in ("station_evidence","terminal_evidence"):
    p=manifest_path(spec[key]);vals.append(read(p)["details"])
    proof.append({"step":key,"digest":hashlib.sha256(p.read_bytes()).hexdigest(),"observations":len(vals[-1])})
   c=corridor_search(b,spec["corridor"],*vals)
   proof.append({"step":"joint_ordered_corridor","state":c["state"],"directions":c.get("directions_attempted"),"evidence":c.get("evidence"),"states":c.get("search_states")})
   if c.get("legs"):proposal=c;v=verify(b,c,w)
  elif not proposal:
   if spec.get("reference_diagnosis"):
    with conn(CANONICAL) as gg:
     trace,first=diagnosis(b,Graph(gg),lambda x: verify(b,x,w))
    proof.append({"step":"signed_donor_root_cause_probe","trace":trace})
    if first:proposal,v=first
   patch=gap_search(b) if not proposal else {"state":"exact_donor_revalidated","legs":[]}
   proof.append({"step":"signed_contact_gap_search","state":patch["state"],"part_metrics":patch.get("gap_metrics"),"outer_window":patch.get("outer_window")})
   if patch.get("legs"):
    b["pilot"]=patch;v=verify(b,patch,w)
    if valid_time_chain(v):proposal=patch
    elif len([x for x in v["legs"] if not x["strict"]])==2:
     with conn(CANONICAL) as g:c=stop_search(g,b,v)
     proof.append({"step":"explicit_stop_area_alternative","state":c["state"],"evidence":c.get("witness")})
     if c.get("legs"):proposal=c;v=verify(b,c,w)
 verified=bool(proposal and v and valid_time_chain(v))
 receipt={"run":b["run"],"day":b["day"],"baseline":b["verdict"]["reason"],"proposal_lines":(proposal or {}).get("named_lines"),"steps":proof,"native":v,"strict_planned_candidate":verified,"actual_dispatch_verified":False,"formal_writes":0,"elapsed_s":round(time.monotonic()-a,3)}
 outdir.mkdir(exist_ok=True,parents=True)
 with (outdir/"receipt.json").open("x",encoding="utf-8") as f:json.dump(receipt,f,ensure_ascii=False,separators=(",",":"))
 if proposal:
  candidate_name="proposal.json" if verified else "unresolved-candidate.json"
  with (outdir/candidate_name).open("x",encoding="utf-8") as f:json.dump({k:proposal[k] for k in ("day","run","legs")},f,separators=(",",":"))
 return receipt
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--case-file",required=True,type=P);p.add_argument("--out",required=True,type=P)
 p.add_argument("--refresh-baseline",action="store_true");p.add_argument("--expect-pass",action="store_true")
 k=p.parse_args();z=work(read(k.case_file),k.out,k.refresh_baseline)
 print(json.dumps({k:v for k,v in z.items() if k!="native"},ensure_ascii=False))
 return int(k.expect_pass and not z["strict_planned_candidate"])
if __name__=="__main__":raise SystemExit(main())
