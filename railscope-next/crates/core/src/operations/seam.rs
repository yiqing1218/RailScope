//! Directed archive candidates and join diagnostics for one dated running instance.
use super::*;
use sha2::{Digest,Sha256};
use std::collections::{BTreeSet,HashMap};
use std::{num::NonZeroUsize,sync::{Arc,Mutex,OnceLock},time::SystemTime};

pub(super) type Clip=(String,bool,f64,f64);
const EPS:f64=1e-7;
const LIMIT:usize=96;

#[derive(Clone)]
pub(super) struct Candidate {
    pub key:String,
    pub clips:Vec<Clip>,
    pub points:Vec<[f64;2]>,
    pub lines:Vec<String>,
    pub seconds:f64,
    pub rejected:Option<String>,
}

#[derive(Clone,Default)]
pub(super) struct Layer {
    pub candidates:Vec<Candidate>,
    pub limited:bool,
    pub seconds:Option<i64>,
    pub station_known:bool,
}

#[derive(Clone)]
struct Rail {
    track:Track,
    source:String,
    lines:Vec<String>,
}

#[derive(Clone,PartialEq,Eq,Hash)]
struct FileIdentity {path:String,bytes:u64,modified:SystemTime}

fn file_identity(db:&Connection)->Option<Arc<FileIdentity>>{
    let path=db.path()?.to_owned();
    if path.is_empty(){return None}
    let meta=std::fs::metadata(&path).ok()?;
    Some(Arc::new(FileIdentity{path,bytes:meta.len(),modified:meta.modified().ok()?}))
}

type TrackKey=(Arc<FileIdentity>,String);
type CatalogKey=(Arc<FileIdentity>,Arc<FileIdentity>,String,String,bool);
static TRACK_CACHE:OnceLock<Mutex<lru::LruCache<TrackKey,Arc<Rail>>>>=OnceLock::new();
static CATALOG_CACHE:OnceLock<Mutex<lru::LruCache<CatalogKey,Arc<Layer>>>>=OnceLock::new();

fn track_cache()->&'static Mutex<lru::LruCache<TrackKey,Arc<Rail>>>{
    TRACK_CACHE.get_or_init(||Mutex::new(lru::LruCache::new(NonZeroUsize::new(80_000).unwrap())))
}
fn catalog_cache()->&'static Mutex<lru::LruCache<CatalogKey,Arc<Layer>>>{
    CATALOG_CACHE.get_or_init(||Mutex::new(lru::LruCache::new(NonZeroUsize::new(2048).unwrap())))
}

pub(crate) struct Network<'a> {
    db:&'a Connection,
    identity:Option<Arc<FileIdentity>>,
    cache:HashMap<String,Option<Arc<Rail>>>,
    crossings:HashMap<String,bool>,
}
impl<'a> Network<'a> {
    pub fn new(db:&'a Connection)->Self {Self{db,identity:file_identity(db).filter(|i|i.path.ends_with("canonical.sqlite")),cache:HashMap::new(),crossings:HashMap::new()}}
    pub(crate) fn database(&self)->&Connection {self.db}
    fn rail(&mut self,id:&str)->Option<Arc<Rail>> {
        if let Some(cached)=self.cache.get(id){return cached.clone()}
        let key=self.identity.as_ref().map(|identity|(identity.clone(),id.to_owned()));
        if let Some(key)=&key&&let Some(value)=track_cache().lock().unwrap().get(key).cloned(){
            self.cache.insert(id.into(),Some(value.clone()));return Some(value)
        }
        let value=(||->Result<Rail>{
            let track=track(self.db,id)?;
            let source:String=self.db.query_row("SELECT source_ref FROM entity WHERE id=?",[id],|r|r.get(0))?;
            let lines=(|| -> Result<Vec<String>> {
                let mut stmt=self.db.prepare_cached("SELECT DISTINCT l.name FROM line_member m JOIN entity l ON l.id=m.line_id
                    WHERE m.member_id=? AND l.kind='line' AND l.name!='' ORDER BY l.name")?;
                Ok(stmt.query_map([id],|r|r.get::<_,String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?)
            })().unwrap_or_default();
            Ok(Rail{track,source,lines})
        })().ok().map(Arc::new);
        if let Some(key)=key&&let Some(value)=&value{track_cache().lock().unwrap().put(key,value.clone());}
        self.cache.insert(id.into(),value.clone());
        value
    }
    fn diamond(&mut self,node:&str)->bool {
        *self.crossings.entry(node.into()).or_insert_with(||is_diamond(self.db,node).unwrap_or(true))
    }

    pub fn contact(&mut self,left:&Clip,right:&Clip)->Result<(),&'static str> {
        if left.0==right.0 {
            return if left.1==right.1&&(left.3-right.2).abs()<=EPS {Ok(())}
                else {Err("同股道停车位置或运行方向不一致")};
        }
        let a=self.rail(&left.0).ok_or("到达轨道缺当前快照证据")?;
        let b=self.rail(&right.0).ok_or("出发轨道缺当前快照证据")?;
        let node=oriented(&a.track,left.1).1;
        if node!=oriented(&b.track,right.1).0||(left.3-f64::from(u8::from(left.1))).abs()>EPS
            ||(right.2-f64::from(u8::from(!right.1))).abs()>EPS {
            return Err("到达端与出发端不是同一物理接点");
        }
        if self.diamond(node)&&a.source!=b.source {return Err("菱形交叉没有同源转接依据")}
        let x=tangent(&a.track,!left.1).ok_or("到达轨迹方向缺证据")?;
        let y=tangent(&b.track,right.1).ok_or("出发轨迹方向缺证据")?;
        if x[0]*y[0]+x[1]*y[1]>0.5 {return Err("当前轨道走向不允许此转向")}
        Ok(())
    }

    pub(crate) fn validates_partial(&mut self, clips:&[Clip], fast:bool, seconds:i64, yard:&BTreeSet<String>)->bool {
        if !(1..259200).contains(&seconds) || clips.is_empty() || clips.len()>6000 {return false}
        if !yard.is_empty() {
            let Some(first)=clips.iter().position(|x|!yard.contains(&x.0))else{return false};
            let last=clips.iter().rposition(|x|!yard.contains(&x.0)).unwrap();
            // Scoped passenger lead-in/out only. No class promotion, no yard shortcut,
            // and no use of this whitelist by formal search or publication.
            if clips[first..=last].iter().any(|x|yard.contains(&x.0)) || yard.len()>16{return false}
            let scoped=clips.iter().filter(|x|yard.contains(&x.0)).collect::<Vec<_>>();
            if scoped.iter().map(|x|&x.0).collect::<BTreeSet<_>>().len()!=yard.len(){return false}
            let mut length=0.;
            for clip in scoped {
                let Some(rail)=self.rail(&clip.0)else{return false};
                if rail.track.class!="yard"{return false}
                length+=rail.track.meters*(clip.3-clip.2).abs();
            }
            if length>1800.{return false}
        }
        let c=self.candidate_checked(clips.to_vec(),Vec::new(),fast,yard);
        c.rejected.is_none()&&c.seconds<=seconds as f64
    }

    // Keep separate canonical slices. Map display must not interpolate across
    // separate alignments or reconstruct the path using sampled replay points.
    pub(super) fn candidate_display(&mut self, c:&Candidate)->Option<Value> {
        if c.rejected.is_some() || c.clips.is_empty() || c.clips.len()>6000{return None}
        let mut shapes=Vec::with_capacity(c.clips.len());
        for (id,forward,from,to) in &c.clips {
            let rail=self.rail(id)?;
            let (lo,hi)=(from.min(*to),from.max(*to));
            let mut points=if lo==0. && hi==1. {rail.track.shape.clone()}
                else {serde_json::from_value(crate::line_history::clip_line(
                    json!({"type":"LineString","coordinates":rail.track.shape}),lo,hi).ok()?["coordinates"].clone()).ok()?};
            if !forward {points.reverse()}
            if points.len()<2 || points.iter().flatten().any(|p|!p.is_finite()){return None}
            shapes.push(points);
        }
        let start=shapes.first()?.first()?;
        let end=shapes.last()?.last()?;
        let anchors=[start,end];
        Some(json!({"key":c.key,"seconds":c.seconds,
            "railway_names":crate::shared_corridor::candidate_railway_names(self.db,&c.clips),
            "end_tracks":[c.clips.first()?,c.clips.last()?],"signed_clips":c.clips,
            "geometry":{"type":"MultiLineString","coordinates":shapes},"anchors":anchors}))
    }
    // Diagnostic only: validate each signed clip and split at every rejected
    // contact. Keep exact slices separate; no geometry or stop is inferred across a break.
    pub(super) fn rejected_islands(&mut self, c:&Candidate, fast:bool, seconds:i64)->Vec<Value> {
        if c.rejected.is_none() || c.clips.len()<2 || c.clips.len()>6000 || !(1..259200).contains(&seconds){return Vec::new()}
        let mut islands=Vec::new();
        let mut start=None;
        let mut seen=BTreeSet::new();
        let mut preceding=None;
        let mut push=|this:&mut Self,start:usize,end:usize,cause:Option<&str>,before:Option<&str>| {
            if end-start<2{return}
            let part=this.candidate(c.clips[start..end].to_vec(),Vec::new(),fast);
            if part.seconds>seconds as f64{return}
            if let Some(mut display)=this.candidate_display(&part){
                display["source_candidate"]=json!(c.key);
                display["begin_clip"]=json!(start);
                display["end_clip_exclusive"]=json!(end);
                display["break_before"]=json!(before);
                display["break_after"]=json!(cause);
                if start>0 {display["before_clip"]=json!(&c.clips[start-1]);}
                if end<c.clips.len(){display["after_clip"]=json!(&c.clips[end]);}
                islands.push(display);
            }
        };
        for (i,clip) in c.clips.iter().enumerate() {
            let single=self.candidate(vec![clip.clone()],Vec::new(),fast);
            let valid=single.rejected.is_none();
            let direction=(clip.0.clone(),clip.1);
            let entry=if !valid{Some("轨段方向、类型或裁切未通过")}
             else if let Some(lo)=start{
                self.contact(&c.clips[i-1],clip).err().or_else(||
                    ((c.clips[i-1].0!=clip.0||c.clips[i-1].1!=clip.1)&&i>lo&&seen.contains(&direction))
                       .then_some("候选重复有向轨道"))
             }else{None};
            if let Some(why)=entry{
                if let Some(lo)=start.take(){push(self,lo,i,Some(why),preceding);}
                preceding=Some(why);seen.clear();
            }
            if valid{
                start.get_or_insert(i);
                seen.insert(direction);
            }
        }
        if let Some(lo)=start{push(self,lo,c.clips.len(),None,preceding);}
        islands.sort_by_key(|p|std::cmp::Reverse(p["end_clip_exclusive"].as_u64().unwrap_or(0)-p["begin_clip"].as_u64().unwrap_or(0)));
        islands.truncate(8);
        islands.sort_by_key(|p|p["begin_clip"].as_u64().unwrap_or(0));
        islands
    }

    fn candidate(&mut self,clips:Vec<Clip>,points:Vec<[f64;2]>,fast:bool)->Candidate {
        self.candidate_checked(clips,points,fast,&BTreeSet::new())
    }

    fn candidate_checked(&mut self,clips:Vec<Clip>,points:Vec<[f64;2]>,fast:bool,yard:&BTreeSet<String>)->Candidate {
        let key=format!("{:x}",Sha256::digest(serde_json::to_vec(&clips).unwrap_or_default()));
        let mut rejected=None;
        let mut seconds=0.;
        let mut lines=Vec::new();
        let mut seen=BTreeSet::new();
        let ceiling=if fast{380.}else{180.};
        for (i,clip) in clips.iter().enumerate(){
            let Some(rail)=self.rail(&clip.0)else {rejected=Some("轨道或几何缺当前快照证据".into());break};
            if !clip.2.is_finite()||!clip.3.is_finite()||!(0.0..=1.0).contains(&clip.2)
                || !(0.0..=1.0).contains(&clip.3)||clip.1!=(clip.3>clip.2) {
                rejected=Some("裁切位置或方向不合法".into());break
            }
            if usable(&rail.track,"rail",clip.1).is_err() || matches!(rail.track.class.as_str(),"spur"|"freight")
                || rail.track.class=="yard"&&!yard.contains(&clip.0) {
                rejected=Some("轨道或运行方向不允许".into());break
            }
            if i>0 {
                if let Err(why)=self.contact(&clips[i-1],clip) {rejected=Some(why.into());break}
            }
            if (i==0||clips[i-1].0!=clip.0||clips[i-1].1!=clip.1)&&!seen.insert((clip.0.clone(),clip.1)){
                rejected=Some("候选包含重复的有向轨道".into());break
            }
            seconds+=3.6*rail.track.meters*(clip.3-clip.2).abs()/rail.track.max_speed.unwrap_or(ceiling).min(ceiling);
            // Keep distinct consecutive line memberships in path order. Shared tracks can list several relations.
            for line in &rail.lines {if !lines.contains(line){lines.push(line.clone())}}
        }
        if clips.is_empty(){rejected=Some("候选为空".into())}
        Candidate{key,clips,points,lines,seconds,rejected}
    }

    pub fn station_known(&self,id:Option<&str>)->bool {
        id.is_some_and(|id|self.db.query_row("SELECT EXISTS(SELECT 1 FROM entity WHERE id=?1 AND kind='station' AND class='rail_station')
            OR EXISTS(SELECT 1 FROM node WHERE id=?1 AND network='rail')",[id],|r|r.get::<_,bool>(0)).unwrap_or(false))
    }

    pub(super) fn catalog(&mut self,db:&Connection,from:&str,to:&str,seconds:Option<i64>,known:bool,fast:bool)->Result<Layer>{
        let key=self.identity.as_ref().zip(file_identity(db)).map(|(graph,source)|(graph.clone(),source,from.to_owned(),to.to_owned(),fast));
        if let Some(key)=&key&&let Some(cached)=catalog_cache().lock().unwrap().get(key).cloned(){
            let mut result=(*cached).clone();result.seconds=seconds;result.station_known=known;return Ok(result)
        }
        let mut stmt=db.prepare_cached("SELECT edges,points FROM leg WHERE origin=? AND destination=? ORDER BY id")?;
        let mut result=Layer{seconds,station_known:known,..Default::default()};
        let mut seen=BTreeSet::new();
        let mut records=stmt.query(params![from,to])?;
        while let Some(row)=records.next()?{
            let clips=serde_json::from_str::<Vec<Clip>>(&row.get::<_,String>(0)?)?.into_iter()
                .filter(|x|(x.3-x.2).abs()>1e-8).collect::<Vec<_>>();
            let key=serde_json::to_string(&clips)?;
            if !seen.insert(key){continue}
            if result.candidates.len()>=LIMIT {result.limited=true;break}
            let points=serde_json::from_str::<Vec<[f64;3]>>(&row.get::<_,String>(1)?)?.into_iter().map(|[x,y,_]|[x,y]).collect();
            result.candidates.push(self.candidate(clips,points,fast));
        }
        if let Some(key)=key&&result.candidates.iter().map(|c|c.clips.len()).sum::<usize>()<=3000
            &&result.candidates.iter().map(|c|c.points.len()).sum::<usize>()<=30_000 {
            catalog_cache().lock().unwrap().put(key,Arc::new(result.clone()));
        }
        Ok(result)
    }

    pub(super) fn manual(&mut self,tracks:&[(String,bool)],fast:bool)->Candidate{
        let clips=tracks.iter().map(|(id,f)|(id.clone(),*f,if *f{0.}else{1.},if *f{1.}else{0.})).collect();
        let points=tracks.iter().flat_map(|(id,f)|self.rail(id).map(|x|if *f{x.track.shape.clone()}else{x.track.shape.iter().rev().copied().collect()}).unwrap_or_default()).collect();
        self.candidate(clips,points,fast)
    }
}

fn tangent(track:&Track,from_start:bool)->Option<[f64;2]> {
    let pts=if from_start {track.shape.clone()}else{track.shape.iter().rev().copied().collect()};
    let origin=*pts.first()?;
    let scale=origin[1].to_radians().cos();
    let mut walked=0.;
    let mut vector=[0.,0.];
    for pair in pts.windows(2) {
        let dx=(pair[1][0]-pair[0][0])*scale;
        let dy=pair[1][1]-pair[0][1];
        let step=111195.*dx.hypot(dy);
        if step<=0.{continue}
        let f=((25.-walked)/step).min(1.);
        vector=[(pair[0][0]+(pair[1][0]-pair[0][0])*f-origin[0])*scale,
                pair[0][1]+(pair[1][1]-pair[0][1])*f-origin[1]];
        walked+=step;
        if walked>=25.{break}
    }
    let length=vector[0].hypot(vector[1]);
    (length>0.).then_some([vector[0]/length,vector[1]/length])
}

pub(super) struct Chain {
    pub rows:Vec<Value>,
    pub joins:Vec<Value>,
    pub complete:bool,
    pub limited:bool,
}

fn admissible(layer:&Layer,c:&Candidate)->bool{
    c.rejected.is_none()&&layer.station_known&&layer.seconds.is_some_and(|t|t>0&&c.seconds<=t as f64)
}

pub(super) fn analyse(network:&mut Network<'_>,layers:&[Layer])->Chain {
    let n=layers.len();
    if n==0{return Chain{rows:Vec::new(),joins:Vec::new(),complete:false,limited:false}}
    let eligible=layers.iter().map(|layer|layer.candidates.iter().map(|c|admissible(layer,c)).collect::<Vec<_>>()).collect::<Vec<_>>();
    let mut contacts=Vec::new();
    let mut rejected=Vec::new();
    for (i,edge) in layers.windows(2).enumerate(){
        let mut links=Vec::new();
        let mut failures=BTreeSet::new();
        for (a,left) in edge[0].candidates.iter().enumerate().filter(|(j,_)|eligible[i][*j]){
            for (b,right) in edge[1].candidates.iter().enumerate().filter(|(j,_)|eligible[i+1][*j]){
                match network.contact(left.clips.last().unwrap(),&right.clips[0]){
                    Ok(())=>links.push((a,b)),
                    Err(why)=>{failures.insert(why);}
                }
            }
        }
        contacts.push(links);rejected.push(failures);
    }
    let mut prefix=vec![BTreeSet::new();n];
    prefix[0]=eligible[0].iter().enumerate().filter(|(_,v)|**v).map(|(i,_)|i).collect();
    for i in 0..n-1 {
        prefix[i+1]=contacts[i].iter().filter(|(a,_)|prefix[i].contains(a)).map(|(_,b)|*b).collect();
    }
    let mut suffix=vec![BTreeSet::new();n];
    suffix[n-1]=eligible[n-1].iter().enumerate().filter(|(_,v)|**v).map(|(i,_)|i).collect();
    for i in (0..n-1).rev(){
        suffix[i]=contacts[i].iter().filter(|(_,b)|suffix[i+1].contains(b)).map(|(a,_)|*a).collect();
    }
    let limited=layers.iter().any(|l|l.limited);
    let rows=layers.iter().enumerate().map(|(i,layer)|{
        let available=eligible[i].iter().filter(|x|**x).count();
        let valid=layer.candidates.iter().filter(|x|x.rejected.is_none()).count();
        let (kind,state,reason)=if layer.seconds.is_none_or(|s|s<=0){("clock","separate","到发时刻未通过")}
            else if !layer.station_known{("station_evidence","unknown","站点或停车点绑定待核实")}
            else if layer.candidates.is_empty(){("missing_catalog","unknown","未收录区间候选，实际轨道接点待核实")}
            else if valid==0&&layer.limited{("search_limit","unknown","候选检查达到限额")}
            else if valid==0{("all_candidates_rejected","failed","当前已存候选的方向或物理轨道校验未通过")}
            else if available==0{("clock_speed","separate","当前候选无法满足区间时窗")}
            else if prefix[i].is_empty(){("upstream_unverified","unverified","局部有候选；从上游的连续走法尚未验证")}
            else{("candidate","candidate","有可从上游到达的参考候选，乘降待核验")};
        let candidates=layer.candidates.iter().enumerate().map(|(j,c)|{
            let left=if i==0{None}else{Some(contacts[i-1].iter().filter(|(_,b)|*b==j).count())};
            let right=contacts.get(i).map(|links|links.iter().filter(|(a,_)|*a==j).count());
            json!({"key":c.key,"lines":c.lines,"seconds":c.seconds,"rejected":c.rejected,
                "within_time":eligible[i][j],"from_upstream":prefix[i].contains(&j),"to_downstream":suffix[i].contains(&j),
                "left_matches":left,"right_matches":right,"edge_count":c.clips.len(),
                "departure":c.clips.first().map(|x|json!([x.0,x.1,x.2])),
                "arrival":c.clips.last().map(|x|json!([x.0,x.1,x.3])),
                "points":c.points,"track_ids":c.clips.iter().map(|clip|&clip.0).collect::<Vec<_>>()})
        }).collect::<Vec<_>>();
        json!({"kind":kind,"status":state,"reason":reason,"available":available,"catalog_count":layer.candidates.len(),
            "prefix":prefix[i].len(),"limited":layer.limited,"candidates":candidates})
    }).collect();
    // Independently evaluate later pairs, and restart a local block after a proven failure.
    let mut block=prefix[0].clone();
    let mut truncated=layers[0].limited;
    let mut joins=Vec::new();
    for i in 0..n-1 {
        let pairs=&contacts[i];
        let from_block=pairs.iter().filter(|(a,_)|block.contains(a)).map(|(_,b)|*b).collect::<BTreeSet<_>>();
        let left=eligible[i].iter().filter(|x|**x).count();
        let right=eligible[i+1].iter().filter(|x|**x).count();
        let uncertainty=truncated||layers[i+1].limited;
        let (kind,status,reason)=if left==0||right==0{("boundary_unknown","unknown","缺可核对的两侧候选；具体股道待核实")}
            else if pairs.is_empty()&&!layers[i].limited&&!layers[i+1].limited{("local_incompatible","failed","已存两侧的有向轨道候选不能接续")}
            else if !block.is_empty()&&from_block.is_empty()&&!uncertainty{("upstream_incompatible","failed","两段局部可配，但上游走法不能继续接出")}
            else if uncertainty&&from_block.is_empty(){("search_limit","unknown","候选限额，不能完整断定接续")}
            else if prefix[i].is_empty(){("upstream_unverified","unverified","局部可配，整趟前方卡点后的接续尚未验证")}
            else{("local_candidate","candidate","当前候选存在可接续组合；乘降仍需证据")};
        let upstream_pairs=pairs.iter().filter(|(a,_)|prefix[i].contains(a)).count();
        let choices=pairs.iter().map(|(a,b)|json!({"left":layers[i].candidates[*a].key,"right":layers[i+1].candidates[*b].key,
            "upstream":prefix[i].contains(a),"downstream":suffix[i+1].contains(b)})).collect::<Vec<_>>();
        joins.push(json!({"index":i,"kind":kind,"status":status,"reason":reason,"left_count":left,"right_count":right,
            "local_pairs":pairs.len(),"upstream_pairs":upstream_pairs,"pair_choices":choices,
            "rejected_reasons":rejected[i],"points":[],"location":"station_only"}));
        if from_block.is_empty(){block=eligible[i+1].iter().enumerate().filter(|(_,v)|**v).map(|(j,_)|j).collect();truncated=layers[i+1].limited}
        else {block=from_block;truncated=uncertainty;}
    }
    Chain{rows,joins,complete:!prefix[n-1].is_empty(),limited}
}


/// Explicit dated passenger evidence, reviewed independently of geometric reachability.
pub(crate) fn passenger_table(work:&Connection)->Result<()> {
    work.execute_batch("CREATE TABLE IF NOT EXISTS ops_passenger_call_evidence(
        scope TEXT NOT NULL,day TEXT NOT NULL,run TEXT NOT NULL,seq INTEGER NOT NULL,station TEXT NOT NULL,
        contact TEXT NOT NULL,arrival INTEGER NOT NULL,departure INTEGER NOT NULL,platform TEXT NOT NULL,
        source TEXT NOT NULL,verified_by TEXT NOT NULL,
        PRIMARY KEY(scope,day,run,seq,contact))")?;
    Ok(())
}
pub(crate) fn verify_passengers(work:&Connection,canonical:&Connection,scope:&str,day:&str,run:&str,
    calls:&[(String,i64,i64)],contacts:&[impl Serialize])->Result<()> {
    ensure!(calls.len()==contacts.len(),"乘降证据与停站序列不一致");
    passenger_table(work)?;
    for (i,((station,arrival,departure),contact)) in calls.iter().zip(contacts).enumerate() {
        let platform:Option<String>=work.query_row("SELECT platform FROM ops_passenger_call_evidence
            WHERE scope=? AND day=? AND run=? AND seq=? AND station=? AND contact=? AND arrival=? AND departure=?
              AND trim(source)!='' AND trim(verified_by)!=''",
            params![scope,day,run,i as i64,station,serde_json::to_string(contact)?,arrival,departure],|r|r.get(0)).optional()?;
        let platform=platform.with_context(||format!("第 {} 站乘降站台与股道的日期证据待核验",i+1))?;
        ensure!(canonical.query_row("SELECT EXISTS(SELECT 1 FROM entity WHERE id=? AND kind='facility' AND class='platform')",[platform],|r|r.get::<_,bool>(0))?,
           "第 {} 站的乘降站台不属于当前地图快照",i+1);
    }
    Ok(())
}

pub(crate) fn publication_table(work:&Connection)->Result<()> {
    work.execute_batch("CREATE TABLE IF NOT EXISTS ops_seam_publication(
        scope TEXT NOT NULL,day TEXT NOT NULL,run TEXT NOT NULL,corridor TEXT NOT NULL,
        version INTEGER NOT NULL, replay_revision INTEGER NOT NULL,
        PRIMARY KEY(scope,corridor,version))")?;
    Ok(())
}
pub(crate) fn replay_revision(work:&Connection,scope:&str,day:&str,run:&str)->Result<u32>{
    let exists:bool=work.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE name='national_repair_history')",[],|r|r.get(0))?;
    if !exists {return Ok(0)}
    Ok(work.query_row("SELECT coalesce(max(revision),0) FROM national_repair_history WHERE scope=? AND day=? AND id=?",
        params![scope,day,run],|r|r.get(0))?)
}
