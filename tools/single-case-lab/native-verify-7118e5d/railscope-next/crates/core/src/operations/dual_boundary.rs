//! A read-only physical search between two sets of signed cuts. Schedule, station
//! facility labels and nearby hints never imply physical connectivity;
//! never to this routing engine or to its transfer authorization.
use super::{Track, identifier, local_corridor::check_transfer, oriented, seam::Network, track, usable};
use anyhow::{Context, Result, ensure};
use chrono::NaiveDate;
use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};
use std::{
    cmp::Ordering,
    collections::{BinaryHeap, HashMap, HashSet},
    sync::{Arc, atomic::{AtomicBool, Ordering as SyncOrdering}},
    time::{Duration, Instant},
};

pub(crate) type Clip = (String, bool, f64, f64);
const EPS: f64 = 1e-7;
const MAX_PORTS: usize = 128;
const MAX_STAGES: usize = 6;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Boundary {
    /// Caller evidence key; not an entity/geometry identifier.
    pub id: String,
    pub edge: String,
    pub forward: bool,
    pub fraction: f64,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields)]
pub(crate) struct Limits {
    pub max_meters: f64,
    pub max_running_seconds: f64,
    pub max_states: usize,
    pub max_depth: usize,
    pub max_candidates: usize,
    pub max_wall_ms: u64,
}
impl Default for Limits {
    fn default() -> Self {
        Self{max_meters:20_000.,max_running_seconds:7_200.,max_states:15_000,
             max_depth:300,max_candidates:12,max_wall_ms:6_000}
    }
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Stage {
    pub inbound: Vec<Boundary>,
    pub outbound: Vec<Boundary>,
    #[serde(default)]
    pub limits: Limits,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    pub stages: Vec<Stage>,
    #[serde(default)]
    pub operating_day: Option<String>,
    /// This selects the same physical speed ceiling as the native seam checker,
    /// not a fitted service time or a schedule/track authorization.
    #[serde(default)]
    pub fast: bool,
}

#[derive(Clone, Debug, Serialize)]
pub(crate) struct Candidate {
    pub inbound: Boundary,
    pub outbound: Boundary,
    pub clips: Vec<Clip>,
    pub meters: f64,
    pub geodesic_meters: f64,
    pub minimum_running_seconds: f64,
    pub stage: usize,
}
#[derive(Debug, Serialize)]
pub(crate) struct RejectedBoundary {
    pub side: &'static str,
    pub id: String,
    pub edge: String,
    pub reason: &'static str,
}
#[derive(Clone,Debug,Serialize)]
pub(crate) struct FacilityHit { pub id:String,pub name:String,pub kind:String,pub class:String,pub association:&'static str,pub distance_m:Option<f64> }
#[derive(Clone,Debug,Serialize)]
pub(crate) struct SwitchFacilityContext {pub node:String,pub exact:Vec<FacilityHit>,pub proximity_hints:Vec<FacilityHit>,pub normalized_location_hints:Vec<serde_json::Value>}
const MAX_SWITCH_CONTEXTS:usize=96;
const MAX_STAGE_CONTEXTS:usize=20;

#[derive(Debug, Default, Serialize)]
pub(crate) struct StageReport {
    pub stage: usize,
    pub inbound_valid: usize,
    pub outbound_valid: usize,
    pub rejected_boundaries: Vec<RejectedBoundary>,
    pub expanded: usize,
    pub candidates: usize,
    pub state_limit: bool,
    pub distance_limit: bool,
    pub runtime_limit: bool,
    pub depth_limit: bool,
    pub candidate_limit: bool,
    pub wall_limit: bool,
    pub cancelled: bool,
    pub consulted_switch_nodes:usize,
    pub switch_facility_limit:bool,
    pub switch_facilities:Vec<SwitchFacilityContext>,
    pub confirmed_signed_facility_pairs:Vec<serde_json::Value>,
}
#[derive(Debug, Serialize)]
pub(crate) struct SearchResult {
    pub candidates: Vec<Candidate>,
    pub stages: Vec<StageReport>,
    pub status: &'static str,
    pub read_only: bool,
}

pub(crate) fn search(db:&Connection,request:&Request,cancel:&AtomicBool)->Result<SearchResult>{
    search_with_guard(db,request,cancel,|_,_,_|true)
}

/// Optional *additional* application guard. It can only reject; the exact
/// native physical checks always run first and cannot be replaced by a caller.
pub(crate) fn search_with_guard(
    db:&Connection,request:&Request,cancel:&AtomicBool,
    mut guard:impl FnMut(&str,&Clip,&Clip)->bool,
)->Result<SearchResult>{
    ensure!(!request.stages.is_empty()&&request.stages.len()<=MAX_STAGES,"invalid number of boundary stages");
    let day=request.operating_day.as_ref().map(|s|NaiveDate::parse_from_str(s,"%Y-%m-%d"))
        .transpose().context("invalid operating day")?;
    let mut engine=Engine{db,net:Network::new(db),tracks:HashMap::new(),neighbors:HashMap::new(),switch_contexts:HashMap::new(),facility_catalog:super::adaptive_train::facility::Catalog::open(db),day,
        fast:request.fast};
    let mut output=SearchResult{candidates:vec![],stages:vec![],status:"no_path_within_search_scope",read_only:true};
    for (index,stage) in request.stages.iter().enumerate(){
        validate_stage(stage)?;
        let mut report=StageReport{stage:index,..Default::default()};
        if cancel.load(SyncOrdering::Relaxed){
            report.cancelled=true;output.status="cancelled";output.stages.push(report);break
        }
        let from=engine.validate_ports(&stage.inbound,"inbound",&mut report)?;
        let to=engine.validate_ports(&stage.outbound,"outbound",&mut report)?;
        report.inbound_valid=from.len();report.outbound_valid=to.len();
        if !from.is_empty()&&!to.is_empty(){
            output.candidates=engine.stage(index,&from,&to,stage.limits,cancel,&mut report,&mut guard)?;
        }
        let cancelled=report.cancelled;
        output.stages.push(report);
        if cancelled{output.status="cancelled";break}
        if !output.candidates.is_empty(){output.status="candidates";break}
    }
    if output.candidates.is_empty()&&output.status!="cancelled" {
        if output.stages.iter().any(|s|s.state_limit||s.depth_limit||s.distance_limit||s.runtime_limit||s.wall_limit) {
            output.status="search_limited";
        } else if output.stages.iter().all(|s|s.inbound_valid==0||s.outbound_valid==0) {
            output.status="no_valid_boundary_pair";
        }
    }
    Ok(output)
}

fn validate_stage(s:&Stage)->Result<()> {
    let l=s.limits;
    ensure!(s.inbound.len()<=MAX_PORTS&&s.outbound.len()<=MAX_PORTS,"too many boundary ports in stage");
    ensure!(l.max_meters.is_finite()&&(1.0..=300_000.).contains(&l.max_meters)
        &&l.max_running_seconds.is_finite()&&(1.0..=86_400.).contains(&l.max_running_seconds)
        &&(1..=150_000).contains(&l.max_states)&&(1..=1800).contains(&l.max_depth)
        &&(1..=48).contains(&l.max_candidates)&&(1..=30_000).contains(&l.max_wall_ms),"invalid physical search bounds");
    Ok(())
}

#[derive(Clone)]
struct TrackInfo { track:Arc<Track>, effective:Option<NaiveDate> }
struct Engine<'a>{
    db:&'a Connection,net:Network<'a>,tracks:HashMap<String,Option<TrackInfo>>,
    neighbors:HashMap<String,Vec<(String,bool)>>,switch_contexts:HashMap<String,SwitchFacilityContext>,facility_catalog:Option<super::adaptive_train::facility::Catalog>,day:Option<NaiveDate>,fast:bool,
}
#[derive(Clone)]
struct ValidBoundary {raw:Boundary, point:[f64;2], canonical_node:String}
#[derive(Clone)]
struct State{
    origin:usize,
    node:String,
    last:Clip,
    clips:Vec<Clip>,
    meters:f64,
    seconds:f64,
    facility_rank:u16,
    serial:usize,
}
impl Ord for State{
    fn cmp(&self,r:&Self)->Ordering{
        r.seconds.total_cmp(&self.seconds).then_with(||self.facility_rank.cmp(&r.facility_rank)).then_with(||r.meters.total_cmp(&self.meters)).then_with(||r.serial.cmp(&self.serial))
    }
}
impl PartialOrd for State{fn partial_cmp(&self,r:&Self)->Option<Ordering>{Some(self.cmp(r))}}
impl PartialEq for State{fn eq(&self,r:&Self)->bool{self.cmp(r)==Ordering::Equal}}
impl Eq for State{}

fn switch_context(db:&Connection,node:&str)->Result<SwitchFacilityContext>{
    let mut out=SwitchFacilityContext{node:node.into(),exact:vec![],proximity_hints:vec![],normalized_location_hints:vec![]};
    let point=db.query_row("SELECT longitude,latitude FROM node WHERE id=? AND network='rail'",[node],
        |r|Ok([r.get::<_,f64>(0)?,r.get::<_,f64>(1)?])).optional()?;
    let Some(p)=point.filter(|p|p.iter().all(|x|x.is_finite()))else{return Ok(out)};
    // Entity with the identical retained raw source node: exact association,
    // not authority for a switch move or for passenger berth.
    let mut q=db.prepare_cached("SELECT e.id,e.name,e.kind,e.class FROM node n JOIN entity e ON e.source_ref=n.source_ref
      WHERE n.id=?1 AND e.name<>'' AND (e.kind='facility' OR (e.kind='station' AND e.class='rail_station'))
      AND e.status NOT IN ('planned','construction','proposed','abandoned','disused') ORDER BY e.id LIMIT 8")?;
    out.exact=q.query_map([node],|r|Ok(FacilityHit{id:r.get(0)?,name:r.get(1)?,kind:r.get(2)?,class:r.get(3)?,association:"identical_raw_node",distance_m:None}))?.collect::<rusqlite::Result<Vec<_>>>()?;
    if let Some((id,name))=crate::shared_corridor::node_place(db,node)? {
      if !out.exact.iter().any(|x|x.id==id){
       let (kind,class)=db.query_row("SELECT kind,class FROM entity WHERE id=?1",[&id],|r|Ok((r.get(0)?,r.get(1)?)))?;
       out.exact.push(FacilityHit{id,name,kind,class,association:"verified_station_or_line_office_membership",distance_m:None});
      }
    }
    // Mapped proximity is separated intentionally, never translated into graph
    // connectivity, station membership or search priority.
    let indexed=db.query_row("SELECT count(*)=2 FROM sqlite_schema WHERE name IN ('spatial','geometry')",[],|r|r.get::<_,bool>(0))?;
    if !indexed{return Ok(out)}
    let dy=160./111200.;
    let dx=dy/p[1].to_radians().cos().abs().max(0.1);
    let mut q=db.prepare_cached("SELECT e.id,e.name,e.kind,e.class,(g.min_x+g.max_x)*.5,(g.min_y+g.max_y)*.5
      FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid JOIN entity e ON e.id=g.entity_id
      WHERE s.max_x>=?1 AND s.max_y>=?2 AND s.min_x<=?3 AND s.min_y<=?4 AND e.name<>''
      AND (e.kind='facility' OR (e.kind='station' AND e.class='rail_station'))
      AND e.status NOT IN ('planned','construction','proposed','abandoned','disused') LIMIT 36")?;
    for row in q.query_map(params![p[0]-dx,p[1]-dy,p[0]+dx,p[1]+dy],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?,[r.get::<_,f64>(4)?,r.get::<_,f64>(5)?])))?{
      let (id,name,kind,class,center)=row?;let meters=geodesic(p,center);
      if meters<=160. && !out.exact.iter().any(|x|x.id==id){
        out.proximity_hints.push(FacilityHit{id,name,kind,class,association:"distance_hint_not_attachment",distance_m:Some(meters)});
      }
    }
    out.proximity_hints.sort_by(|a,b|a.distance_m.unwrap().total_cmp(&b.distance_m.unwrap()).then_with(||a.id.cmp(&b.id)));
    out.proximity_hints.truncate(6);
    Ok(out)
}
impl Engine<'_>{
    fn read_track(&mut self,key:&str)->Option<TrackInfo>{
        if let Some(v)=self.tracks.get(key){return v.clone()}
        let v=(||->Result<TrackInfo>{
            let t=track(self.db,key)?;
            let date:Option<String>=self.db.query_row(
                "SELECT CAST(json_extract(s.tags,'$.start_date') AS TEXT) FROM entity e JOIN source_object s ON e.source_ref=s.ref WHERE e.id=?",
                [key],|r|r.get(0))?;
            Ok(TrackInfo{track:Arc::new(t),effective:date.and_then(|v|NaiveDate::parse_from_str(&v,"%Y-%m-%d").ok())})
        })().ok();
        self.tracks.insert(key.into(),v.clone());v
    }
    fn eligible(&self,t:&TrackInfo,f:bool)->bool{
        usable(&t.track,"rail",f).is_ok()&&t.track.meters.is_finite()&&t.track.meters>0.
            &&!matches!(t.track.class.as_str(),"unknown"|"yard"|"spur"|"freight")
            &&!t.effective.zip(self.day).is_some_and(|(start,service)|start>service)
    }
    fn validate_ports(&mut self,ports:&[Boundary],side:&'static str,r:&mut StageReport)->Result<Vec<ValidBoundary>>{
        let mut accepted=Vec::new();
        let mut unique=HashSet::new();
        for p in ports{
            let mut reject=|reason|r.rejected_boundaries.push(RejectedBoundary{side,id:p.id.clone(),edge:p.edge.clone(),reason});
            if p.id.trim().is_empty()||p.id.len()>200||identifier(&p.edge).is_err()
                ||!p.fraction.is_finite()||!(0.0..=1.0).contains(&p.fraction){reject("invalid_port");continue}
            let Some(info)=self.read_track(&p.edge)else{reject("stale_or_missing_edge");continue};
            if !self.eligible(&info,p.forward){reject("not_an_eligible_directed_port");continue}
            let Some(point)=position(&info.track.shape,p.fraction)else{reject("missing_track_geometry");continue};
            let frac=(p.fraction*1e8).round() as u64;
            if !unique.insert((p.edge.clone(),p.forward,frac)){reject("duplicate_physical_port");continue}
            let (start,end)=oriented(&info.track,p.forward);
            accepted.push(ValidBoundary{raw:p.clone(),point,canonical_node:if side=="inbound"{end.into()}else{start.into()}});
        }
        Ok(accepted)
    }
    fn edges(&mut self,n:&str)->Result<Vec<(String,bool)>>{
        if let Some(x)=self.neighbors.get(n){return Ok(x.clone())}
        let mut q=self.db.prepare_cached(
            "SELECT t.id,1 AS d FROM edge t WHERE t.from_node=?1 AND t.forward
             UNION ALL SELECT t.id,0 AS d FROM edge t WHERE t.to_node=?1 AND t.reverse ORDER BY 1,2")?;
        let mut iter=q.query(params![n])?;let mut rows=Vec::new();
        while let Some(row)=iter.next()?{rows.push((row.get(0)?,row.get(1)?));}
        self.neighbors.insert(n.into(),rows.clone());Ok(rows)
    }
    fn join(&mut self,n:&str,left:&Clip,right:&Clip,guard:&mut impl FnMut(&str,&Clip,&Clip)->bool)->bool{
        (left.0==right.0||check_transfer(self.db,&left.0,&right.0,n).is_ok())
            &&self.net.contact(left,right).is_ok()&&guard(n,left,right)
    }
    fn cost(&self,t:&TrackInfo,delta:f64)->(f64,f64){
        let speed=if self.fast{380.}else{180.};
        let m=t.track.meters*delta.abs();
        (m,3.6*m/t.track.max_speed.unwrap_or(speed).min(speed))
    }
    fn stage(
        &mut self,index:usize,from:&[ValidBoundary],to:&[ValidBoundary],limits:Limits,
        cancel:&AtomicBool,report:&mut StageReport,guard:&mut impl FnMut(&str,&Clip,&Clip)->bool
    )->Result<Vec<Candidate>>{
        let start=Instant::now(); let mut heap=BinaryHeap::new();let mut serial=0;
        let mut roots:HashMap<&str,Vec<usize>>=HashMap::new();
        for (i,z) in to.iter().enumerate(){roots.entry(&z.canonical_node).or_default().push(i);}
        let mut accepted=Vec::new();let mut seen_signatures=HashSet::new();
        // Stable deterministic dedup by actual clips, not generic labels.
        let mut offer=|a:usize,b:usize,clips:Vec<Clip>,m:f64,sec:f64,r:&mut StageReport|{
            if clips.is_empty()||!in_budget(m,sec,clips.len(),limits,r){return}
            let mut sig=Vec::with_capacity(clips.len());
            for (k,d,l,h) in &clips{sig.push((k.clone(),*d,(l*1e8).round() as i64,(h*1e8).round() as i64))}
            if !seen_signatures.insert(sig){return}
            if accepted.len()>=limits.max_candidates{r.candidate_limit=true;return}
            accepted.push(Candidate{inbound:from[a].raw.clone(),outbound:to[b].raw.clone(),clips,
                meters:m,minimum_running_seconds:sec,geodesic_meters:geodesic(from[a].point,to[b].point),stage:index})
        };
        for (i,b) in from.iter().enumerate(){
            let Some(info)=self.read_track(&b.raw.edge)else{continue};
            for (j,z) in to.iter().enumerate(){
                if b.raw.edge!=z.raw.edge||b.raw.forward!=z.raw.forward{continue}
                let delta=z.raw.fraction-b.raw.fraction;
                if delta.abs()<=EPS||(delta>0.)!=b.raw.forward{continue}
                let (m,t)=self.cost(&info,delta);
                offer(i,j,vec![(b.raw.edge.clone(),b.raw.forward,b.raw.fraction,z.raw.fraction)],m,t,report);
            }
            let end=if b.raw.forward{1.}else{0.};
            let tail=(b.raw.edge.clone(),b.raw.forward,b.raw.fraction,end);
            let (m,t)=self.cost(&info,end-b.raw.fraction);
            let clips=if (end-b.raw.fraction).abs()>EPS{vec![tail.clone()]}else{vec![]};
            if in_budget(m,t,clips.len(),limits,report){
                heap.push(State{origin:i,node:b.canonical_node.clone(),last:tail,clips,meters:m,seconds:t,facility_rank:0,serial});serial+=1;
            }
        }
        let mut consulted=HashSet::new();
        let mut signed_consulted:HashMap<(String,String,bool,String,bool),bool>=HashMap::new();
        while let Some(s)=heap.pop(){
            if cancel.load(SyncOrdering::Relaxed){report.cancelled=true;break}
            if start.elapsed()>=Duration::from_millis(limits.max_wall_ms){report.wall_limit=true;break}
            if report.expanded>=limits.max_states{report.state_limit=true;break}
            if report.candidate_limit{break}
            report.expanded+=1;
            for &j in roots.get(s.node.as_str()).into_iter().flatten(){
                let target=&to[j].raw;
                let Some(info)=self.read_track(&target.edge)else{continue};
                let f=if target.forward{0.}else{1.};
                let tail=(target.edge.clone(),target.forward,f,target.fraction);
                if !self.join(&s.node,&s.last,&tail,guard){continue}
                if s.clips.iter().any(|c|c.0==tail.0){continue}
                let mut clips=s.clips.clone();let (m,t)=self.cost(&info,target.fraction-f);
                if (target.fraction-f).abs()>EPS{clips.push(tail)}
                offer(s.origin,j,clips,s.meters+m,s.seconds+t,report);
            }
            if report.candidate_limit{break}
            let neighbors=self.edges(&s.node)?;
            let degree=neighbors.iter().map(|(e,_)|e).chain(std::iter::once(&s.last.0)).collect::<HashSet<_>>().len();
            let mut facility_rank=s.facility_rank;
            if degree>2 && start.elapsed()<Duration::from_millis(limits.max_wall_ms) {
                if !self.switch_contexts.contains_key(&s.node) && self.switch_contexts.len()<MAX_SWITCH_CONTEXTS{
                   let mut context=switch_context(self.db,&s.node)?;
                   if let Some(c)=&self.facility_catalog {
                     context.normalized_location_hints=c.switch_location_hints(&s.node).unwrap_or_default();
                   }
                   self.switch_contexts.insert(s.node.clone(),context);
                }
                if let Some(context)=self.switch_contexts.get(&s.node){
                   if !context.exact.is_empty(){facility_rank=facility_rank.saturating_add(1);}
                   if consulted.insert(s.node.clone()){
                      report.consulted_switch_nodes+=1;
                      if !context.exact.is_empty()||!context.proximity_hints.is_empty()||!context.normalized_location_hints.is_empty(){
                        if report.switch_facilities.len()<MAX_STAGE_CONTEXTS{report.switch_facilities.push(context.clone());}
                        else{report.switch_facility_limit=true;}
                      }
                   }
                }else{report.switch_facility_limit=true;}
            }
            for (k,f) in neighbors{
                if k==from[s.origin].raw.edge||k==s.last.0||s.clips.iter().any(|c|c.0==k){continue}
                let Some(info)=self.read_track(&k)else{continue};
                if !self.eligible(&info,f){continue}
                let clip=(k,f,if f{0.}else{1.},if f{1.}else{0.});
                if !self.join(&s.node,&s.last,&clip,guard){continue}
                let mut priority=facility_rank;
                if degree>2 && self.switch_contexts.contains_key(&s.node)
                    && self.facility_catalog.is_some() {
                    let key=(s.node.clone(),s.last.0.clone(),s.last.1,clip.0.clone(),clip.1);
                    if let Some(true)=signed_consulted.get(&key){
                        priority=priority.saturating_add(1);
                    } else if !signed_consulted.contains_key(&key)&&signed_consulted.len()<96 {
                       signed_consulted.insert(key.clone(),false);
                       if let Some((id,name))=self.facility_catalog.as_ref().and_then(|c|c.named_joint(self.db,&s.node,&s.last,&clip)){
                          signed_consulted.insert(key,true);
                          priority=priority.saturating_add(1);
                          if report.confirmed_signed_facility_pairs.len()<20{
                             report.confirmed_signed_facility_pairs.push(serde_json::json!({"node":s.node,"place_id":id,"name":name,
                               "incoming":[s.last.0,s.last.1],"outgoing":[clip.0,clip.1],"association":"scope_verified_signed_pair",
                               "physical_gate_already_passed":true,"authorizes_turn":false}));
                          }else{report.switch_facility_limit=true;}
                       }
                    }
                }
                let (m,t)=self.cost(&info,1.);
                let (meters,seconds)=(s.meters+m,s.seconds+t);
                if !in_budget(meters,seconds,s.clips.len()+1,limits,report){continue}
                // The number of queued simple-path states is bounded as well as
                // the number popped. No node-only dedup that loses another inlet.
                if heap.len()>=limits.max_states{report.state_limit=true;continue}
                let mut clips=s.clips.clone();clips.push(clip.clone());
                heap.push(State{origin:s.origin,node:oriented(&info.track,f).1.into(),last:clip,clips,meters,seconds,facility_rank:priority,serial});
                serial+=1;
            }
        }
        accepted.sort_by(|a,b|a.minimum_running_seconds.total_cmp(&b.minimum_running_seconds).then_with(||a.meters.total_cmp(&b.meters)));
        report.candidates=accepted.len();
        Ok(accepted)
    }
}

fn in_budget(m:f64,s:f64,d:usize,l:Limits,r:&mut StageReport)->bool{
    if m>l.max_meters+EPS{r.distance_limit=true;return false}
    if s>l.max_running_seconds+EPS{r.runtime_limit=true;return false}
    if d>l.max_depth{r.depth_limit=true;return false}
    true
}
fn geodesic(a:[f64;2],b:[f64;2])->f64{
    let dy=(b[1]-a[1]).to_radians()/2.;let dx=(b[0]-a[0]).to_radians()/2.;
    let q=dy.sin().powi(2)+a[1].to_radians().cos()*b[1].to_radians().cos()*dx.sin().powi(2);
    12_742_000.*q.clamp(0.,1.).sqrt().asin()
}
fn position(s:&[[f64;2]],f:f64)->Option<[f64;2]>{
    if s.len()<2||s.iter().flatten().any(|x|!x.is_finite()){return None}
    let mut r=f*s.windows(2).map(|x|geodesic(x[0],x[1])).sum::<f64>();
    for p in s.windows(2){
        let d=geodesic(p[0],p[1]);
        if d>0.&&r<=d{let q=r/d;return Some([p[0][0]+q*(p[1][0]-p[0][0]),p[0][1]+q*(p[1][1]-p[0][1])])}
        r-=d;
    }
    s.last().copied()
}

#[cfg(test)]
mod tests;
