use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OptionalExtension, params};
use serde_json::{Value,json};
use sha2::{Sha256,Digest};
use std::{collections::{BTreeMap,BTreeSet},sync::atomic::AtomicBool,time::{Instant,Duration}};
use super::{dual_boundary::{self,Boundary,Candidate,Limits,Request,Stage},seam,local_corridor};
#[path="adaptive_facility.rs"] pub(super) mod facility;

#[derive(Clone)]
struct Call { seq:u32, id:String, rail:Option<String>, name:String, arr:Option<i64>, dep:Option<i64> }
struct Ports { incoming:Vec<Boundary>, outgoing:Vec<Boundary>, lines:BTreeSet<String>, by_edge:BTreeMap<String,BTreeSet<String>>, evidence:BTreeSet<String> }
fn ports(g:&Connection,c:&Call)->Result<Ports>{
 let mut p=Ports{incoming:vec![],outgoing:vec![],lines:BTreeSet::new(),by_edge:BTreeMap::new(),evidence:BTreeSet::new()};
 let Some(rail)=c.rail.as_deref() else {return Ok(p)};
 let ns=crate::shared_corridor::place_members(g,rail)?; if !ns.is_empty(){p.evidence.insert("source_owned_track_nodes".into());}
 let mut q=g.prepare_cached("SELECT id,forward,reverse,1 FROM edge WHERE from_node=?1 UNION ALL SELECT id,forward,reverse,0 FROM edge WHERE to_node=?1 ORDER BY id")?;
 let mut l=g.prepare_cached("SELECT m.line_id FROM line_member m JOIN entity j ON j.id=m.line_id WHERE m.member_id=?1 AND j.kind='line' AND j.class='railway' AND j.status NOT IN ('planned','construction','disused','abandoned') ORDER BY m.line_id")?;
 for n in ns {
  for row in q.query_map([&n],|r|Ok((r.get::<_,String>(0)?,r.get::<_,bool>(1)?,r.get::<_,bool>(2)?,r.get::<_,bool>(3)?)))? {
   let (e,f,r,at_from)=row?;
   for x in l.query_map([&e],|r|r.get::<_,String>(0))? {let id=x?;p.lines.insert(id.clone());p.by_edge.entry(e.clone()).or_default().insert(id);}
   let frac=if at_from {0.0}else{1.0};
   if if at_from {f}else{r} {p.outgoing.push(Boundary{id:n.clone(),edge:e.clone(),forward:at_from,fraction:frac});}
   if if at_from {r}else{f} {p.incoming.push(Boundary{id:n.clone(),edge:e,forward:!at_from,fraction:frac});}
  }
 }
 Ok(p)
}
type Clip=(String,bool,f64,f64);
fn cut(g:&Connection,c:&Clip,arrival:bool)->Result<Option<Boundary>>{
 let f=if arrival{c.3}else{c.2};
 if !f.is_finite()||!(0.0..=1.0).contains(&f){return Ok(None)}
 let Some((a,b))=g.query_row("SELECT from_node,to_node FROM edge WHERE id=?1",[&c.0],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?))).optional()?else{return Ok(None)};
 let id=if f<=1e-8 {a}else if f>=1.-1e-8 {b}else{format!("track-cut:{}:{:.8}",c.0,f)};
 Ok(Some(Boundary{id,edge:c.0.clone(),forward:c.1,fraction:f}))
}
fn add_cut(g:&Connection,p:&mut Ports,b:Boundary,arrival:bool,source:&str)->Result<()>{
 let place=if arrival{&mut p.incoming}else{&mut p.outgoing};
 if !place.iter().any(|x|x.id==b.id&&x.edge==b.edge&&x.forward==b.forward&&(x.fraction-b.fraction).abs()<1e-8){place.insert(0,b.clone());}
 p.evidence.insert(source.into());
 let mut q=g.prepare_cached("SELECT e.id FROM line_member m JOIN entity e ON e.id=m.line_id WHERE m.member_id=?1 AND e.kind='line' AND e.class='railway' AND e.status NOT IN ('planned','construction','disused','abandoned')")?;
 for x in q.query_map([&b.edge],|r|r.get::<_,String>(0))?{let line=x?;p.lines.insert(line.clone());p.by_edge.entry(b.edge.clone()).or_default().insert(line);}
 Ok(())
}
fn recheck_saved(g:&Connection,n:&mut seam::Network<'_>,day:&str,clips:&[Clip],fast:bool,window:i64)->Result<((f64,f64),Option<&'static str>,Vec<Value>)>{
 recheck_with_passenger_lead(g,n,day,clips,fast,window,&BTreeSet::new(),false)
}
fn recheck_with_passenger_lead(g:&Connection,n:&mut seam::Network<'_>,day:&str,clips:&[Clip],fast:bool,window:i64,reviewed:&BTreeSet<String>,yard_label_only:bool)->Result<((f64,f64),Option<&'static str>,Vec<Value>)>{

 let cap:f64=if fast{380.}else{180.};
 let mut stats=(0.,0.);let mut notes=vec![];let mut seen=BTreeSet::new();
 for x in clips {
  if !seen.insert(&x.0){return Ok((stats,Some("repeated_track_in_leg"),notes))}
  let track=match super::track(g,&x.0){Ok(t)=>t,Err(_)=>return Ok((stats,Some("unavailable_canonical_track"),notes))};
  if !track.meters.is_finite()||track.meters<=0.||super::usable(&track,"rail",x.1).is_err(){return Ok((stats,Some("signed_status_or_direction_rejected"),notes))}
  let excluded_usage:bool=g.query_row("SELECT EXISTS(SELECT 1 FROM entity e JOIN source_object s ON e.source_ref=s.ref WHERE e.id=? AND json_extract(s.tags,'$.usage') IN ('industrial','military'))",[&x.0],|r|r.get(0))?;
  if excluded_usage||matches!(track.class.as_str(),"unknown"|"spur"|"freight")||track.class=="yard"&&!yard_label_only{return Ok((stats,Some("strict_track_role_rejected"),notes))}
  if track.class=="siding" || track.class=="yard" {
   notes.push(json!({"edge":x.0,"reason":if reviewed.contains(&x.0) {"reviewed_passenger_station_lead"} else if track.class=="yard" {"operating_yard_label"} else {"operating_siding"},"disposition":"note_only"}));
  }
  let date:Option<String>=g.query_row("SELECT CAST(json_extract(s.tags,'$.start_date') AS TEXT) FROM entity e JOIN source_object s ON e.source_ref=s.ref WHERE e.id=?",[&x.0],|r|r.get(0)).optional()?.flatten();
  if date.as_deref().is_some_and(|s|chrono::NaiveDate::parse_from_str(s,"%Y-%m-%d").is_ok()&&s>day){return Ok((stats,Some("future_track"),notes))}
  if !x.2.is_finite()||!x.3.is_finite()||!(0.0..=1.0).contains(&x.2)||!(0.0..=1.0).contains(&x.3)||(x.3>x.2)!=x.1||(x.3-x.2).abs()<1e-9{return Ok((stats,Some("invalid_signed_clip"),notes))}
  let m=track.meters*(x.3-x.2).abs();stats.0+=m;stats.1+=3.6*m/track.max_speed.unwrap_or(if matches!(track.class.as_str(),"siding"|"yard"){45.}else{cap}).min(cap);
 }
 for p in clips.windows(2){
  if n.contact(&p[0],&p[1]).is_err(){return Ok((stats,Some("canonical_contact_rejected"),notes))}
  if p[0].0!=p[1].0{
   let Some(x)=cut(g,&p[0],true)? else{return Ok((stats,Some("canonical_contact_rejected"),notes))};
   if !(x.fraction<=1e-8||x.fraction>=1.-1e-8){return Ok((stats,Some("canonical_contact_rejected"),notes))}
   use local_corridor::TransferEvidence::*;
   match local_corridor::transfer_evidence(g,&p[0].0,&p[1].0,&x.id)? {
    Supported=>{},
    InvalidPhysicalContact=>return Ok((stats,Some("canonical_contact_rejected"),notes)),
    DiamondTurn=>return Ok((stats,Some("known_flat_crossing_turn"),notes)),
    RepeatedRail=>return Ok((stats,Some("repeated_track_in_leg"),notes)),
   }
  }
 }
 if !stats.1.is_finite()||stats.1>window as f64||!(if yard_label_only {n.validates_partial_with_yard_label(clips,fast,window)} else {n.validates_partial(clips,fast,window,&BTreeSet::new())}){return Ok((stats,Some("dated_running_bound_rejected"),notes))}
 let strict_hold=notes.iter().any(|z|z["disposition"]=="connection_evidence_required").then_some("junction_connection_unverified");
 Ok((stats,strict_hold,notes))
}
fn add_verified_cuts(g:&Connection,t:&Connection,day:&str,id:&str,calls:&[Call],sp:&mut[Ports],fast:bool)->Result<(Vec<Vec<Candidate>>,Vec<Vec<Candidate>>,Vec<Value>)>{
 let mut saved:Vec<Vec<Candidate>>=(0..calls.len()-1).map(|_|vec![]).collect();let mut ordinary_saved=saved.clone();let mut audit=vec![];
 let mut n=seam::Network::new(g);
 let has_reuse=t.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='train_motion_reuse')",[],|r|r.get::<_,bool>(0))?;
 let reused=if has_reuse{
  t.query_row("SELECT s.id,s.day FROM train_motion_reuse p JOIN run r ON r.id=p.target_run
     JOIN run s ON s.id=p.source_run AND s.day=p.source_day
     WHERE p.target_run=?1 AND p.target_day=?2 AND r.day=p.target_day AND r.record='dated_plan' AND s.record='dated_plan'
      AND r.corridor=s.corridor AND r.code=s.code AND r.departure=s.departure AND r.arrival=s.arrival
      AND length(p.proof_sha256)=64 AND lower(p.proof_sha256) NOT GLOB '*[^0-9a-f]*'
      AND NOT EXISTS(SELECT seq, station, arrival, departure FROM stop WHERE run=r.id EXCEPT SELECT seq, station, arrival, departure FROM stop WHERE run=s.id)
      AND NOT EXISTS(SELECT seq, station, arrival, departure FROM stop WHERE run=s.id EXCEPT SELECT seq, station, arrival, departure FROM stop WHERE run=r.id)",
     params![id,day],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?))).optional()?
 }else{None};
 let mut same=t.prepare_cached("SELECT DISTINCT l.edges FROM run r JOIN corridor c ON c.id=r.corridor
   JOIN motion m ON m.run=?8 AND m.day=?9 AND m.stationary=0 JOIN leg l ON l.id=m.leg
   WHERE r.id=?1 AND r.day=?2 AND r.record='dated_plan' AND c.verification='automatic_reference' AND instr(c.source,'模拟')=0 AND instr(lower(c.source),'simulation')=0
    AND l.origin=?3 AND l.destination=?4 AND m.start=?5 AND m.end=?6
    AND json_extract(c.parts,'$['||?7||']')=l.id LIMIT 3")?;
 let mut donor=t.prepare_cached("SELECT DISTINCT l.edges,s.departure,u.arrival FROM run r
   JOIN corridor c ON c.id=r.corridor JOIN stop s ON s.run=r.id AND s.station=?3
   JOIN stop u ON u.run=r.id AND u.seq=s.seq+1 AND u.station=?4
   JOIN motion m ON m.run=r.id AND m.day=r.day AND m.stationary=0 AND m.start=s.departure AND m.end=u.arrival
   JOIN leg l ON l.id=m.leg AND l.origin=s.station AND l.destination=u.station
   WHERE r.day=?2 AND r.record='dated_plan' AND r.id<>?1 AND c.verification='automatic_reference' AND instr(c.source,'模拟')=0 AND instr(lower(c.source),'simulation')=0
   AND json_extract(c.parts,'$['||s.seq||']')=l.id AND s.departure<u.arrival ORDER BY r.id,l.id LIMIT 8")?;
 let start=Instant::now();
 for (i,v) in calls.windows(2).enumerate(){
  if start.elapsed()>Duration::from_secs(4){break}
  let a=&v[0];let b=&v[1];let Some(sec)=leg_seconds((a.arr,a.dep),(b.arr,b.dep),i,calls.len())else{continue};
  let mine=same.query_map(params![id,day,a.id,b.id,a.dep,b.arr,i as i64,id,day],|r|r.get::<_,String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?;
  let mut candidates=mine.into_iter().map(|s|(s,sec,"same_dated_run_signed_leg_cut")).collect::<Vec<_>>();
  if candidates.is_empty(){
   if let Some((source,source_day))=&reused {
    candidates.extend(same.query_map(params![id,day,a.id,b.id,a.dep,b.arr,i as i64,source,source_day],|r|r.get::<_,String>(0))?
      .collect::<rusqlite::Result<Vec<_>>>()?.into_iter().map(|s|(s,sec,"same_dated_run_verified_motion_reuse_cut")));
   }
  }
  if candidates.is_empty()&&(sp[i].outgoing.is_empty()||sp[i+1].incoming.is_empty()){
   candidates.extend(donor.query_map(params![id,day,a.id,b.id],|r|Ok((r.get(0)?,r.get::<_,i64>(2)?-r.get::<_,i64>(1)?,"same_day_formal_donor_signed_cut")))? .collect::<rusqlite::Result<Vec<_>>>()?);
  }
  for (s,window,evidence) in candidates {
   let Ok(clips)=serde_json::from_str::<Vec<Clip>>(&s)else{continue};
   let (Some(a),Some(b))=(clips.first(),clips.last())else{continue};
   let same_run=evidence.starts_with("same_dated_run_");
   let ordinary=n.validates_partial(&clips,fast,window,&BTreeSet::new());
   let ((meters,min_seconds),failure,notes)=if same_run{recheck_saved(g,&mut n,day,&clips,fast,window)?}else{((0.,0.),None,vec![])};
   if same_run {audit.push(json!({"leg":i,"origin":v[0].id,"destination":v[1].id,"stored_signed_clips":clips.len(),"ordinary_validation":ordinary,"strict_validation_failure":failure,"junction_notes":notes,"source":evidence,"checked_motion_owner":if evidence.ends_with("reuse_cut"){reused.as_ref().map(|(r,d)|json!([r,d]))}else{Some(json!([id,day]))}}));}
   if !ordinary{continue}
   if let (Some(x),Some(y))=(cut(g,a,false)?,cut(g,b,true)?) {
    add_cut(g,&mut sp[i],x.clone(),false,evidence)?;add_cut(g,&mut sp[i+1],y.clone(),true,evidence)?;
    if same_run {
     let exact=Candidate{inbound:x,outbound:y,clips,meters,geodesic_meters:0.,minimum_running_seconds:min_seconds,stage:usize::MAX};
     // This vector checks immutable historical references only. Never merge
     // its lower-tier candidates into the strict search or publication path.
     ordinary_saved[i].push(exact.clone());
     if failure.is_none(){saved[i].push(exact);}
    }
   }
  }
 }
 Ok((saved,ordinary_saved,audit))
}
fn equal_join(g:&Connection,n:&mut seam::Network<'_>,a:&Candidate,b:&Candidate,strict:bool)->bool{
 if a.outbound.id!=b.inbound.id{return false}
 let (Some(x),Some(y))=(a.clips.last(),b.clips.first()) else{return false};
 n.contact(x,y).is_ok() && (!strict || x.0==y.0 || local_corridor::check_transfer(g,&x.0,&y.0,&a.outbound.id).is_ok())
}
fn chain(g:&Connection,layers:&[Vec<Candidate>])->Option<Vec<usize>>{join_layers(g,layers,true)}
fn join_layers(g:&Connection,layers:&[Vec<Candidate>],strict:bool)->Option<Vec<usize>>{
 if layers.is_empty() || layers.iter().any(Vec::is_empty){return None}
 let mut n=seam::Network::new(g);let mut prior=vec![true;layers[0].len()];let mut parents=vec![];
 for pair in layers.windows(2){
  let prev=pair[0].iter().zip(&prior).enumerate();
  let step:Vec<_>=pair[1].iter().map(|b|prev.clone().find_map(|(i,(a,ok))|(*ok&&equal_join(g,&mut n,a,b,strict)).then_some(i))).collect();
  prior=step.iter().map(Option::is_some).collect();
  if !prior.iter().any(|x|*x){return None}
  parents.push(step);
 }
 let mut k=prior.iter().position(|x|*x)?;let mut order=vec![k];
 for row in parents.iter().rev(){k=row[k]?;order.push(k)}
 order.reverse();Some(order)
}
fn start_node(g:&Connection,c:&Clip)->Result<String>{
 Ok(g.query_row("SELECT from_node,to_node FROM edge WHERE id=?",[&c.0],|r|r.get(if c.1{0}else{1}))?)
}
fn render(g:&Connection,calls:&[Call],clips:&[&Clip],catalog:Option<&facility::Catalog>)->Result<(Vec<Value>,Vec<Value>)>{
 let mut q=g.prepare_cached("SELECT e.id,e.name FROM line_member m JOIN entity e ON e.id=m.line_id WHERE m.member_id=?1 AND e.kind='line' AND e.class='railway' AND e.status NOT IN ('planned','construction','disused','abandoned') ORDER BY e.id")?;
 let mut lines=Vec::new();
 for c in clips{lines.push(q.query_map([&c.0],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?)))?.collect::<rusqlite::Result<BTreeMap<_,_>>>()?);}
 let mut rows=vec![];let mut gaps=vec![];let mut last:Option<String>=None;let mut pending_since:Option<usize>=None;
 for (i,choices) in lines.iter().enumerate(){
  let selected=last.as_ref().filter(|id|choices.contains_key(*id)).or_else(||{
   if choices.len()==1{return choices.keys().next()}
   let mut iter=choices.keys().filter(|id|lines.get(i+1).is_some_and(|m|m.contains_key(*id)));
   let id=iter.next()?;iter.next().is_none().then_some(id)
  });
  if i==0 {
   rows.push(json!({"point_id":start_node(g,clips[i])?,"place_id":calls[0].rail,"name":calls[0].name,
    "line_id":selected,"line_name":selected.and_then(|x|choices.get(x)),
    "status":if selected.is_some(){"known_line"}else{"line_ownership_pending"},"clip_index":i}));
  }
  let Some(line)=selected else{pending_since.get_or_insert(i);continue};
  if let Some(first)=pending_since.take(){
   gaps.push(json!({"from_clip":first,"to_clip":i-1,"before_line":last,"after_line":line,
    "status":if last.as_ref()==Some(line){"unlabelled_same_line_seam"}else{"transition_location_unverified"}}));
  }else if i>0 && last.as_ref().is_some_and(|prior|prior!=line) {
   let node=start_node(g,clips[i])?;
   let direct=crate::shared_corridor::node_place(g,&node)?;
   let reviewed=if direct.is_none(){catalog.and_then(|x|x.named_joint(g,&node,clips[i-1],clips[i]))}else{None};
   let provenance=if direct.is_some(){Some("mapped_place_source")}else if reviewed.is_some(){Some("exact_signed_facility_pair_on_verified_path")}else{None};
   let named=direct.or(reviewed);
   rows.push(json!({"point_id":node,"place_id":named.as_ref().map(|v|&v.0),"name":named.as_ref().map(|v|&v.1),"facility_owner_evidence":provenance,
    "line_id":line,"line_name":choices.get(line),"status":if named.is_some(){"known_line"}else{"endpoint_ownership_pending"},"clip_index":i}));
  }
  last=Some(line.clone());
 }
 if let Some(first)=pending_since{
  gaps.push(json!({"from_clip":first,"to_clip":clips.len()-1,"before_line":last,"after_line":null,"status":"line_ownership_pending"}));
 }
 let c=calls.last().unwrap();rows.push(json!({"place_id":c.rail,"name":c.name,"status":"terminal"}));Ok((rows,gaps))
}


fn fingerprint(scope:&str,day:&str,run:&str,request:&Value)->String{
 format!("{:x}",Sha256::digest(json!(["adaptive-train-v1",scope,day,run,request]).to_string().as_bytes()))
}
fn canonical_scope(g:&Connection)->Option<String>{
 // A temp graph override could change effective directions/lifecycle without altering the file.
 // Until its contents have a trusted common digest, publish no persistent reuse key.
 if g.query_row("SELECT count(*) FROM sqlite_temp_schema",[],|r|r.get::<_,i64>(0)).ok()?!=0{return None}
 let file:String=g.query_row("SELECT file FROM pragma_database_list WHERE name='main'",[],|r|r.get(0)).ok()?;
 let path=std::path::Path::new(&file);
 if path.file_name()?.to_str()?!="canonical.sqlite"{return None}
 let mf=path.with_file_name("manifest.json");
 if std::fs::metadata(&mf).ok()?.len()>1_000_000{return None}
 let body=std::fs::read(mf).ok()?;
 let j:Value=serde_json::from_slice(&body).ok()?;
 let base=j["files"]["canonical.sqlite"].as_str()?;
 if base.len()!=64 || !base.bytes().all(|x|x.is_ascii_hexdigit()){return None}
 let m=std::fs::metadata(path).ok()?;
 let stamp=m.modified().ok()?.duration_since(std::time::UNIX_EPOCH).ok()?.as_nanos();
 Some(format!("{}:{}:{}:{}:{:x}",j["snapshot"].as_str()?,base,m.len(),stamp,Sha256::digest(&body)))
}
fn leg_seconds(a:(Option<i64>,Option<i64>),b:(Option<i64>,Option<i64>),i:usize,n:usize)->Option<i64>{
 let (dep,arr)=(a.1?,b.0?);
 if i>0 && a.0.is_none_or(|x|x<0||x>dep) {return None}
 if i+2<n && b.1.is_none_or(|x|x<arr||x>86400*14) {return None}
 if dep<0||arr>86400*14||arr<=dep{return None}
 Some(arr-dep)
}
#[cfg(test)]
mod tests{
 use super::*;
 #[test] fn exact_reuse_key_is_scope_day_and_clock_sensitive(){
  let a=json!({"leg":[["edge",true,0]],"seconds":120});
  let b=json!({"leg":[["edge",true,0]],"seconds":121});
  let k=fingerprint("scope1","2026-12-21","r",&a);
  assert_ne!(k,fingerprint("scope2","2026-12-21","r",&a));
  assert_ne!(k,fingerprint("scope1","2026-12-22","r",&a));
  assert_ne!(k,fingerprint("scope1","2026-12-21","r",&b));
  assert_eq!(k,fingerprint("scope1","2026-12-21","r",&a));
 }
 #[test] fn intervals_keep_real_dwell_cross_midnight_and_optional_terminal_fields(){
  assert_eq!(leg_seconds((None,Some(86340)),(Some(86460),None),0,2),Some(120));
  assert_eq!(leg_seconds((None,Some(86340)),(Some(60),None),0,2),None);
  assert_eq!(leg_seconds((None,Some(7)),(Some(42),None),1,3),None);
  assert_eq!(leg_seconds((None,Some(7)),(Some(42),Some(41)),0,3),None);
 }
 #[test] fn wrong_operating_day_and_other_record_rejected_before_graph_lookup()->Result<()>{
  let d=Connection::open_in_memory()?;d.execute_batch("CREATE TABLE run(id,day,record,code,stop_count); INSERT INTO run VALUES('id','2026-12-21','dated_plan','G1',2),('bad','2026-12-20','live','G2',2);")?;
  assert!(run(&d,&d,"2026-12-20","id",None).unwrap_err().to_string().contains("exact_operating_day"));
  assert!(run(&d,&d,"2026-12-20","bad",None).unwrap_err().to_string().contains("exact_operating_day"));Ok(())
 }
}

// Verified date-specific renumbering: preserve all previous classes; T/K alone never implies a fast train.
fn dated_verified_fast(t:&Connection,day:&str,key:&str,code:&str)->bool {
 if matches!(code.as_bytes().first(),Some(b'G'|b'D'|b'C'|b'S')) {return true}
 if day<"2026-12-28" || !matches!(code.as_bytes().first(),Some(b'T'|b'K')) || !key.starts_with("GTFS:") {return false}
 let Some(template)=key.splitn(3,':').nth(2) else {return false};
 let meta=t.query_row("SELECT category,source FROM run WHERE id=?1 AND day=?2 AND code=?3 AND record='dated_plan'",params![key,day,code],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?)));
 let Ok((cat,source))=meta else{return false};
 if cat!=format!("高速动车({})",&code[0..1]) || source!="plan:GTFS-PASSENGER:20261224:post1228-additive" {return false}
 let Ok(mut stmt)=t.prepare_cached("SELECT station,arrival,departure FROM stop WHERE run=?1 ORDER BY seq") else{return false};
 let Ok(iter)=stmt.query_map([key],|r|Ok((r.get::<_,String>(0)?,r.get::<_,Option<i64>>(1)?,r.get::<_,Option<i64>>(2)?))) else{return false};
 let Ok(stops)=iter.collect::<rusqlite::Result<Vec<_>>>() else{return false};
 let Ok(raw)=serde_json::to_vec(&stops) else{return false};
 let token=format!("{}\t{}\t{:x}",code,template,Sha256::digest(raw));
 static TOKENS:std::sync::OnceLock<std::collections::HashSet<&'static str>>=std::sync::OnceLock::new();
 TOKENS.get_or_init(||include_str!("dated_verified_fast.tsv").lines().collect()).contains(token.as_str())
}

pub(crate) fn run(g:&Connection,timetable:&Connection,day:&str,run:&str,focus:Option<u32>)->Result<Value>{
 ensure!(chrono::NaiveDate::parse_from_str(day,"%Y-%m-%d").is_ok_and(|d|d.to_string()==day),"invalid_operating_day");
 let (code,count):(String,u32)=timetable.query_row("SELECT code,stop_count FROM run WHERE id=?1 AND day=?2 AND record='dated_plan'",params![run,day],|r|Ok((r.get(0)?,r.get(1)?))).optional()?.context("run_not_found_for_exact_operating_day")?;
 let count=count as usize;
 ensure!((2..=256).contains(&count),"invalid_or_oversized_stop_sequence");
 let mut stmt=timetable.prepare_cached("SELECT s.seq,s.station,t.rail_id,t.name,s.arrival,s.departure FROM stop s JOIN station t ON t.id=s.station WHERE s.run=? ORDER BY s.seq LIMIT 257")?;
 let calls=stmt.query_map([run],|r|Ok(Call{seq:r.get(0)?,id:r.get(1)?,rail:r.get(2)?,name:r.get(3)?,arr:r.get(4)?,dep:r.get(5)?}))?.collect::<rusqlite::Result<Vec<_>>>()?;
 ensure!(calls.len()==count&&calls.iter().enumerate().all(|(i,c)|c.seq as usize==i),"invalid_stop_sequence");
 ensure!(focus.is_none_or(|x|x<count as u32),"invalid_focus_sequence");
 let mut sp=calls.iter().map(|c|ports(g,c)).collect::<Result<Vec<_>>>()?;
 let catalog=facility::Catalog::open(g);
 let place_ids=calls.iter().map(|c|c.rail.clone().unwrap_or_default()).collect::<Vec<_>>();
 let facility_calls=catalog.as_ref().map(|c|c.calls(g,&place_ids)).unwrap_or_else(||(0..count).map(|_|facility::CallEvidence::default()).collect());
 let fast=dated_verified_fast(timetable,day,run,&code);
 let (saved,ordinary_saved,saved_reference_audit)=add_verified_cuts(g,timetable,day,run,&calls,&mut sp,fast)?;
 let stored_corridor:Option<String>=timetable.query_row("SELECT corridor FROM run WHERE id=? AND day=?",params![run,day],|r|r.get(0))?;
 let preserved_chain=chain(g,&saved);
 let ordinary_preserved_chain=join_layers(g,&ordinary_saved,false);
 let mut windows=vec![];let mut macro_hypotheses=vec![];let mut clocks=vec![];
 for (i,p) in calls.windows(2).enumerate(){
  let a=&p[0];let b=&p[1];let t=leg_seconds((a.arr,a.dep),(b.arr,b.dep),i,count);
  clocks.push(t);
  let common=sp[i].lines.intersection(&sp[i+1].lines).collect::<Vec<_>>();
  macro_hypotheses.push(json!({"from_seq":a.seq,"to_seq":b.seq,"common_lines":common,"from_facility_hint":facility_calls[i].summary(),"to_facility_hint":facility_calls[i+1].summary(),"hypothesis":if sp[i].lines.is_empty()||sp[i+1].lines.is_empty(){"line_evidence_absent"}else if common.is_empty(){"check_line_change"}else{"check_same_line_first"},"hard_graph_constraint":false}));
  windows.push(json!({"from_seq":a.seq,"to_seq":b.seq,"from_station":a.id,"to_station":b.id,"departure_ports":sp[i].outgoing.len(),"arrival_ports":sp[i+1].incoming.len(),"available_s":t,"from_boundary_evidence":sp[i].evidence,"to_boundary_evidence":sp[i+1].evidence,"status":if t.is_none(){"clock_unverified"}else if sp[i].outgoing.is_empty()||sp[i+1].incoming.is_empty(){"station_contacts_unverified"}else{"search_pending"}}));
 }

 let mut layers=saved;let mut path=preserved_chain.clone();
 let start=Instant::now();let cancel=AtomicBool::new(false);let mut exhausted=false;
 let mut order:Vec<_>=(0..count-1).collect();
 let macro_centers:Vec<_>=(0..count-1).filter(|i|sp[*i].lines.is_disjoint(&sp[*i+1].lines)||focus.is_some_and(|f|f==*i as u32||f==*i as u32+1)).collect();
 let reliable=|j:usize| !sp[j].outgoing.is_empty()&&(j==0||!sp[j].incoming.is_empty());
 let mut macro_attempts=vec![];
 if let Some(f)=focus{order.sort_by_key(|i|(*i as u32).abs_diff(f));}
 'stages:for (tier,port_limit) in [8usize,32,128].into_iter().enumerate(){
  if path.is_some(){break}
  let mut widened=Vec::<(usize,usize,usize)>::new();
  for &center in &macro_centers{
   // The last leg leaves the lower boundary on its departure port; all actual calls between boundaries still remain constraints.
   let wanted_lo=center.saturating_sub(tier);
   let wanted_hi=(center+1+tier).min(count-1);
   let lo=(0..=wanted_lo).rev().find(|j|reliable(*j)).unwrap_or(wanted_lo);
   let hi=(wanted_hi..count-1).find(|j|reliable(*j)).unwrap_or(wanted_hi);
   widened.push((center,lo,hi));
  }
  let mut tier_order=vec![];
  for &(_,lo,hi) in &widened{
   for i in lo..=(hi.min(count-2)){if !tier_order.contains(&i){tier_order.push(i)}}
  }
  for &i in &order{if !tier_order.contains(&i){tier_order.push(i)}}
  for &i in &tier_order {
   let Some(time)=clocks[i] else{continue};
   if sp[i].outgoing.is_empty()||sp[i+1].incoming.is_empty(){continue}
   if start.elapsed()>Duration::from_secs(24){exhausted=true;break 'stages}
   let shared=sp[i].lines.intersection(&sp[i+1].lines).cloned().collect::<BTreeSet<_>>();
   let ordered=|p:&Ports,src:&[Boundary],h:&facility::CallEvidence,departure:bool|{
    let mut v=src.to_vec();
    v.sort_by_key(|x|(!p.by_edge.get(&x.edge).is_some_and(|m|!m.is_disjoint(&shared)),!h.preferred(&x.id,&x.edge,x.forward,departure),x.id.clone(),x.edge.clone(),x.forward));
    v.truncate(port_limit);v
   };
   let req=Request{operating_day:Some(day.into()),fast,stages:vec![Stage{
    inbound:ordered(&sp[i],&sp[i].outgoing,&facility_calls[i],true),outbound:ordered(&sp[i+1],&sp[i+1].incoming,&facility_calls[i+1],false),
    limits:Limits{max_running_seconds:(time as f64).min(86_400.),max_meters:(time as f64*115.).min(300_000.),max_states:20_000*(tier+1),max_depth:1800,max_candidates:24,max_wall_ms:2500},
   }]};
   let found=dual_boundary::search(g,&req,&cancel)?;
   for c in found.candidates{if !layers[i].iter().any(|x|x.clips==c.clips){layers[i].push(c)}}
   windows[i]["search_layers"]=json!(tier+1);
   windows[i]["switch_facility_search"]=json!(found.stages.iter().map(|s|json!({
      "consulted_nodes":s.consulted_switch_nodes,"limited":s.switch_facility_limit,"contexts":s.switch_facilities,"confirmed_signed_pairs":s.confirmed_signed_facility_pairs,
      "authority":"exact associations rank equal-cost search only; proximity hints never authorize movement"
   })).collect::<Vec<_>>());
   if found.status=="search_limited" {windows[i]["search_limited"]=json!(true);}
   windows[i]["candidate_count"]=json!(layers[i].len());
   windows[i]["status"]=json!(if !layers[i].is_empty(){"local_candidate"}else{found.status});
  }
  for (center,lo,hi) in widened {
   let last=hi.min(count-2);
   let window_chain=chain(g,&layers[lo..=last]);
   let departure_edge=window_chain.as_ref().and_then(|v|v.last()).and_then(|k|(hi<count-1).then_some(&layers[last][*k].inbound.edge));
   let downstream_lines=departure_edge.and_then(|e|sp[hi].by_edge.get(e));
   let target_lines=if hi+1<count{sp[hi].lines.intersection(&sp[hi+1].lines).collect::<Vec<_>>()}else{Vec::new()};
   let downstream_status=if hi+1==count{"terminal"}else if target_lines.is_empty(){"line_hypothesis_unbound"}
      else if downstream_lines.is_some_and(|a|target_lines.iter().any(|x|a.contains(*x))){"observed_on_hypothesized_line"}
      else if downstream_lines.is_some(){"observed_alternative_line"}else{"downstream_edge_unverified"};
   macro_attempts.push(json!({"center_seq":center,"tier":tier+1,"upper_seq":lo,"lower_seq":hi,
    "terminal_fallback":hi==count-1,"departure_edge":departure_edge,"observed_downstream_lines":downstream_lines,"hypothesized_downstream_lines":target_lines,"downstream_status":downstream_status,
    "mandatory_call_seqs":(lo..=(last+1)).collect::<Vec<_>>(),"joined_window_candidate":window_chain.is_some(),
    "publication_authorized":false}));
  }
  path=chain(g,&layers);if path.is_some(){break}
 }
 let mut channel_rows=vec![];let mut channel_details=vec![];let mut geometry=vec![];
 if let Some(p)=&path {
  let clips=p.iter().enumerate().flat_map(|(i,j)|layers[i][*j].clips.iter()).collect::<Vec<_>>();
  (channel_rows,channel_details)=render(g,&calls,&clips,catalog.as_ref())?;
  geometry=p.iter().enumerate().map(|(i,j)|json!({"from_seq":calls[i].seq,"to_seq":calls[i+1].seq,"clips":layers[i][*j].clips,"witness_source":if layers[i][*j].stage==usize::MAX{"same_saved_dated_reference"}else{"new_adaptive_search"}})).collect();
 }
 let passed=path.is_some();
 let reuse_key=if passed && !exhausted {canonical_scope(g).map(|scope|{
   let pack_ports=|v:&[Boundary]|v.iter().map(|b|json!([b.id,b.edge,b.forward,b.fraction])).collect::<Vec<_>>();
   let boundary=sp.iter().zip(&facility_calls).map(|(p,h)|json!([pack_ports(&p.incoming),pack_ports(&p.outgoing),p.incoming.iter().map(|x|h.preferred(&x.id,&x.edge,x.forward,false)).collect::<Vec<_>>(),p.outgoing.iter().map(|x|h.preferred(&x.id,&x.edge,x.forward,true)).collect::<Vec<_>>()])).collect::<Vec<_>>();
   let schedule=calls.iter().map(|c|json!([c.seq,c.id,c.rail,c.arr,c.dep])).collect::<Vec<_>>();
   fingerprint(&scope,day,run,&json!({"schedule":schedule,"boundary":boundary,"clock_inputs":clocks,"focus_seq":focus,"fast":fast,"limits":[8,32,128,20000,1800,24,2500,24000,300000,86400]}))
 })} else {None};
 let physical_reuse_key=if reuse_key.is_some(){canonical_scope(g).map(|scope|{
   let ports=|v:&[Boundary]|v.iter().map(|b|json!([b.id,b.edge,b.forward,b.fraction])).collect::<Vec<_>>();
   let receipt=sp.iter().zip(&calls).zip(&facility_calls).map(|((p,c),h)|json!([c.seq,c.id,c.rail,ports(&p.incoming),ports(&p.outgoing),p.incoming.iter().map(|x|h.preferred(&x.id,&x.edge,x.forward,false)).collect::<Vec<_>>(),p.outgoing.iter().map(|x|h.preferred(&x.id,&x.edge,x.forward,true)).collect::<Vec<_>>()])).collect::<Vec<_>>();
   fingerprint(&scope,day,"physical", &json!({"stops_and_ports":receipt,"leg_seconds":clocks,"fast":fast,"budget":[8,32,128,20000,1800,24,2500,24000,300000,86400]}))
 })}else{None};
 let reason=if passed{"verified_whole_planned_candidate"}else if clocks.iter().any(Option::is_none){"clock_unverified"}else if exhausted{"search_limited"}else if layers.iter().any(Vec::is_empty){"unresolved_interval"}else{"no_continuous_whole_candidate"};
 Ok(json!({"day":day,"run":run,"facility_census":catalog.as_ref().map(|x|x.identity()).unwrap_or_else(||json!({"status":"not_configured_or_scope_mismatch","location_hints_only":true})),"macro_hypotheses":macro_hypotheses,"macro_windows":macro_attempts,"windows":windows,"whole_passed":passed,"channel_rows":channel_rows,"channel_details":channel_details,
  "reason":reason,"geometry":geometry,"existing_reference":{"id":stored_corridor,"unchanged":stored_corridor.is_some(),"ordinary_whole_replay":ordinary_preserved_chain.is_some(),"strict_whole_replay":preserved_chain.is_some(),"replay_policy":if ordinary_preserved_chain.is_some(){"retained_reference"}else{"no_verified_retained_replay"},"junction_note_count":saved_reference_audit.iter().filter_map(|x|x["junction_notes"].as_array()).map(Vec::len).sum::<usize>(),"interval_audit":saved_reference_audit,"publication_authorized":false},"candidate_reuse_key":reuse_key,"physical_reuse_key":physical_reuse_key,"reuse_requires_strict_revalidation":true,"strict_validation":{"read_only":true,"whole_chain":passed,"all_required_clocks_present":clocks.iter().all(Option::is_some),"all_timetable_calls_required":true,"actual_dispatch_verified":false,"exact_platform_verified":false,"publication_authorized":false,"search_limited":exhausted}}))
}

fn scheduled_same_berth_reversal(g:&Connection,a:&Clip,b:&Clip,arrival:Option<i64>,departure:Option<i64>)->bool{
 // Reverse only at a scheduled passenger call on the exactly same signed berth cut.
 if !arrival.zip(departure).is_some_and(|(a,b)|b>a) || a.0!=b.0||a.1==b.1||(a.3-b.2).abs()>1.0e-7||!a.3.is_finite(){return false}
 let Ok(t)=super::track(g,&a.0)else{return false};
 super::usable(&t,"rail",a.1).is_ok()&&super::usable(&t,"rail",b.1).is_ok()
}
/// Read-only independent pilot check; never publishes a candidate.
pub(crate) fn verify_pilot(g:&Connection,t:&Connection,day:&str,key:&str,legs:Vec<Vec<Clip>>)->Result<Value>{
 let (code,count):(String,u32)=t.query_row("SELECT code,stop_count FROM run WHERE id=?1 AND day=?2 AND record='dated_plan'",params![key,day],|r|Ok((r.get(0)?,r.get(1)?)))?;
 ensure!(count>=2&&count as usize==legs.len()+1,"wrong_stop_count");
 let mut q=t.prepare("SELECT seq, arrival, departure, station FROM stop WHERE run=?1 ORDER BY seq")?;
 let stops=q.query_map([key],|r| Ok((r.get::<_,u32>(0)?,r.get::<_,Option<i64>>(1)?,r.get::<_,Option<i64>>(2)?,r.get::<_,String>(3)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
 ensure!(stops.len()==count as usize && stops.iter().enumerate().all(|(i,z)|i==z.0 as usize),"invalid_stop_sequence");
 let fast=dated_verified_fast(t,day,key,&code);
 let mut n=seam::Network::new(g);
 let mut reports=Vec::new();let mut joins=Vec::new();let mut compatible=true;
 for (i,c) in legs.iter().enumerate(){
  let secs=leg_seconds((stops[i].1,stops[i].2),(stops[i+1].1,stops[i+1].2),i,stops.len());
  ensure!(c.len()<=6000,"invalid_clip_count");
  if let Some(s)=secs.filter(|_|!c.is_empty()){
   let yard_label_only=std::env::var_os("RAILSCOPE_SIX_STEP_OPERATING_YARD_NOTE").is_some_and(|v|v=="1");
   let ((m,mut sec),mut hold,notes)=recheck_with_passenger_lead(g,&mut n,day,c,fast,s,&BTreeSet::new(),yard_label_only)?;
   // For newly verified T/K identities preserve the stricter, separately tested speed ceilings.
   if hold.is_none() && fast && matches!(code.as_bytes().first(),Some(b'T'|b'K')) {
    let cap=if code.starts_with('T'){300.0_f64}else{250.0_f64};
    let mut actual=0.0_f64;
    for x in c {let tr=super::track(g,&x.0)?;let speed=tr.max_speed.unwrap_or(if matches!(tr.class.as_str(),"siding"|"yard"){45.0}else{cap}).min(cap);actual+=3.6*tr.meters*(x.3-x.2).abs()/speed;}
    sec=sec.max(actual);
    if !sec.is_finite()||sec>s as f64{hold=Some("dated_running_bound_rejected_new_speed_class");}
   }
   let baseline=if yard_label_only {n.validates_partial_with_yard_label(c,fast,s)} else {n.validates_partial(c,fast,s,&BTreeSet::new())};
   reports.push(json!({"index":i,"strict":hold.is_none()&&baseline,"reason":hold,"ordinary":baseline,"scheduled_seconds":s,"meters":m,"time_lower_s":sec,"notes":notes}));
  }else{
   reports.push(json!({"index":i,"strict":false,"reason":if c.is_empty(){"no_existing_geometry"}else{"missing_required_clock"},"ordinary":false,"scheduled_seconds":secs,"meters":null,"time_lower_s":null,"notes":[]}));
  }
  if i>0 {
   let pair=legs[i-1].last().zip(c.first());
   let Some((a,b))=pair else {
    compatible=false;
    joins.push(json!({"stop_seq":i,"same_port_and_supported":false,"movement":"pending_missing_leg"}));continue
   };
   let (Some(x),Some(y))=(cut(g,a,true)?,cut(g,b,false)?)else{
    compatible=false;
    joins.push(json!({"stop_seq":i,"same_port_and_supported":false,"movement":"invalid_boundary_cut"}));continue
   };
   let ok=x.id==y.id&&n.contact(a,b).is_ok()&&(a.0==b.0||local_corridor::check_transfer(g,&a.0,&b.0,&x.id).is_ok());
   let reverse=scheduled_same_berth_reversal(g,a,b,stops[i].1,stops[i].2);
   compatible&=ok||reverse;
   joins.push(json!({"stop_seq":i,"same_port_and_supported":ok||reverse,"movement":if reverse{"scheduled_same_berth_reversal"}else if ok{"through"}else{"unverified"}}));
  }
 }
 let full=compatible&&reports.iter().all(|x|x["strict"].as_bool()==Some(true));
 Ok(json!({"run":key,"day":day,"strict_track_and_clock_chain":full,"station_seams_compatible":compatible,"legs":reports,"joins":joins,"read_only":true,"publishable":false}))
}

#[cfg(test)]
#[test]
fn dated_verified_fast_scope() -> Result<()> {
 let t=Connection::open_in_memory()?;
 t.execute_batch("CREATE TABLE run(id,day,code,category,source,record); CREATE TABLE stop(run,seq,station,arrival,departure);")?;
 let key="GTFS:20261228:67000T643100";let day="2026-12-28";
 t.execute("INSERT INTO run VALUES(?1,?2,'T6431','高速动车(T)','plan:GTFS-PASSENGER:20261224:post1228-additive','dated_plan')",params![key,day])?;
 let calls:Vec<(String,i64,i64)>=serde_json::from_str(r#"[["OTQ",25320,25320],["OGQ",27720,27840],["KDA",29160,29220],["KNA",29940,30000],["XWQ",31680,31800],["GGQ",33180,33180]]"#)?;
 for (i,z) in calls.iter().enumerate(){t.execute("INSERT INTO stop VALUES(?1,?2,?3,?4,?5)",params![key,i as i64,z.0,z.1,z.2])?;}
 assert!(dated_verified_fast(&t,day,key,"T6431"));
 assert!(dated_verified_fast(&t,"2026-12-01",key,"G8401"));
 assert!(!dated_verified_fast(&t,"2026-12-27",key,"T6431"));
 assert!(!dated_verified_fast(&t,day,key,"K7256"));
 assert!(!dated_verified_fast(&t,day,"GTFS:20261228:not-listed","T6431"));
 t.execute("UPDATE stop SET departure=departure+1 WHERE seq=0",[])?;
 assert!(!dated_verified_fast(&t,day,key,"T6431"));
 t.execute("UPDATE stop SET departure=departure-1 WHERE seq=0",[])?;
 t.execute("UPDATE run SET category='普通特快(T)'",[])?;
 assert!(!dated_verified_fast(&t,day,key,"T6431"));
 t.execute("UPDATE run SET category='高速动车(T)',source='unverified-source'",[])?;
 assert!(!dated_verified_fast(&t,day,key,"T6431"));
 Ok(())
}
