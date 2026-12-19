//! Exact run-scoped passenger simulation admission. This does not change railway data.
use anyhow::{Context,Result,ensure};
use geo::{Closest,ClosestPoint,Coord,Euclidean,Distance,Geometry,Intersects,Line,MapCoords,Point};
use geozero::{ToGeo,wkb::Wkb};
use rusqlite::{Connection,OptionalExtension,params};
use serde::{Deserialize,Serialize};
use serde_json::{Value,json};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet};
use crate::operations::seam::Network;

pub(crate) const PREFIX:&str="scoped-passenger-simulation:";
#[cfg(test)]
pub(crate) const SQL:&str="CREATE TABLE IF NOT EXISTS passenger_simulation_permit(
run TEXT PRIMARY KEY REFERENCES run(id),day TEXT NOT NULL,corridor TEXT NOT NULL UNIQUE REFERENCES corridor(id),
scope TEXT NOT NULL,certificate TEXT NOT NULL)";
pub(crate) type Clip=(String,bool,f64,f64);
type Stop=(i64,String,String,Option<i64>,Option<i64>);
#[derive(Clone,Debug,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Face{
 pub station:String,
 pub edge:String,
 pub forward:bool,
 pub fraction:f64,
 pub source:String,
 pub distance_m:f64,
 pub evidence_kind:String,
 pub no_intervening_track:bool,
}
#[derive(Clone,Debug,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LegPermit{
 pub id:i64,
 pub clipped_geometry_sha256:String,
 pub signed_clips_sha256:String,
 pub declared_yard:Vec<String>,
}
#[derive(Clone,Debug,Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Permit{
 pub version:u8,
 pub use_kind:String,
 pub run:String,
 pub day:String,
 pub corridor:String,
 pub scope:String,
 pub stops_sha256:String,
 pub corridor_edges_sha256:String,
 pub motion_sha256:String,
 pub legs:Vec<LegPermit>,
 pub faces:Vec<Face>,
 pub evidence_source:String,
 pub actual_dispatch_verified:bool,
}
pub(crate) struct Admitted{pub yard:BTreeSet<String>}
fn hash(s:&str)->String{format!("{:x}",Sha256::digest(s.as_bytes()))}
fn exists(db:&Connection,name:&str)->Result<bool>{
 Ok(db.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name=? AND type='table')",[name],|r|r.get(0))?)
}
fn close(a:f64,b:f64)->bool{a.is_finite()&&b.is_finite()&&(a-b).abs()<=1e-7}
fn point_eq(a:&Clip,already_arrived:bool,b:&Face)->bool{
 a.0==b.edge&&a.1==b.forward&&close(if already_arrived{a.3}else{a.2},b.fraction)
}
fn timetable(db:&Connection,run:&str)->Result<Vec<Stop>>{
 let mut q=db.prepare("SELECT seq,station,code,arrival,departure FROM stop WHERE run=? ORDER BY seq")?;
 let rows=q.query_map([run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
 Ok(rows)
}
type Motion=(String,i64,i64,i64,String,i64,i64);
fn motion(db:&Connection,run:&str)->Result<Vec<Motion>>{
 let mut q=db.prepare("SELECT day,bucket,start,end,run,leg,stationary FROM motion WHERE run=? ORDER BY day,bucket,start,end,leg,stationary")?;
 let rows=q.query_map([run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?)))?
 .collect::<rusqlite::Result<Vec<_>>>()?;
 Ok(rows)
}
fn original_rail_point(g:&Connection,edge:&str,fraction:f64)->Result<Point<f64>>{
 let raw:Vec<u8>=g.query_row("SELECT wgs84_wkb FROM geometry WHERE entity_id=?",[edge],|r|r.get(0))?;
 let Geometry::LineString(shape)=Wkb(raw).to_geo()? else{anyhow::bail!("invalid track geometry")};
 let lengths=shape.0.windows(2).map(|w|(w[1].x-w[0].x).hypot(w[1].y-w[0].y)).collect::<Vec<_>>();
 let total=lengths.iter().sum::<f64>();
 ensure!(total>0.&&(0.0..=1.0).contains(&fraction),"invalid rail fraction");
 let mut t=fraction*total;
 for (i,d) in lengths.iter().copied().enumerate(){
   if t<=d && d>0.0 {let a=shape.0[i];let b=shape.0[i+1];return Ok(Point::new(a.x+(b.x-a.x)*t/d,a.y+(b.y-a.y)*t/d));}
   t-=d;
 }
 shape.0.last().copied().map(Point::from).context("missing track coordinates")
}
fn floor_has_original_face(g:&Connection,face:&Face)->Result<bool>{
 if face.evidence_kind!="mapped_edge_clear"||!face.no_intervening_track||!(1.4..=5.5).contains(&face.distance_m){return Ok(false)}
 let query="SELECT g.wgs84_wkb FROM entity e JOIN source_object o ON o.ref=e.source_ref JOIN geometry g ON g.entity_id=e.id
 WHERE o.ref=? AND e.kind='facility' AND e.class='platform'
 AND e.status NOT IN ('planned','construction','disused')
 AND (json_extract(o.tags,'$.railway')='platform' OR json_extract(o.tags,'$.public_transport')='platform')";
 let rail=original_rail_point(g,&face.edge,face.fraction)?;
 let scale=111_195.;let mx=scale*rail.y().to_radians().cos();
 let projected=|a:Coord<f64>|Coord{x:(a.x-rail.x())*mx,y:(a.y-rail.y())*scale};
 let mut p=g.prepare(query)?;
 let raws=p.query_map([&face.source],|r|r.get::<_,Vec<u8>>(0))?.collect::<rusqlite::Result<Vec<_>>>()?;
 let mut q=None;
 for raw in raws{
   let original=Wkb(raw).to_geo()?;
   // No inferred width from a LineString, edit guess, or station centroid.
   if !matches!(&original,Geometry::Polygon(_)|Geometry::MultiPolygon(_)){continue}
   let platform=original.map_coords(projected);
   let d=Euclidean.distance(&Point::new(0.,0.),&platform);
   if (1.4..=5.5).contains(&d)&&(d-face.distance_m).abs()<=0.15{
     if let Closest::SinglePoint(p)=platform.closest_point(&Point::new(0.,0.)){q=Some(p);break}
   }
 }
 let Some(q)=q else{return Ok(false)};
 // Reject a mapped distinct operating rail between the signed clip and the
 // original boarding edge. Query only the tiny exact connector envelope.
 let line=Line::new(Coord{x:0.,y:0.},Coord{x:q.x(),y:q.y()});
 let x=rail.x()+q.x()/mx;let y=rail.y()+q.y()/scale;
 let mut obstacles=g.prepare("SELECT p.wgs84_wkb FROM spatial s CROSS JOIN geometry p ON p.rowid=s.rowid
      CROSS JOIN entity rail ON rail.id=p.entity_id WHERE rail.kind='rail' AND rail.status='operating'
      AND rail.id<>?5 AND s.min_x<=?1 AND s.max_x>=?2 AND s.min_y<=?3 AND s.max_y>=?4 LIMIT 65")?;
 let other=obstacles.query_map(params![rail.x().max(x)+1e-8,rail.x().min(x)-1e-8,
    rail.y().max(y)+1e-8,rail.y().min(y)-1e-8,face.edge],|r|r.get::<_,Vec<u8>>(0))?
    .collect::<rusqlite::Result<Vec<_>>>()?;
 if other.len()>=65{return Ok(false)}
 for raw in other{
   if line.intersects(&Wkb(raw).to_geo()?.map_coords(projected)){return Ok(false)}
 }
 Ok(true)
}
/// A reserved corridor is never accepted just because it happens to have stored frames.
pub(crate) fn verify(b:&Connection,g:&Connection,scope:&str,day:&str,run:&str,corridor:&str)->Result<Admitted>{
 ensure!(corridor.starts_with(PREFIX),"not a scoped passenger simulation");
 ensure!(exists(b,"passenger_simulation_permit")?,"missing passenger simulation permit");
 let row=b.query_row("SELECT day,corridor,scope,certificate FROM passenger_simulation_permit WHERE run=?",
  [run],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?)))?;
 ensure!(row.0==day&&row.1==corridor&&row.2==scope&&row.3.len()<32768,"stale run, scope or graph");
 let c:Permit=serde_json::from_str(&row.3)?;
 ensure!(c.version==1&&c.use_kind=="scoped_passenger_simulation"&&!c.actual_dispatch_verified
   && c.run==run&&c.day==day&&c.scope==scope&&c.corridor==corridor&&!c.evidence_source.trim().is_empty(),"stale/invalid certificate");
 let (real_day,code,rec,active_corridor,start,end):(String,String,String,String,i64,i64)=b.query_row(
 "SELECT day,code,record,corridor,departure,arrival FROM run WHERE id=?",[run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?)))?;
 ensure!(real_day==day&&rec=="dated_plan"&&active_corridor==corridor&&start<end,"wrong running instance");
 ensure!(b.query_row("SELECT count(*) FROM run WHERE day=? AND corridor=?",params![day,corridor],|r|r.get::<_,i64>(0))?==1,"corridor may not be reused");
 if exists(b,"train_motion_reuse")?{
   ensure!(!b.query_row("SELECT EXISTS(SELECT 1 FROM train_motion_reuse WHERE target_run=?1)",[run],|r|r.get::<_,bool>(0))?,"automatic date reuse is not admitted");
 }
 let stops=timetable(b,run)?;
 ensure!((2..=64).contains(&stops.len())&&c.legs.len()+1==stops.len()&&c.faces.len()==stops.len()
   &&hash(&serde_json::to_string(&stops)?)==c.stops_sha256&&stops[0].4==Some(start)
   &&stops.last().and_then(|s|s.3)==Some(end),"stale timetable");
 let (kind,encoded_edges,encoded_parts,profile):(String,String,String,String)=b.query_row("SELECT verification,edges,parts,profile FROM corridor WHERE id=?",[corridor],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
 ensure!(profile==corridor&&kind=="automatic_reference"&&encoded_edges.len()<2000000&&hash(&encoded_edges)==c.corridor_edges_sha256,"stale signed corridor");
 let parts:Vec<i64>=serde_json::from_str(&encoded_parts)?;
 let complete:Vec<Clip>=serde_json::from_str(&encoded_edges)?;
 ensure!(parts==c.legs.iter().map(|l|l.id).collect::<Vec<_>>()&&parts.iter().collect::<BTreeSet<_>>().len()==parts.len(),"wrong leg set");
 let stored_motion=motion(b,run)?;
 ensure!(stored_motion.len()<=16384&&hash(&serde_json::to_string(&stored_motion)?)==c.motion_sha256,"stale motion");
 let mut expected_motion=Vec::new();
 let mut yard=BTreeSet::new();
 let mut network=Network::new(g);
 let mut signed=Vec::<Clip>::new();
 let fast=code.starts_with(['G','D','C']);
 for (i,l) in c.legs.iter().enumerate(){
   let (a,z)=(&stops[i],&stops[i+1]);
   let from=a.4.context("missing departure")?;
   let to=z.3.context("missing arrival")?;
   let duration=to.checked_sub(from).context("invalid timetable")?;
   let (origin,destination,edges,points,profile):(String,String,String,String,String)=b.query_row(
    "SELECT origin,destination,edges,points,profile FROM leg WHERE id=?",[l.id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?)))?;
   ensure!(profile==corridor&&origin==a.1&&destination==z.1&&edges.len()<2000000&&points.len()<4000000
     &&hash(&edges)==l.signed_clips_sha256&&hash(&points)==l.clipped_geometry_sha256,"stale leg geometry/cuts");
   let path:Vec<Clip>=serde_json::from_str(&edges)?;
   let allowed:BTreeSet<String>=l.declared_yard.iter().cloned().collect();
   ensure!(allowed.len()==l.declared_yard.len()&&network.validates_partial(&path,fast,duration,&allowed),"directions/class/throat/time restriction");
   let face_a=&c.faces[i];let face_z=&c.faces[i+1];
   ensure!(a.1==face_a.station&&z.1==face_z.station&&network.station_known(
    b.query_row("SELECT rail_id FROM station WHERE id=?",[&a.1],|r|r.get::<_,Option<String>>(0))?.as_deref())
    && network.station_known(b.query_row("SELECT rail_id FROM station WHERE id=?",[&z.1],|r|r.get::<_,Option<String>>(0))?.as_deref())
    &&point_eq(&path[0],false,face_a)&&point_eq(path.last().unwrap(),true,face_z)
    &&floor_has_original_face(g,face_a)?&&floor_has_original_face(g,face_z)?,"original platform evidence no longer matches");
   if let Some(prior)=signed.last(){network.contact(prior,&path[0]).map_err(anyhow::Error::msg)?;}
   let append_motion=|v:&mut Vec<Motion>,lo:i64,hi:i64,stationary:i64|{
       if lo<hi{for bucket in lo.div_euclid(600)..=(hi-1).div_euclid(600){v.push((day.to_owned(),bucket,lo,hi,run.to_owned(),l.id,stationary));}}
   };
   append_motion(&mut expected_motion,from,to,0);
   if i+1<c.legs.len(){append_motion(&mut expected_motion,to,z.4.context("missing dwell departure")?,2);}
   yard.extend(allowed);
   signed.extend(path);
 }
 expected_motion.sort();
 ensure!(!yard.is_empty()&&signed==complete&&expected_motion==stored_motion,"route or motion not identical");
 Ok(Admitted{yard})
}
/// Reuse this for old research frame, national frame, and requested details.
pub(crate) fn filter_projected(b:&Connection,g:Option<&Connection>,scope:&str,v:&mut Value,national:bool,details:bool)->Result<()>{
 if !exists(b,"run")?{return Ok(())}
 let object_id=if details{v["id"].as_str().map(str::to_owned)}else{None};
 let marker_ids=if let Some(id)=object_id.as_ref(){vec![id.clone()]}
  else if national{v["markers"].as_array().into_iter().flatten().filter_map(|p|p["id"].as_str().map(str::to_owned)).collect()}
  else{v.as_array().into_iter().flatten().filter_map(|p|p["id"].as_str().map(str::to_owned)).collect()};
 if marker_ids.is_empty()&&(!national||!v["day"].is_string()){return Ok(())}
 let query_id=serde_json::to_string(&marker_ids)?;
 let observed=if national{v["day"].as_str().unwrap_or("").to_owned()}else{String::new()};
 let mut q=b.prepare("SELECT r.id,r.day,r.corridor FROM run r JOIN json_each(?1) j ON r.id=j.value WHERE r.corridor LIKE ?3
 UNION SELECT r.id,r.day,r.corridor FROM run r WHERE r.day=?2 AND ?2<>'' AND r.corridor LIKE ?3")?;
 let candidates=q.query_map(params![query_id,observed,format!("{PREFIX}%")],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?)))?
  .collect::<rusqlite::Result<Vec<_>>>()?;
 let mut denied=BTreeMap::<String,String>::new();
 let mut allowed=BTreeMap::<String,String>::new();
 for (id,day,corridor) in candidates{
    if g.is_some_and(|canonical|verify(b,canonical,scope,&day,&id,&corridor).is_ok()){allowed.insert(id,corridor);}
    else{denied.insert(id,day);}
 }
 // Check the leg that actually produced each marker. Scoped leg identity
 // travels through both normal and reused motion queries, but is never exposed.
 if details{
   if let Some(id)=object_id.as_ref(){
    if exists(b,"train_motion_reuse")? && b.query_row("SELECT EXISTS(SELECT 1 FROM train_motion_reuse x
        JOIN run donor ON donor.id=x.source_run WHERE x.target_run=?1 AND donor.corridor LIKE ?2)",
        params![id,format!("{PREFIX}%")],|r|r.get::<_,bool>(0))?{
       denied.insert(id.clone(),v["day"].as_str().unwrap_or("").to_owned());
    }
    let with_profile=b.query_row("SELECT EXISTS(SELECT 1 FROM pragma_table_info('leg') WHERE name='profile')",[],|r|r.get::<_,bool>(0))?;
    if with_profile{
      let p=b.query_row("SELECT l.profile FROM motion m JOIN leg l ON l.id=m.leg
          WHERE m.run=?1 AND l.profile LIKE ?2 LIMIT 1",params![id,format!("{PREFIX}%")],|r|r.get::<_,String>(0)).optional()?;
      if let Some(p)=p{if allowed.get(id)!=Some(&p){denied.insert(id.clone(),v["day"].as_str().unwrap_or("").to_owned());}}
    }
   }
 }else{
   let markers=if national{v["markers"].as_array_mut()}else{v.as_array_mut()};
   if let Some(markers)=markers{
     for m in markers.iter_mut().filter_map(Value::as_object_mut){
       let stamp=m.remove("__scoped_motion_profile").and_then(|v|v.as_str().map(str::to_owned));
       let Some(id)=m.get("id").and_then(Value::as_str)else{continue};
       if let Some(profile)=stamp.filter(|x|x.starts_with(PREFIX)){
         if allowed.get(id)!=Some(&profile){denied.insert(id.to_owned(),String::new());}
       }
     }
   }
 }
 if let Some(id)=object_id{
   if denied.contains_key(&id){
     v["geometry"]=Value::Null;v["corridor"]=Value::Null;v["meters"]=Value::Null;
     v["scope_simulation_withheld"]=json!(true);
     v["reason"]=json!("scoped_passenger_simulation_permit_stale_or_invalid");
   }
 }else{
   let markers=if national{v["markers"].as_array_mut()}else{v.as_array_mut()};
   if let Some(ms)=markers{
     let before=ms.len();
     ms.retain(|m|m["id"].as_str().is_none_or(|id|!denied.contains_key(id)));
     let removed=before-ms.len();
     if national{
       let located=ms.len() as u64;let active=v["stats"]["active"].as_u64().unwrap_or_default();
       let missed=v["stats"]["missing_reference"].as_u64().unwrap_or_default().saturating_add(removed as u64);
       let original=v["stats"]["reference_today"].as_u64().unwrap_or_default();
       v["stats"]["reference_today"]=json!(original.saturating_sub(denied.values().filter(|d|**d==observed).count() as u64));
       v["stats"]["located"]=json!(located);v["stats"]["unlocated"]=json!(active.saturating_sub(located));
       v["stats"]["missing_reference"]=json!(missed.min(active.saturating_sub(located)));
       v["stats"]["missing_motion"]=json!(active.saturating_sub(located).saturating_sub(missed));
     }
   }
 }
 Ok(())
}


#[cfg(test)]
mod native_source_tests{
use super::*;
use crate::research::{self,Request};
use rusqlite::OpenFlags;
use std::path::{Path,PathBuf};

fn point_missing(v:&Value,id:&str,national:bool)->bool{
 let rows=if national{&v["markers"]}else{v};
 rows.as_array().is_some_and(|a|a.iter().all(|x|x["id"]!=id))
}
#[test]
#[ignore="requires the independently staged mapped original platform route files and active pack; see docs/scoped-passenger-simulation.md"]
fn scoped_permit_exact_real_run_acceptance()->Result<()>{
 let base=PathBuf::from(std::env::var("RS_SCOPED_PERMIT_FIXTURES")?);
 let graph=PathBuf::from(std::env::var("RS_SCOPED_PERMIT_CANONICAL")?);
 let g=Connection::open_with_flags(graph,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
 for (file,expected_yard) in [("g4256.sqlite",5),("d7877.sqlite",2)]{
   let source=base.join(file);
   let fallback=Connection::open_in_memory()?;
   fallback.execute_batch(SQL)?;
   let live=Connection::open_with_flags(&source,OpenFlags::SQLITE_OPEN_READ_ONLY)?;
   let (id,day,corridor,scope):(String,String,String,String)=live.query_row("SELECT run,day,corridor,scope FROM passenger_simulation_permit",[],
      |r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
   let (_,sec,_,_,_,_,_)=motion(&live,&id)?[0].clone();
   let at=live.query_row("SELECT departure+120 FROM run WHERE id=?",[&id],|r|r.get(0))?;
   let check_scope=|path:&Path,b:&Connection,hash:&str,expected:bool|->Result<()>{
     let req=|national|if national{Request::NationalFrame{day:day.clone(),seconds:at}}else{Request::Frame{day:day.clone(),seconds:at}};
     let shared=crate::shared_corridor::execute(b,&g,&day,&id,hash,None,&base.join("no-partial.sqlite"),None)?;
     let detail=research::project_with_canonical(path,&fallback,hash,Request::Run{id:id.clone()},Some(&g))?;
     if expected{
       assert_eq!(verify(b,&g,hash,&day,&id,&corridor)?.yard.len(),expected_yard);
       assert_eq!(shared["corridor"],corridor);
       assert!(shared["rows"].as_array().unwrap().iter().all(|r|r["status"]!="failed"));
       assert!(detail["geometry"].is_object());
     }else{
       assert!(verify(b,&g,hash,&day,&id,&corridor).is_err());
       assert!(shared["group"].is_null()&&shared["scope_simulation_withheld"]==true);
       assert!(detail["geometry"].is_null()&&detail["scope_simulation_withheld"]==true);
     }
     for national in [false,true]{
       let out=research::project_with_canonical(path,&fallback,hash,req(national),Some(&g))?;
       assert_eq!(point_missing(&out,&id,national),!expected,"{file} {national} {expected}");
     }
     Ok(())
   };
   check_scope(&source,&live,&scope,true)?;
   check_scope(&source,&live,"stale-map:unapproved",false)?;
   for t in [at-86400,at+86400]{
     assert!(point_missing(&research::project_with_canonical(&source,&fallback,&scope,
       Request::NationalFrame{day:day.clone(),seconds:t},Some(&g))?,&id,true));
   }
   // Every run-specific change below must suppress the formal route and both
   // playback surfaces, not merely add a red label after the frame was emitted.
   for sql in [
     "DELETE FROM passenger_simulation_permit",
     "UPDATE passenger_simulation_permit SET day=date(day,'+1 day')",
     "UPDATE leg SET points='[[0,0,0],[1,1,100]]' WHERE id=1",
     "UPDATE leg SET edges=json_set(edges,'$[0][2]',0.32) WHERE id=1",
     "UPDATE stop SET arrival=arrival+1 WHERE seq=1",
     "UPDATE motion SET end=end+1 WHERE bucket=(SELECT min(bucket) FROM motion)",
     "UPDATE passenger_simulation_permit SET certificate=json_set(certificate,'$.faces[1].fraction',0.77)",
     "UPDATE passenger_simulation_permit SET certificate=json_set(certificate,'$.faces[1].source','osm:way:893607618','$.faces[1].distance_m',2)",
     "UPDATE passenger_simulation_permit SET certificate=json_set(certificate,'$.faces[1].evidence_kind','centerline_width_proxy')",
     "UPDATE passenger_simulation_permit SET certificate=json_set(certificate,'$.legs[1].declared_yard',json('[]'))",
     "UPDATE passenger_simulation_permit SET certificate=json_insert(certificate,'$.legs[1].declared_yard[#]','another-run-yard-edge')",
   ]{
     let dir=tempfile::tempdir_in(&base)?;
     let negative=dir.path().join(file);
     std::fs::copy(&source,&negative)?;
     let db=Connection::open(&negative)?;
     db.execute_batch(sql)?;
     check_scope(&negative,&db,&scope,false).with_context(||sql.to_owned())?;
   }
   let dir=tempfile::tempdir_in(&base)?;
   let alias_path=dir.path().join(file);
   std::fs::copy(&source,&alias_path)?;
   let alias=Connection::open(&alias_path)?;
   alias.execute("CREATE TEMP TABLE copied AS SELECT * FROM run WHERE id=?",[&id])?;
   alias.execute("UPDATE copied SET id='unpermitted-test-copy',corridor=NULL",[])?;
   alias.execute("INSERT INTO run SELECT * FROM copied",[])?;
   alias.execute("INSERT INTO motion SELECT day,bucket,start,end,'unpermitted-test-copy',leg,stationary FROM motion WHERE run=?",[&id])?;
   let wrong_detail=research::project_with_canonical(&alias_path,&fallback,&scope,Request::Run{id:"unpermitted-test-copy".to_owned()},Some(&g))?;
   assert!(wrong_detail["geometry"].is_null()&&wrong_detail["scope_simulation_withheld"]==true);
   for national in [false,true]{
     let req=if national{Request::NationalFrame{day:day.clone(),seconds:at}}else{Request::Frame{day:day.clone(),seconds:at}};
     let marker=research::project_with_canonical(&alias_path,&fallback,&scope,req,Some(&g))?;
     assert!(!point_missing(&marker,&id,national));
     assert!(point_missing(&marker,"unpermitted-test-copy",national));
   }
   drop(alias);
   drop(live);
   assert!(sec>=0);
   println!("{file}: exact formal shared + route detail + both native-source frame APIs; 13 invalid-state negatives");
 }
 Ok(())
}
}
