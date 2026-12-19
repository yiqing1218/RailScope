//! Shared physical rail corridors are independent of train-day schedules.
use anyhow::{Context,Result,ensure};
use rusqlite::{Connection,OptionalExtension,params};
use serde_json::{Value,json};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet,HashMap};
use std::path::Path;
use crate::operations::seam::Network;
mod operational_identity;

#[cfg(test)]
mod national_audit;

type Clip=(String,bool,f64,f64);
#[derive(Clone,Debug,Default)]
struct Track {
    from:String,to:String,forward:bool,reverse:bool,active:bool,meters:f64,
    class:String,lifecycle:String,
    lines:BTreeMap<String,String>,
    memberships:BTreeMap<String,String>,
    local_connector:bool,
}

fn connector_name(name:&str)->bool {
    ["联络线","渡线","走行线","疏解线","到发线","岔道","道岔"].iter().any(|word|name.contains(word))
}

fn line_alias(name:&str)->String {
    let name=name.trim();
    for (suffix,base) in [("高速铁路","高速线"),("高铁","高速线"),("上行线","线"),("下行线","线")] {
        if let Some(prefix)=name.strip_suffix(suffix).filter(|s|!s.is_empty()) {return format!("{prefix}{base}")}
    }
    name.to_owned()
}

fn normalize(p:&[Clip])->Vec<Clip>{
    let mut out:Vec<Clip>=Vec::new();
    for x in p.iter().filter(|v| (v.2-v.3).abs()>1e-8){
        if let Some(prev)=out.last_mut().filter(|r|r.0==x.0&&r.1==x.1&&(r.3-x.2).abs()<1e-8){
            prev.3=x.3;
        }else{out.push(x.clone());}
    }
    out
}

fn read_tracks(g:&Connection,path:&[Clip])->Result<HashMap<String,Track>> {
    let ids=serde_json::to_string(&path.iter().map(|x|x.0.as_str()).collect::<BTreeSet<_>>())?;
    let mut stmt=g.prepare_cached(
        "SELECT t.id,t.from_node,t.to_node,t.forward,t.reverse,
         e.kind='rail' AND e.status='operating' AND e.class NOT IN ('unknown','yard','spur','freight'),
         l.id,l.name,t.meters,e.class,json_extract(o.tags,'$.name'),json_extract(o.tags,'$.ref'),
         json_extract(lo.tags,'$.ref'),e.status
         FROM json_each(?1) j JOIN edge t ON t.id=j.value JOIN entity e ON e.id=t.id
         LEFT JOIN source_object o ON o.ref=e.source_ref
         LEFT JOIN line_member m ON m.member_id=t.id
         LEFT JOIN entity l ON l.id=m.line_id AND l.kind='line' AND l.class='railway' AND l.status NOT IN ('construction','planned','disused')
         LEFT JOIN source_object lo ON lo.ref=l.source_ref")?;
    let mut rows=stmt.query([ids])?;let mut out=HashMap::new();
    let mut preferred:HashMap<String,(u8,BTreeMap<String,String>)>=HashMap::new();
    while let Some(r)=rows.next()?{
        let key:String=r.get(0)?;
        let class:String=r.get(9)?;
        let raw:Option<String>=r.get(10)?;
        let track_ref:Option<String>=r.get(11)?;
        let local=matches!(class.as_str(),"yard"|"siding"|"crossover")||raw.as_deref().is_some_and(connector_name);
        if !out.contains_key(&key){out.insert(key.clone(),Track{from:r.get(1)?,to:r.get(2)?,forward:r.get(3)?,reverse:r.get(4)?,active:r.get(5)?,meters:r.get(8)?,class:class.clone(),lifecycle:r.get(13)?,lines:BTreeMap::new(),memberships:BTreeMap::new(),local_connector:local});}
        if let (Some(id),Some(name))=(r.get::<_,Option<String>>(6)?,r.get::<_,Option<String>>(7)?) {
            if !meaningful_name(&name){continue}
            let member_ref:Option<String>=r.get(12)?;
            // A primary track label or matching railway reference can resolve
            // overlap only among actual canonical memberships of this track.
            let same_ref=track_ref.as_ref().zip(member_ref.as_ref()).is_some_and(|(a,b)|a==b&&!a.is_empty());
            let conflicting_ref=track_ref.as_ref().zip(member_ref.as_ref()).is_some_and(|(a,b)|!a.is_empty()&&!b.is_empty()&&a!=b);
            let priority=if conflicting_ref{0}else if raw.as_deref()==Some(name.as_str()){3}
                else if raw.as_deref().is_some_and(|n|line_alias(n)==line_alias(&name)){2}else if same_ref{1}else{0};
            if priority>0 {
                let (best,choices)=preferred.entry(key.clone()).or_default();
                if priority>*best{*best=priority;choices.clear();}
                if priority==*best{choices.insert(id.clone(),name.clone());}
            }
            out.get_mut(&key).unwrap().lines.insert(id,name);
        }
    }
    for (id,track) in &mut out {
        track.memberships=track.lines.clone();
        if let Some((_,choices))=preferred.remove(id).filter(|(_,v)|v.len()==1){track.lines=choices;}
        if track.local_connector||!track.lines.is_empty()&&track.lines.values().all(|name|connector_name(name)) {
            track.local_connector=true;
            track.lines.clear();
        }
    }
    Ok(out)
}

pub(crate) fn candidate_railway_names(g:&Connection,path:&[Clip])->Vec<String>{
    // Prefer the explicitly named physical running ways over old/superposed
    // line relations. Yard track labels and route/train relations aren't lines.
    let mut names=Vec::new();
    if let Ok(mut q)=g.prepare_cached("SELECT e.name,t.meters FROM entity e JOIN source_object s ON e.source_ref=s.ref
       JOIN edge t ON t.id=e.id WHERE e.id=?1 AND e.kind='rail' AND e.status='operating'
       AND json_extract(s.tags,'$.usage') IN ('main','branch')
       AND json_extract(s.tags,'$.name')=e.name") {
        for (i,clip) in path.iter().enumerate() {
            if let Ok(Some((name,meters)))=q.query_row([&clip.0],|r|Ok((r.get::<_,String>(0)?,r.get::<_,f64>(1)?))).optional()
                && (i>0&&i+1<path.len() || meters*(clip.3-clip.2).abs()>=2.)
                && meaningful_name(&name) && ["线","铁路","客专","高铁","城际"].iter().any(|word|name.contains(word))
                && names.last()!=Some(&name) {names.push(name);}
        }
    }
    if !names.is_empty(){return names}
    let Ok(assets)=read_tracks(g,path)else{return Vec::new()};
    let mut out=Vec::new();
    for (_,_,lines,legal) in spans(path,&assets){
        if !legal||lines.len()!=1 {continue}
        let name=lines.into_values().next().unwrap();
        if meaningful_name(&name)&&out.last()!=Some(&name){out.push(name)}
    }
    out
}

fn has_relation_members(g:&Connection)->Result<bool>{
    Ok(g.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='source_relation_member')",
        [],|r|r.get(0))?)
}

fn meaningful_name(name:&str)->bool{
    let s=name.trim();
    !s.is_empty()&&!matches!(s,"铁路设施"|"国铁设施"|"铁路车站"|"国铁车站"|"车站"|"火车站"|
        "线路所"|"道岔"|"铁路道岔"|"股道"|"国铁轨道"|"铁路轨道"|"未命名接轨点"|"未命名车站"|
        "客场"|"货场"|"综合场"|"站场"|"高速场"|"到发场"|"调车场"|"编组场"|"联络线"|"铁路站场"|
        "未知"|"不明")
        && !s.as_bytes().iter().all(u8::is_ascii_digit) && !s.to_ascii_lowercase().starts_with("osm:")
        && uuid::Uuid::parse_str(s).is_err()
}

/// Explicit source membership only; the nearest facility is not an owner.
pub(crate) fn node_place(g:&Connection,node:&str)->Result<Option<(String,String)>>{
    let mut direct=g.prepare_cached("SELECT DISTINCT e.id,e.name FROM node n
      CROSS JOIN entity e ON e.source_ref=n.source_ref
      WHERE n.id=?1 AND e.name<>'' AND (e.kind='station' AND e.class='rail_station'
        OR e.kind='facility' AND instr(e.name,'线路所')>0 AND e.class IN ('junction','crossover','spur_junction','signal_box'))
      AND e.status NOT IN ('planned','construction','disused') LIMIT 2")?;
    let direct=direct.query_map([node],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?.into_iter().filter(|(_,n)|meaningful_name(n)).collect::<Vec<_>>();
    if direct.len()==1 {return Ok(direct.into_iter().next())}
    if !direct.is_empty()||!has_relation_members(g)? {return Ok(None)}
    let mut stmt=g.prepare_cached("SELECT DISTINCT e.id,e.name FROM node n
      CROSS JOIN source_relation_member a ON a.member_ref=n.source_ref AND a.role IN ('stop','stop_entry_only','stop_exit_only')
      CROSS JOIN source_object rel ON rel.ref=a.relation_ref AND json_extract(rel.tags,'$.public_transport')='stop_area'
      CROSS JOIN source_relation_member b ON b.relation_ref=rel.ref
      CROSS JOIN entity e ON e.source_ref=b.member_ref AND e.kind='station' AND e.class='rail_station'
      WHERE n.id=? AND e.name<>'' AND e.status NOT IN ('planned','construction','disused') LIMIT 2")?;
    let rows=stmt.query_map([node],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?)))?
        .collect::<rusqlite::Result<Vec<_>>>()?.into_iter().filter(|(_,n)|meaningful_name(n)).collect::<Vec<_>>();
    Ok((rows.len()==1).then(||rows[0].clone()))
}

pub(crate) fn place_members(g:&Connection,id:&str)->Result<BTreeSet<String>>{
    let owner:Option<String>=g.query_row("SELECT source_ref FROM entity WHERE id=?1 AND
       (kind='station' AND class='rail_station' OR kind='facility' AND instr(name,'线路所')>0
         AND class IN ('junction','crossover','spur_junction','signal_box'))
       AND status NOT IN ('planned','construction','disused')",[id],|r|r.get(0)).optional()?;
    let Some(owner)=owner else{return Ok(BTreeSet::new())};
    let mut direct=g.prepare_cached("SELECT id FROM node WHERE network='rail' AND (id=?1 OR source_ref=?2)")?;
    let mut out=direct.query_map(params![id,owner],|r|r.get(0))?.collect::<rusqlite::Result<BTreeSet<_>>>()?;
    if has_relation_members(g)? {
        let mut stmt=g.prepare_cached("SELECT DISTINCT n.id FROM source_relation_member a
          CROSS JOIN source_object rel ON rel.ref=a.relation_ref AND json_extract(rel.tags,'$.public_transport')='stop_area'
          CROSS JOIN source_relation_member b ON b.relation_ref=rel.ref AND b.role IN ('stop','stop_entry_only','stop_exit_only')
          CROSS JOIN node n ON n.source_ref=b.member_ref AND n.network='rail' WHERE a.member_ref=?")?;
        out.extend(stmt.query_map([owner],|r|r.get(0))?.collect::<rusqlite::Result<Vec<String>>>()?);
    }
    Ok(out)
}

fn end(g:&Connection,id:&str,label:Option<&str>,clip:&Clip,arrival:bool)->Result<Value>{
    let mut stmt=g.prepare_cached(
        "SELECT n.longitude,n.latitude,coalesce(nullif(json_extract(o.tags,'$.name:zh'),''),nullif(json_extract(o.tags,'$.name'),'')),n.source_ref
         FROM node n LEFT JOIN source_object o ON o.ref=n.source_ref WHERE n.id=?")?;
    let r:Option<(f64,f64,Option<String>,String)>=stmt.query_row(
         [id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?))).optional()?;
    let f=if arrival{clip.3}else{clip.2};
    let clipped=(f-if clip.1==arrival{1.}else{0.}).abs()>1e-8;
    // A clipped interior point does not inherit the name of the track end.
    let place=if clipped{None}else{node_place(g,id)?};
    let precise=if clipped{None}else{r.as_ref().and_then(|x|x.2.as_deref())};
    let (name,basis)=match (label.filter(|name|meaningful_name(name)),place.as_ref()) {
        (Some(l),_)=>(l,"timetable_outer"),
        (_,Some((_,p)))=>(p.as_str(),"mapped_place"),
        _=>("","unidentified"),
    };
    let source_ref=if clipped{None}else{r.as_ref().map(|x|x.3.clone())};
    Ok(json!({"id":id,"name":name,"name_basis":basis,"source_ref":source_ref,"source_name":precise,
        "point":if clipped{None}else{r.map(|(x,y,_,_)|[x,y])},"clip":clipped,
        "track":clip.0,"forward":clip.1,"fraction":f,"place_id":place.map(|p|p.0)}))
}

fn add_context(port:&mut Value,left:&str,right:&str,kind:&str) {
    if port["name_basis"]!="unidentified"{return}
    let left=if meaningful_name(left){left.trim()}else{""};
    let right=if meaningful_name(right){right.trim()}else{""};
    let range=match (left,right){
        ("","")=>"本区段".to_owned(),
        (a,"")|("",a)=>format!("{a}附近区段"),
        (a,b) if a==b=>format!("{a}区段"),
        (a,b)=>format!("{a}—{b}区间"),
    };
    port["location_hint"]=json!(format!("{range} · {kind}"));
    port["name"]=json!("");
    port["name_basis"]=json!("route_context");
}

fn verified_owner(port:&Value)->bool {
    matches!(port["name_basis"].as_str(),Some("mapped_place"|"named_source_node"|"timetable_outer"|"audited_signed_pair"|"timetable_line_boundary"))
}

fn open_junction_names(path:&Path,scope:&str)->Option<Connection>{
    if !path.is_file(){return None}
    let db=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).ok()?;
    let valid=db.query_row("SELECT EXISTS(SELECT 1 FROM junction_meta WHERE scope=?)",
        [scope],|r|r.get::<_,bool>(0)).ok()?;
    valid.then_some(db)
}

fn apply_audited_name(g:&Connection,names:Option<&Connection>,probes:&mut Network<'_>,a:&mut Value,b:&mut Value){
    let Some(names)=names else{return};
    if a["status"]=="failed"||b["status"]=="failed"||a["to"]["clip"]==true||b["from"]["clip"]==true{return}
    let Some(node)=a["to"]["id"].as_str().filter(|n|!n.is_empty()&&b["from"]["id"]==*n)else{return};
    let (Some(l),Some(r))=(last_clip(a),first_clip(b)) else{return};
    let mapped=audited_match(names,node,&l,&r);
    let Some((id,relation,evidence))=mapped else{
        let mut stmt=match names.prepare_cached("SELECT label,evidence FROM junction_context WHERE node=?1
            AND in_edge=?2 AND in_forward=?3 AND out_edge=?4 AND out_forward=?5"){
            Ok(q)=>q,Err(_)=>return
        };
        let ctx=stmt.query_row(params![node,l.0,l.1,r.0,r.1],|x|
            Ok((x.get::<_,String>(0)?,x.get::<_,String>(1)?)));
        if let Ok((label,evidence))=ctx {
            if meaningful_name(&label)&&label.len()<=200&&!evidence.trim().is_empty()&&evidence.len()<=1500
                && probes.contact(&l,&r).is_ok(){
                for port in [&mut a["to"],&mut b["from"]]{
                    if verified_owner(port)||port["name_basis"]=="timetable_call"{continue}
                    port["location_hint"]=json!(label);
                    port["name"]=json!("");
                    port["name_basis"]=json!("audited_context");
                    port["junction_context_evidence"]=json!(evidence);
                }
            }
        }
        return
    };
    if !matches!(relation.as_str(),"exact_turnout_of"|"inside_named_station_yard")
        || evidence.trim().is_empty()||evidence.len()>1500||probes.contact(&l,&r).is_err(){return}
    let asset=g.query_row("SELECT name,kind,class,source_ref FROM entity WHERE id=? AND name<>''
        AND status NOT IN ('planned','construction','disused','abandoned')",[&id],
        |r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?))).optional();
    let Ok(Some((name,kind,class,place_source)))=asset else{return};
    let office=kind=="facility"&&matches!(class.as_str(),"junction"|"crossover"|"spur_junction"|"signal_box")
        &&name.contains("线路所");
    let station=kind=="station"&&class=="rail_station";
    let yard=kind=="facility"&&class=="rail_yard_site"&&relation=="inside_named_station_yard";
    if !meaningful_name(&name)||!office&&!station&&!yard{return}
    for port in [&mut a["to"],&mut b["from"]]{
        if yard {
            port["yard_detail"]=json!(name);
            port["yard_evidence"]=json!(evidence);
            continue
        }
        if matches!(port["name_basis"].as_str(),Some("mapped_place"|"timetable_outer"|"audited_signed_pair")){continue}
        port["name"]=json!(name);port["name_basis"]=json!("audited_signed_pair");
        port["junction_evidence"]=json!(evidence);port["junction_relation"]=json!(relation);
        port["junction_entity_kind"]=json!(if office{"line_office"}else if station{"station"}else{"yard"});
        port["junction_evidence_source"]=json!(place_source);
        if office||station{port["place_id"]=json!(id);}
    }
}

fn last_clip(row:&Value)->Option<Clip>{
    row["clips"].as_array()?.last().and_then(|v|serde_json::from_value(v.clone()).ok())
}
fn first_clip(row:&Value)->Option<Clip>{
    row["clips"].as_array()?.first().and_then(|v|serde_json::from_value(v.clone()).ok())
}

fn audited_match(db:&Connection,node:&str,l:&Clip,r:&Clip)->Option<(String,String,String)>{
    let mut stmt=db.prepare_cached("SELECT place_id,relation,evidence FROM junction_name
       WHERE node=?1 AND in_edge=?2 AND in_forward=?3 AND out_edge=?4 AND out_forward=?5").ok()?;
    stmt.query_row(params![node,l.0,l.1,r.0,r.1],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).ok()
}

fn apply_audited_rows(g:&Connection,names:Option<&Connection>,rows:&mut[Value]){
    if names.is_none(){return}
    let mut probes=Network::new(g);
    for i in 1..rows.len(){
        let (before,after)=rows.split_at_mut(i);
        apply_audited_name(g,names,&mut probes,&mut before[i-1],&mut after[0]);
    }
}

fn direction(t:Option<&Track>,d:bool)->bool{
    t.is_some_and(|x|x.active&&(if d{x.forward}else{x.reverse}))
}
fn track_guard(t:Option<&Track>,forward:bool)->Option<&'static str>{
    let Some(t)=t else{return Some("missing_edge")};
    if !t.active {
        if t.lifecycle!="operating"{return Some("lifecycle")}
        return Some(match t.class.as_str(){
            "yard"=>"yard_scope","spur"=>"spur_scope","freight"=>"freight_scope",
            "unknown"=>"unknown_class",_=>"ineligible_class",
        });
    }
    if !(if forward{t.forward}else{t.reverse}){return Some("direction")}
    None
}
fn guard_message(g:&str)->&'static str{match g {
    "yard_scope"=>"运行图把该轨段列为站场股道，通用客运范围未授权；需核对该车次的精确股道进路",
    "spur_scope"=>"运行图把该轨段列为支线股道，通用客运范围未授权",
    "freight_scope"=>"运行图把该轨段列为货运股道，通用客运范围未授权",
    "unknown_class"=>"轨段分类未知，须先核对线路用途",
    "lifecycle"=>"轨段未标为运营状态，须先核对适用日期",
    "missing_edge"=>"当前地图版本未找到原参考轨段",
    "ineligible_class"=>"当前地图版本未把该轨段纳入客运轨段范围",
    "direction"=>"当前地图未允许参考径路使用的运行方向",
    _=>"当前图无法核验参考轨段",
}}
fn oriented(t:&Track,d:bool)->(&str,&str){if d{(&t.from,&t.to)}else{(&t.to,&t.from)}}
fn continuous(t:&HashMap<String,Track>,a:&Clip,b:&Clip)->bool{
    let (Some(l),Some(r))=(t.get(&a.0),t.get(&b.0))else{return false};
    a.0==b.0&&a.1==b.1&&(a.3-b.2).abs()<1e-8 ||
    oriented(l,a.1).1==oriented(r,b.1).0
       &&(a.3-if a.1{1.}else{0.}).abs()<1e-8&&(b.2-if b.1{0.}else{1.}).abs()<1e-8
}

fn reversal(a:&Clip,b:&Clip)->bool {
    a.0==b.0&&a.1!=b.1&&(a.3-b.2).abs()<1e-8
}

// Consume the longest span for which one source line is common to every known
// member. Station yards without relation membership are not inferred to belong
// to either adjacent line. Multiple surviving identities remain explicit.
fn spans(path:&[Clip],t:&HashMap<String,Track>)->Vec<(usize,usize,BTreeMap<String,String>,bool)>{
    let empty=BTreeMap::new();
    let mut out=Vec::new();let mut i=0;
    while i<path.len(){
        let good=direction(t.get(&path[i].0),path[i].1);
        let mut choices=t.get(&path[i].0).map_or_else(BTreeMap::new,|v|v.lines.clone());
        let mut z=i+1;
        while z<path.len() {
            let pass=direction(t.get(&path[z].0),path[z].1);
            if good!=pass||!continuous(t,&path[z-1],&path[z]){break}
            let next=t.get(&path[z].0).map_or(&empty,|v|&v.lines);
            if choices.is_empty()&&next.is_empty(){z+=1;continue}
            let common=choices.iter().filter(|(k,_)|next.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
            if common.is_empty(){break} choices=common;z+=1;
        }
        out.push((i,z,choices,good));i=z;
    }
    out
}
#[cfg(test)]
fn cover_internal_station_gaps(path:&[Clip],tracks:&mut HashMap<String,Track>,
        safe_join:impl FnMut(&Clip,&Clip)->bool){
    let mut safe_join=safe_join;
    let mut i=1;
    while i<path.len() {
        if !tracks.get(&path[i].0).is_some_and(|t|t.lines.is_empty()) {i+=1;continue}
        let a=i;let mut meters=0.;
        while i<path.len() {
            let Some(t)=tracks.get(&path[i].0)else{break};
            if !t.lines.is_empty(){break}
            meters+=t.meters*(path[i].3-path[i].2).abs();i+=1;
        }
        if i==a{i+=1;continue}
        if i==path.len()||meters>1800.||i-a>24||!path[a-1..=i].windows(2).all(|p|continuous(tracks,&p[0],&p[1])&&safe_join(&p[0],&p[1])){continue}
        let (Some(left),Some(right))=(tracks.get(&path[a-1].0),tracks.get(&path[i].0))else{continue};
        let common=left.lines.iter().filter(|(k,_)|right.lines.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
        if common.len()!=1{continue}
        for r in &path[a..i]{if let Some(t)=tracks.get_mut(&r.0){t.lines=common.clone();}}
    }
}
fn project(g:&Connection,path:&[Clip],start:Option<&str>,finish:Option<&str>,known:bool,names:Option<&Connection>,boundaries:&operational_identity::Boundaries)->Result<Vec<Value>> {
    project_with_permit(g,path,start,finish,known,names,boundaries,&BTreeSet::new())
}
fn project_with_permit(g:&Connection,path:&[Clip],start:Option<&str>,finish:Option<&str>,known:bool,names:Option<&Connection>,boundaries:&operational_identity::Boundaries,yard:&BTreeSet<String>)->Result<Vec<Value>> {
    let mut rows=project_scoped(g,path,start,finish,known,yard,boundaries)?;
    apply_audited_rows(g,names,&mut rows);
    // Neighboring established route names, in path order. Never assign the
    // stable ID or ownership of a nearby station or junction to this point.
    let mut next=vec![String::new();rows.len().saturating_mul(2)];
    let mut anchor=String::new();
    for (i,row) in rows.iter().enumerate().rev(){
        for (j,key) in ["to","from"].into_iter().enumerate(){
            if verified_owner(&row[key]) {anchor=row[key]["name"].as_str().unwrap_or("").to_owned();}
            next[i*2+1-j]=anchor.clone();
        }
    }
    let mut prev=String::new();
    for (i,row) in rows.iter_mut().enumerate(){
        for (j,key) in ["from","to"].into_iter().enumerate(){
            if verified_owner(&row[key]) {prev=row[key]["name"].as_str().unwrap_or("").to_owned();}
            add_context(&mut row[key],&prev,&next[i*2+j],"接轨位置待核");
        }
    }
    let mut probes=Network::new(g);
    Ok(checked_presentation(rows,&mut probes))
}

fn project_scoped(g:&Connection,path:&[Clip],start:Option<&str>,finish:Option<&str>,known:bool,yard:&BTreeSet<String>,boundaries:&operational_identity::Boundaries)->Result<Vec<Value>> {
    let mut assets=read_tracks(g,path)?;
    // These edges were validated for this editing draft only; default callers
    // still have an empty set. Never infer a business line for an unnamed lead.
    for id in yard {if let Some(t)=assets.get_mut(id){t.active=true;}}
    let (operating,anchors)=operational_identity::select(g,&mut assets,path,boundaries);

    let mut out=Vec::new();
    for (i,z,choices,valid) in spans(path,&assets){
        let a=&path[i];let b=&path[z-1];
        let from=assets.get(&a.0).map_or("",|v|oriented(v,a.1).0);
        let to=assets.get(&b.0).map_or("",|v|oriented(v,b.1).1);
        let label=if choices.len()==1 {choices.values().next().cloned()}else{None};
        let id=if choices.len()==1 {choices.keys().next().cloned()}else{None};
        if i>0&&!continuous(&assets,&path[i-1],a)&&!reversal(&path[i-1],a) {
            let before=&path[i-1];
            let prior=assets.get(&before.0).map_or("",|t|oriented(t,before.1).1);
            out.push(json!({"from":end(g,prior,None,before,true)?,"to":end(g,from,None,a,false)?,"status":"failed",
                "reason":"原径路相邻有向轨端不连续","blocking_evidence":true}));
        }
        let mut from=end(g,from,(i==0).then_some(start).flatten(),a,false)?;
        let mut to=end(g,to,(z==path.len()).then_some(finish).flatten(),b,true)?;
        operational_identity::set_boundary(&mut from,anchors.get(&i));
        operational_identity::set_boundary(&mut to,anchors.get(&z));
        let guard=(!valid).then(||path[i..z].iter()
            .filter_map(|c|track_guard(assets.get(&c.0),c.1))
            .collect::<BTreeSet<_>>());
        let reason=if let Some(guards)=guard.as_ref(){
            guards.iter().map(|g|guard_message(g)).collect::<Vec<_>>().join("；")
        }else if choices.is_empty(){"原参考径路未识别唯一线路".to_owned()}
        else if choices.len()>1{"有多个来源线路重叠".to_owned()}
        else if !known{"局部参考未证实运营".to_owned()}else{String::new()};
        let mut row=json!({"from":from,"to":to,
          "line_id":id,"line_name":label,"line_options":choices,
          "operational_identity":operating.get(&i),
          "status":if !valid&&known{"failed"}else if !known||choices.len()!=1{"candidate"}else{"bound"},
          "reason":if !valid{reason.as_str()}else if choices.is_empty(){"原参考轨道未归属到唯一线路"}else if choices.len()>1{"有多条来源线路重叠"}else if !known{"局部参考，未验证整趟"}else{""},
          "local_connector":path[i..z].iter().all(|c|assets.get(&c.0).is_some_and(|t|t.local_connector)),
          "track_count":z-i, "span_meters":path[i..z].iter().map(|c|assets.get(&c.0)
              .map_or(f64::INFINITY,|t|t.meters*(c.3-c.2).abs())).sum::<f64>(),
          "clips":known.then_some(&path[i..z]), "trace":known.then(||path[i..z].iter().map(|x|(&x.0,x.1)).collect::<Vec<_>>())});
        if let Some(guard)=guard {row["track_guard_reasons"]=json!(guard);}
        out.push(row);
    }
    Ok(out)
}
fn evidence_label(raw:&str)->String {
    let Ok(record)=serde_json::from_str::<Value>(raw) else{return raw.to_owned()};
    let label=match record["status"].as_str(){
        Some("verified_local_draft")=>"区段拓扑、时刻与临台位置已核验；本车实际用道未证实",
        Some("verified_topology_draft")=>"区段拓扑与时刻已核验；乘降股道待核验",
        _=>"区段拓扑与时刻已核验，仅供编排草稿",
    };
    if let Some(id)=record["source_run"].as_str().filter(|s|!s.is_empty()) {
        format!("{label}（来源运行实例：{id}）")
    }else{label.to_owned()}
}

/// Read the same workspace version as run detail/replay. A missing stored
/// reference is an error, since falling back would show a different route.
pub(crate) fn effective_override(b:&Connection,g:&Connection,work:&Connection,detail:&Value,snapshot:&str,scope:&str,
    day:&str,run:&str,junction_path:&Path)->Result<Value>{
    let manual=&detail["manual_corridor"];
    let id=manual["id"].as_str().context("缺少有效径路版本")?;
    let version=u32::try_from(manual["version"].as_u64().context("缺少有效径路版本号")?)?;
    let payload:String=work.query_row("SELECT payload FROM ops_corridor WHERE snapshot=?1 AND id=?2 AND version=?3",
        params![snapshot,id,version],|r|r.get(0)).context("有效径路引用的共享通道版本已缺失")?;
    let payload:Value=serde_json::from_str(&payload)?;
    let path=payload["edge_refs"].as_array().context("有效径路缺少有向轨段")?.iter().map(|r|->Result<Clip>{
        let f=r["forward"].as_bool().context("缺少轨道方向")?;
        Ok((r["edge_id"].as_str().context("缺少稳定轨道 ID")?.to_owned(),f,if f{0.}else{1.},if f{1.}else{0.}))
    }).collect::<Result<Vec<_>>>()?;
    ensure!(!path.is_empty()&&path.len()<=60_000,"有效径路轨段数量无效");
    let stops=timetable_stops(b,run)?;
    let a=&stops.first().context("缺少始发站")?.name;
    let z=&stops.last().context("缺少终到站")?.name;
    let names=open_junction_names(junction_path,scope);
    let mut rows=project(g,&path,Some(a),Some(z),true,names.as_ref(),&operational_identity::Boundaries::new())?;
    annotate_physical_names(g,&mut rows);
    finish_editable_rows(&mut rows);
    let proof=rows.first().map(|r|r["presentation_proof"].clone());
    let group=format!("{:x}",Sha256::digest(serde_json::to_vec(&(scope,id,version,&path))?));
    Ok(json!({"day":day,"run":run,"code":detail["code"],"group":group,"corridor":id,"effective_version":version,
        "reference_source":manual["name"],"refs":[{"code":detail["code"],"run":run}],"rows":rows,
        "presentation_proof":proof,"first":a,"last":z}))
}

pub(crate) fn execute(b:&Connection,g:&Connection,day:&str,run:&str,scope:&str,local:Option<Value>,partial:&Path,junction_path:Option<&Path>)->Result<Value>{
    let junction_names=junction_path.and_then(|p|open_junction_names(p,scope));
    chrono::NaiveDate::parse_from_str(day,"%Y-%m-%d")?;
    let (name,a,z,corridor,hold_reason):(String,String,String,Option<String>,Option<String>)=b.query_row(
        "SELECT r.code,coalesce(a.name,r.origin),coalesce(z.name,r.destination),r.corridor,r.reason FROM run r
         LEFT JOIN station a ON a.id=r.origin LEFT JOIN station z ON z.id=r.destination
         WHERE r.day=? AND r.id=? AND r.record='dated_plan'",
        params![day,run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?)))?;
    if let Some(cid)=corridor{
        let (serialized,source,parts):(String,String,String)=b.query_row("SELECT edges,source,parts FROM corridor WHERE id=?",[&cid],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
        let raw:Vec<Clip>=serde_json::from_str(&serialized).context("参考通道轨段格式错误")?;
        ensure!(raw.len()<=60000,"参考通道轨段超出安全上限");
        let path=normalize(&raw);
        let group_id=format!("{:x}",Sha256::digest(serde_json::to_vec(&(scope,&path))?));
        // Legacy duplicate IDs may contain exactly the same directed clips.
        // Matching geography never transfers a timetable or a dispatch claim.
        let mut unique=b.prepare_cached("SELECT code,id FROM run WHERE day=?1 AND record='dated_plan' AND corridor=?2 ORDER BY code,id LIMIT 501")?;
        let refs=unique.query_map(params![day,cid],|r|Ok(json!({"code":r.get::<_,String>(0)?,"run":r.get::<_,String>(1)?})))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let boundaries=operational_identity::timetable_boundaries(b,g,day,run,&cid,&parts,&path).unwrap_or_default();
        let scoped=cid.starts_with(crate::passenger_simulation::PREFIX);
        let permission=if scoped{
            match crate::passenger_simulation::verify(b,g,scope,day,run,&cid){
                Ok(ok)=>Some(ok),
                Err(err)=>{
                    // Refuse official display/replay, but retain the source rows
                    // and strict current-map diagnostics for independent repair.
                    let mut evidence=project(g,&path,Some(&a),Some(&z),true,junction_names.as_ref(),&boundaries)?;
                    annotate_physical_names(g,&mut evidence);
                    finish_editable_rows(&mut evidence);
                    return Ok(json!({"day":day,"run":run,"code":name,"group":null,"corridor":null,
                        "first":a,"last":z,"refs":[],"rows":[],"projection":evidence,
                        "scope_simulation_withheld":true,"reference_source":format!("模拟参考暂扣：{err}")}));
                },
            }
        }else{None};
        let mut rows=if let Some(p)=permission.as_ref(){
            project_with_permit(g,&path,Some(&a),Some(&z),true,junction_names.as_ref(),&boundaries,&p.yard)?
        }else{project(g,&path,Some(&a),Some(&z),true,junction_names.as_ref(),&boundaries)?};
        annotate_physical_names(g,&mut rows);
        // An unavailable or stale motion sequence may not change the formal
        // corridor. It only lacks a precise timetable contact in this drawer.
        let _=annotate_reference_calls(b,day,run,&cid,&parts,&path,&mut rows);
        finish_editable_rows(&mut rows);
        let proof=rows.first().map(|r|r["presentation_proof"].clone());
        return Ok(json!({"day":day,"run":run,"code":name,"group":group_id,
            "corridor":cid,"reference_source":if scoped{format!("模拟参考（仅此日及精确客运股道许可） · {source}")}else{source},"refs":refs,"rows":rows,"presentation_proof":proof,"first":a,"last":z}));
    }
    let mut rows=Vec::new();
    let mut projection=Vec::new();
    if let Some(v)=local {
        let stops = timetable_stops(b,run)?;
        let sidecar=load_partial(partial,scope,day,run,&stops).unwrap_or_default();
        projection=partial_projection(g,&v,&stops,&sidecar,name.starts_with(['G','D','C','S']),junction_names.as_ref())?;
        annotate_physical_names(g,&mut projection);
        finish_editable_rows(&mut projection);
        if let Some(db)=junction_names.as_ref() {
            for row in &mut projection {
                if let Some(options)=row["reference_preview"].as_array_mut(){
                    for v in options {read_candidate_contacts(db,day,run,v);}
                }
            }
        }
        // An unbound run is not a corridor. These are repair windows, not
        // concatenated full edges pretending to be a connected shared route.
        // The repair engine owns the clipped candidates and exact station seams.
        rows=repair_windows(&v);
        let mut stmt=b.prepare_cached("SELECT arrival,departure FROM stop WHERE run=? ORDER BY seq")?;
        let clock=stmt.query_map([run],|r|Ok((r.get::<_,Option<i64>>(0)?,r.get::<_,Option<i64>>(1)?)))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        if clock.len()==rows.len()+1 {
            for (row,pair) in rows.iter_mut().zip(clock.windows(2)) {
                if let (Some(departure),Some(arrival))=(pair[0].1,pair[1].0) {
                    if (0..259200).contains(&departure)&&(departure..259200).contains(&arrival) {
                        row["clock"]=json!({"departure":departure,"arrival":arrival,"seconds":arrival-departure});
                    }
                }
            }
        }
    }
    let proof=projection.first().map(|r|r["presentation_proof"].clone());
    let validation=unbound_validation(hold_reason.as_deref(),&rows,&projection);
    Ok(json!({"day":day,"run":run,"code":name,"group":null,"refs":[],"rows":rows,"projection":projection,
        "whole_route_validation":validation,"presentation_proof":proof,"first":a,"last":z}))
}

fn unbound_validation(reason:Option<&str>,windows:&[Value],projection:&[Value])->Value {
    let reason=reason.filter(|r|!r.is_empty()).unwrap_or("unbound");
    let (kind,message)=match reason {
        "missing_or_conflicting_times"|"source_time_conflict"=>("timetable","时刻缺失或冲突，须按本运营日核对。轨道区段已核验不代表时刻通过。"),
        "incomplete_topology"=>("topology","尚无已绑定的完整径路。已核验轨段仅表示局部接续，不代表整趟已贯通。"),
        "unresolved_track_turn"|"reference_crossing_conflict"|"station_track_discontinuity"=>
            ("track_contact","存在尚未通过的接轨或方向约束。仅以可定位的轨道断点标红。"),
        _=>("unverified","尚无已绑定的完整径路。区段核验和整趟验收分别计算。"),
    };
    // A formal whole-run hold is not necessarily a missing piece of track.
    // Preserve the original exact diagnostic windows without inventing an
    // extra row or changing signed geometry, coordinates or replay.
    let unresolved:Vec<_>=windows.iter().filter(|w| w["status"]=="failed"||w["reported_join"].is_object())
        .map(|w|json!({"index":w["local_index"],"from":w["from"]["name"],"to":w["to"]["name"],
           "reason":w["reason"],"reported_join":w["reported_join"]})).collect();
    json!({"state":"unbound","kind":kind,"source_reason":reason,"message":message,
          "red_track_rows":projection.iter().filter(|r|r["status"]=="failed").count(),
          "pending_rows":projection.iter().filter(|r|matches!(r["status"].as_str(),Some("candidate"|"pending"))).count(),
          "diagnostics":unresolved})
}


// Rail labels are hints from the actual canonical running ways. They do not
// create line membership IDs or alter selected lines, edits, or replay.
fn annotate_physical_names(g:&Connection,rows:&mut [Value]){
    for r in rows.iter_mut().filter(|r|r["line_id"].is_null()&&r["status"]!="failed"){
        let clips=read_clips(r);
        if clips.is_empty(){continue}
        let names=candidate_railway_names(g,&clips);
        if !names.is_empty(){r["physical_line_labels"]=json!(names);}
    }
}
fn annotate_reference_calls(b:&Connection,day:&str,run:&str,corridor:&str,parts:&str,path:&[Clip],rows:&mut [Value])->Result<()>{
    let stops=timetable_stops(b,run)?;
    if stops.len()<2{return Ok(())}
    let calls=stops.iter().map(|s|(s.id.clone(),s.arrival,s.departure)).collect::<Vec<_>>();
    let ids=crate::research::reference_leg_ids(b,run,day,corridor,parts,&calls)?;
    if ids.len()+1!=stops.len(){return Ok(())}
    let mut stmt=b.prepare_cached("SELECT origin,destination,edges FROM leg WHERE id=?")?;
    let mut raw=Vec::new();
    let mut contacts=Vec::new();
    for (i,id) in ids.iter().enumerate(){
        let (origin,target,edges):(String,String,String)=stmt.query_row([id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
        if origin!=stops[i].id||target!=stops[i+1].id{return Ok(())}
        let clips:Vec<Clip>=serde_json::from_str(&edges)?;
        let (Some(first),Some(last))=(clips.first(),clips.last())else{return Ok(())};
        contacts.push((i,"departure",first.0.clone(),first.1,first.2));
        contacts.push((i+1,"arrival",last.0.clone(),last.1,last.3));
        raw.extend(clips);
        if raw.len()>60_000{return Ok(())}
    }
    if normalize(&raw)!=path{return Ok(())}
    for r in rows {
        let mut track=serde_json::from_value::<Vec<Clip>>(r["junction"]["connector_clips"].clone()).unwrap_or_default();
        track.extend(read_clips(r));
        let mut matched=Vec::new();
        for (i,role,edge,direction,at) in &contacts{
            let in_clip=|c:&Clip|&c.0==edge&&c.1==*direction&&
                if c.1 {if *role=="arrival"{c.2<*at&&*at<=c.3}else{c.2<=*at&&*at<c.3}}
                else {if *role=="arrival"{c.2>*at&&*at>=c.3}else{c.2>=*at&&*at>c.3}};
            if track.iter().filter(|c|in_clip(c)).count()!=1{continue}
            let stop=&stops[*i];
            if !meaningful_name(&stop.name){continue}
            matched.push(json!({"name":stop.name,"station_id":stop.id,"place_id":stop.rail,"ordinal":i,
              "role":role,"edge":edge,"forward":direction,"fraction":at}));
        }
        if let Some(points)=r["internal_points"].as_array_mut(){
            for p in points.iter_mut().filter(|p|p["reversal"]==true){
                let (arr,dep)=(&p["arrival"],&p["departure"]);
                let arrive=matched.iter().find(|v|v["role"]=="arrival"&&v["edge"]==arr["track"]&&v["forward"]==arr["forward"]&&v["fraction"]==arr["fraction"]);
                let depart=matched.iter().find(|v|v["role"]=="departure"&&v["edge"]==dep["track"]&&v["forward"]==dep["forward"]&&v["fraction"]==dep["fraction"]);
                if let (Some(a),Some(z))=(arrive,depart)&&a["ordinal"]==z["ordinal"] {
                    p["arrival"]["name"]=a["name"].clone();p["departure"]["name"]=z["name"].clone();
                    p["reason"]=json!("原径路及本次时刻表的同站、同股道、同位置到发方向相反；参考折返位置已匹配，实际调度进路待核");
                }
            }
        }
        if !matched.is_empty(){r["reference_calls"]=json!(matched);}
    }
    Ok(())
}

// Optional immutable scoped proof. A missing match or conflicting evidence
// cannot turn a station candidate red. No inferred actual arrival/berth.
fn read_candidate_contacts(db:&Connection,day:&str,run:&str,v:&mut Value){
    let (Some(variant),Some(clips))=(v["key"].as_str(),v["end_tracks"].as_array())else{return};
    let Ok(mut q)=db.prepare_cached("SELECT DISTINCT evidence FROM continuous_contact
       WHERE day=?1 AND run=?2 AND variant=?3 AND side=?4 AND edge=?5 AND forward=?6 AND fraction=?7 LIMIT 2")
       else{return};
    let mut proofs=Vec::new();
    for (i,side) in ["departure","arrival"].into_iter().enumerate(){
        let proof=clips.get(i).and_then(|c|{
            let (edge,forward,at)=(c[0].as_str()?,c[1].as_bool()?,c[if i==0{2}else{3}].as_f64()?);
            let matches=q.query_map(params![day,run,variant,side,edge,forward,at],|r|r.get::<_,String>(0)).ok()?
                .collect::<rusqlite::Result<Vec<_>>>().ok()?;
            (matches.len()==1&& !matches[0].trim().is_empty()&&matches[0].chars().count()<=280).then(||matches[0].clone())
        });
        proofs.push(proof);
    }
    v["contact_conflicts"]=json!(proofs);
}

#[derive(Debug)]
struct Stop {id:String,name:String,rail:Option<String>,arrival:Option<i64>,departure:Option<i64>}
fn timetable_stops(b:&Connection,run:&str)->Result<Vec<Stop>> {
    let mut st=b.prepare_cached("SELECT s.station,coalesce(t.name,s.station),t.rail_id,s.arrival,s.departure
        FROM stop s LEFT JOIN station t ON t.id=s.station WHERE s.run=? ORDER BY s.seq")?;
    Ok(st.query_map([run],|r|Ok(Stop{id:r.get(0)?,name:r.get(1)?,rail:r.get(2)?,arrival:r.get(3)?,departure:r.get(4)?}))?
      .collect::<rusqlite::Result<_>>()?)
}
type PartialRows=HashMap<usize,(Vec<Clip>,String)>;

fn load_partial(path:&Path,scope:&str,day:&str,run:&str,stops:&[Stop])->Result<PartialRows> {
    if !path.is_file(){return Ok(HashMap::new())}
    let db=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let same:bool=db.query_row("SELECT EXISTS(SELECT 1 FROM partial_meta WHERE scope=?)",[scope],|r|r.get(0))?;
    if !same{return Ok(HashMap::new())}
    let mut st=db.prepare("SELECT slot,origin,destination,clips,evidence FROM partial_interval
        WHERE day=?1 AND run=?2 ORDER BY slot LIMIT 384")?;
    let mut found=st.query(params![day,run])?;
    let mut accepted=HashMap::new();
    while let Some(r)=found.next()? {
        let Ok(slot)=usize::try_from(r.get::<_,i64>(0)?) else {continue};
        let Some((a,b))=stops.get(slot).zip(stops.get(slot.saturating_add(1))) else{continue};
        if a.id!=r.get::<_,String>(1)?||b.id!=r.get::<_,String>(2)?{continue}
        let clips:String=r.get(3)?;
        let evidence:String=r.get(4)?;
        if clips.len()>1_048_576 || evidence.trim().is_empty() || evidence.len()>4096 {continue}
        if let Ok(clips)=serde_json::from_str::<Vec<Clip>>(&clips) {
            accepted.insert(slot,(clips,evidence));
        }
    }
    Ok(accepted)
}

fn stop_anchor(stop:Option<&Stop>,fallback:&Value)->Value {
    if let Some(s)=stop {
        json!({"id":s.rail,"place_id":s.rail,"name":if meaningful_name(&s.name){s.name.as_str()}else{""},"name_basis":"gap_stop","group":s.rail.is_some()})
    }else{json!({"id":"","name":fallback})}
}

fn name_stop_port(port:&mut Value,stop:&Stop) {
    if let Some(group)=stop.rail.as_ref() {
        if !verified_owner(port){port["place_id"]=json!(group);}
        if port["name_basis"]=="unidentified"&&meaningful_name(&stop.name) {
            port["name"]=json!(stop.name);
            port["name_basis"]=json!("timetable_call");
        }
    }
}

fn search_missing_interval(g:&Connection,probes:&mut Network<'_>,from:&Stop,to:&Stop,fast:bool,seconds:i64)->Result<(Vec<Clip>,String)> {
    use crate::operations::branch_search::{Anchor,Limits,search};
    let (Some(a),Some(b))=(&from.rail,&to.rail)else{return Ok((vec![],"缺少车站与轨道关联资料".into()))};
    let nodes=|id:&str|->Result<Vec<String>>{
        let mut nodes=place_members(g,id)?;
        if nodes.is_empty()&&g.query_row("SELECT EXISTS(SELECT 1 FROM node WHERE id=? AND network='rail')",[id],|r|r.get::<_,bool>(0))?{
            nodes.insert(id.to_owned());
        }
        Ok(nodes.into_iter().collect())
    };
    let (a,b)=(nodes(a)?,nodes(b)?);
    if a.is_empty()||b.is_empty(){return Ok((vec![],"缺少有来源的车站轨端".into()))}
    if a.len()>128||b.len()>128{return Ok((vec![],"车站端口数量超出本次搜索限额".into()))}
    if seconds<=0{return Ok((vec![],"区间时刻冲突".into()))}
    let max_meters=(seconds as f64*if fast{400./3.6}else{200./3.6}).min(100_000.);
    let result=search(g,&Anchor::Nodes{ids:a},&Anchor::Nodes{ids:b},Limits{max_meters,max_states:3_000,max_depth:256,max_candidates:12},
        &std::sync::atomic::AtomicBool::new(false))?;
    let limited=result.state_limit||result.length_limit||result.depth_limit||result.candidate_limit;
    let mut paths=result.candidates.into_iter().map(|c|c.clips).filter(|p|probes.validates_partial(p,fast,seconds,&BTreeSet::new())).collect::<Vec<_>>();
    if paths.len()==1&&!limited{return Ok((paths.pop().unwrap(),"当前快照有向实体搜索，唯一时限内区段参考；停靠股道仍待核".into()))}
    let reason=if paths.len()>1{"存在多条有向走法待选"}else if limited{"本次有向搜索达到限额，剩余走法待核"}else{"本次有出处的端口和时限内未搜索到连续径路"};
    Ok((vec![],reason.into()))
}

// A label for unadopted alternatives is allowed only when every complete
// admissible variant independently identifies the same canonical line.
fn common_local_line(g:&Connection, options:&[Value])->Option<(String,String)> {
    if options.is_empty(){return None}
    let mut agreed=None;
    for variant in options {
        let path:Vec<Clip>=serde_json::from_value(variant["signed_clips"].clone()).ok()?;
        let graph=read_tracks(g,&path).ok()?;
        let mut choices=None::<BTreeMap<String,String>>;
        for (clip,rail) in path.iter().map(|p|(p,graph.get(&p.0))) {
            let rail=rail?;
            if !direction(Some(rail),clip.1){return None}
            if rail.local_connector&&rail.lines.is_empty(){continue}
            if rail.lines.is_empty(){return None}
            if let Some(c)=&mut choices{c.retain(|id,_|rail.lines.contains_key(id));}
            else{choices=Some(rail.lines.clone());}
        }
        let choices=choices?;
        if choices.len()!=1{return None}
        let line=choices.into_iter().next()?;
        if agreed.as_ref().is_some_and(|old|old!=&line){return None}
        agreed=Some(line);
    }
    agreed
}

// Never drop a later interval because the previous stop or seam failed. A
// confirmed local trace is divided into original line spans without asserting
// dispatch, boarding, or a complete corridor. Red seams are separate rows.
fn partial_projection(g:&Connection,v:&Value,stops:&[Stop],sidecar:&PartialRows,fast:bool,names:Option<&Connection>)->Result<Vec<Value>> {
    let Some(all)=v["rows"].as_array() else{return Ok(Vec::new())};
    let mut out:Vec<Value>=Vec::new();
    let mut previous:Option<(Clip,Value)>=None;
    let mut probes=Network::new(g);
    for (i,row) in all.iter().enumerate() {
        let calls=stops.get(i).zip(stops.get(i+1));
        let duration=calls.and_then(|(a,b)|b.arrival.zip(a.departure)).and_then(|(a,b)|a.checked_sub(b));
        let (from_stop,to_stop)=calls.map_or((None,None),|(a,b)|(Some(a),Some(b)));
        let blocked=sidecar.get(&i).filter(|(p,_)|p.is_empty()&&row["user_edited"]!=true)
            .and_then(|(_,e)|serde_json::from_str::<Value>(e).ok())
            .filter(|e|e["status"]=="blocked")
            .and_then(|e|e["reason"].as_str().filter(|s|!s.is_empty()).map(str::to_owned));
        let source=sidecar.get(&i).and_then(|(p,e)|{
            if !calls.is_some_and(|(a,b)|probes.station_known(a.rail.as_deref())&&probes.station_known(b.rail.as_deref())) {return None}
            let proof=serde_json::from_str::<Value>(e).unwrap_or_default();
            let named_platforms=proof["station_face_proofs"].as_array().into_iter().flatten()
                .flat_map(|faces|faces.as_array().into_iter().flatten())
                .chain(proof["origin_face"].as_array().into_iter().flatten())
                .chain(proof["destination_face"].as_array().into_iter().flatten())
                .chain([&proof["origin_face"],&proof["destination_face"]]);
            let has_platform=named_platforms.filter_map(Value::as_str).any(|id|
                g.query_row("SELECT EXISTS(SELECT 1 FROM source_object WHERE ref=? AND
                    (json_extract(tags,'$.railway')='platform' OR json_extract(tags,'$.public_transport')='platform'))",
                  [id],|r|r.get::<_,bool>(0)).unwrap_or(false));
            let yard=if proof["kind"]=="scoped_passenger_route"&&proof["scope"]=="partial_draft_only"&&has_platform {
                proof["yard_diagnostic_edges"].as_array().into_iter().flatten()
                  .filter_map(Value::as_str).map(str::to_owned).collect::<BTreeSet<_>>()
            }else{BTreeSet::new()};
            duration.is_some_and(|t|probes.validates_partial(p,fast,t,&yard)).then_some((p,e,yard))
        });
        let mut draft_yard=BTreeSet::new();
        let (mut clips,mut evidence)=if blocked.is_some() {
            (Vec::new(),String::new())
        }else if row["status"]=="ok"&&row["control_error"].is_null() {
            let tracks=serde_json::from_value::<Vec<(String,bool)>>(row["tracks"].clone()).unwrap_or_default();
            (tracks.into_iter().map(|(id,f)|(id,f,if f{0.}else{1.},if f{1.}else{0.})).collect(),"已核验的本地编辑".to_owned())
        }else if let Some((p,e,yard))=source {
            draft_yard=yard;
            let label=if draft_yard.is_empty(){evidence_label(e)}else{"限于已核对的进出站股道；仅供编辑，不是正式径路".to_owned()};
            (p.clone(),label)
        }else{
            (serde_json::from_value::<Vec<Clip>>(row["partial_clips"].clone()).unwrap_or_default(),"当前图包与时刻下唯一可核验的区间候选".to_owned())
        };
        let mut search_reason=None;
        if clips.is_empty()&&blocked.is_none()&&row["control_error"].is_null()&&row["status"]=="unknown"
            &&row["candidates"].as_array().is_none_or(|a|a.is_empty()) {
            if let Some(((a,b),seconds))=calls.zip(duration) {
                match search_missing_interval(g,&mut probes,a,b,fast,seconds) {
                    Ok((p,reason)) if !p.is_empty()=>{clips=p;evidence=reason;},
                    Ok((_,reason))=>{search_reason=Some(reason);},
                    Err(err)=>{search_reason=Some(format!("有向搜索读取失败：{err}"));}
                }
            }
        }
        let clips=normalize(&clips);
        if clips.is_empty(){
            let origin=previous.take().map(|p|p.1).unwrap_or_else(||stop_anchor(from_stop,&row["from_name"]));
            let target=stop_anchor(to_stop,&row["to_name"]);
            let reason=blocked.as_deref().or(search_reason.as_deref()).or(row["reason"].as_str().filter(|s|!s.is_empty()))
                .unwrap_or("本段走行路径未核定");
            // This is display evidence only. Keep no adopted clips/trace; it
            // cannot affect the preceding/following track contact or publication.
            if blocked.is_none() && row["status"]=="candidate"
                && let Some(options)=row["continuous_preview"].as_array() && !options.is_empty() {
                out.push(json!({"from":origin,"to":target,"status":"candidate","local_index":i,
                    "reason":"连续参考走法／端点待核","reference_preview":options,
                    "diagnostics":[{"index":i,"from":row["from_name"],"to":row["to_name"],"reason":reason}]}));
                continue;
            }
            let previews=row["local_preview"].as_array().cloned().unwrap_or_default();
            let hard=blocked.is_some()||row["status"]=="separate"||row["status"]=="failed";
            let line=(!hard&&row["local_options_complete"]==true).then(||common_local_line(g,&previews)).flatten();
            let reason=if !hard&&!previews.is_empty(){"局部走法有轨道依据；接续与乘降待核"}else{reason};
            let mut rejected_islands=row["rejected_islands"].as_array().cloned().unwrap_or_default();
            for island in &mut rejected_islands {
                let path=serde_json::from_value::<Vec<Clip>>(island["signed_clips"].clone()).unwrap_or_default();
                if let Ok(mut parts)=project_scoped(g,&path,None,None,true,&BTreeSet::new(),&operational_identity::Boundaries::new()){
                    apply_audited_rows(g,names,&mut parts);
                    let parts=checked_presentation(parts,&mut probes);
                    island["parts"]=json!(parts.iter().map(|r|json!({"line_id":r["line_id"],"line_name":r["line_name"],
                        "from":r["from"],"to":r["to"]})).collect::<Vec<_>>());
                }
            }
            out.push(json!({"from":origin,"to":target,"status":if hard{"failed"}else{"candidate"},
              "blocking_evidence":hard,"local_index":i,"local_preview":previews,"rejected_islands":rejected_islands,"local_options_complete":row["local_options_complete"],"reason":reason,
              "line_id":line.as_ref().map(|x|&x.0),"line_name":line.as_ref().map(|x|&x.1),
              "diagnostics":[{"index":i,"from":row["from_name"],"to":row["to_name"],"reason":reason}]}));
            continue;
        }
        let mut spans=project_scoped(g,&clips,None,None,true,&draft_yard,&operational_identity::Boundaries::new())?;
        if let Some(s)=from_stop {name_stop_port(&mut spans[0]["from"],s);}
        if let (Some(s),Some(last))=(to_stop,spans.last_mut()) {name_stop_port(&mut last["to"],s);}
        let left=row["from_name"].as_str().unwrap_or("");
        let right=row["to_name"].as_str().unwrap_or("");
        let mut kinds=vec!["接轨位置待核";spans.len()+1];
        for (i,pair) in spans.windows(2).enumerate() {
            if pair[0]["line_id"].is_string()&&pair[1]["line_id"].is_string()&&pair[0]["line_id"]!=pair[1]["line_id"] {
                kinds[i+1]="换线点待核";
            }
        }
        for (i,r) in spans.iter_mut().enumerate() {
            add_context(&mut r["from"],left,right,kinds[i]);
            add_context(&mut r["to"],left,right,kinds[i+1]);
            r["explicit_track_edit"]=row["user_edited"].clone();
        }
        if let Some((last,left))=previous.take(){
            if let Err(reason)=probes.contact(&last,&clips[0]){
                let name=&row["from_name"];
                let right=spans[0]["from"].clone();
                let turns=reversal(&last,&clips[0]);
                out.push(json!({"from":left,"to":right,"status":"failed","blocking_evidence":!turns,"local_index":i,
                    "reversal":turns.then(||json!({"arrival":last,"departure":clips[0],"evidence":"相邻区段参考轨迹在同一股道同一位置反向，实际折返待核"})),
                    "reason":if turns{format!("{}折返作业待核",name.as_str().unwrap_or("停站点"))}else{format!("{}接续未通过：{}",name.as_str().unwrap_or("停站点"),reason)},
                    "diagnostics":[{"index":i,"from":name,"to":name,"reason":reason}]}));
            }
        }
        previous=clips.last().zip(spans.last()).map(|(clip,r)|(clip.clone(),r["to"].clone()));
        for r in &mut spans {
            r["local_index"]=json!(i);
            r["evidence"]=json!(evidence);
            r["diagnostics"]=json!([{"index":i,"from":row["from_name"],"to":row["to_name"],"reason":evidence}]);
        }
        out.extend(spans);
    }
    apply_audited_rows(g,names,&mut out);
    Ok(checked_presentation(out,&mut probes))
}

fn read_clips(row:&Value)->Vec<Clip>{
    serde_json::from_value(row["clips"].clone()).unwrap_or_default()
}

fn protected_passage_port(v:&Value)->bool{
    matches!(v["name_basis"].as_str(),Some("audited_context"|"timetable_outer")) || (v["name_basis"]=="audited_signed_pair" && v["junction_entity_kind"]=="line_office")
        ||matches!(v["name_basis"].as_str(),Some("mapped_place"|"named_source_node"))&&v["name"].as_str().is_some_and(|s|s.contains("线路所"))
}

fn join_rows(probes:&mut Network<'_>,a:&Value,b:&Value)->bool{
    let (l,r)=(&a["to"],&b["from"]);
    if a["status"]=="failed"||b["status"]=="failed"||a["explicit_track_edit"]==true||b["explicit_track_edit"]==true
        || protected_passage_port(l)||protected_passage_port(r)
        ||l["place_id"].is_string()&&r["place_id"].is_string()&&l["place_id"]!=r["place_id"]{return false}
    last_clip(a).zip(first_clip(b)).is_some_and(|(u,v)|probes.contact(&u,&v).is_ok())
}

fn same_line_join(probes:&mut Network<'_>,a:&Value,b:&Value)->bool {
    a["status"]=="bound"&&b["status"]=="bound"&&a["line_id"].is_string()&&a["line_id"]==b["line_id"]
        &&(actual_join(probes,a,b)||last_clip(a).zip(first_clip(b)).is_some_and(|(l,r)|reversal(&l,&r)))
}

fn merge_display_row(left:&mut Value,right:Value){
    let mut parts=left["internal_points"].as_array().cloned().unwrap_or_default();
    let mut local=last_clip(left).into_iter().collect::<Vec<_>>();
    if right["line_id"].is_null(){local.extend(read_clips(&right));}
    else{local.extend(first_clip(&right));}
    let turning=last_clip(left).zip(first_clip(&right)).is_some_and(|(l,r)|reversal(&l,&r));
    parts.push(json!({"arrival":left["to"],"departure":right["from"],"clips":normalize(&local),"reversal":turning,
        "reason":if turning{"参考径路在同一股道位置折返；已保留到发方向，实际作业证据待核"}else{"同线有向连续；原始端口保留，不作为换线点"}}));
    parts.extend(right["internal_points"].as_array().into_iter().flatten().cloned());
    left["internal_points"]=json!(parts);
    if right["line_id"].is_null() {left["display_continuation"]=json!(true);}
    left["to"]=right["to"].clone();
    left["span_meters"]=json!(left["span_meters"].as_f64().unwrap_or(0.)+right["span_meters"].as_f64().unwrap_or(0.));
    let mut clips=read_clips(left); clips.extend(read_clips(&right));
    let clips=normalize(&clips);
    left["track_count"]=json!(clips.len());
    left["trace"]=json!(clips.iter().map(|x|(&x.0,x.1)).collect::<Vec<_>>());
    left["clips"]=json!(clips);
    if let Some(details)=left["diagnostics"].as_array_mut() {
        for item in right["diagnostics"].as_array().into_iter().flatten() {
            if !details.iter().any(|x|x["index"]==item["index"]){details.push(item.clone());}
        }
    }
    if left["evidence"]!=right["evidence"]{
        left["evidence"]=json!("多个连续区间，各区间来源见诊断记录");
    }
}

// Only presentation is consolidated. Clipped draft trace and every removed
// display boundary survive in the row, and the formal Corridor never changes.
fn collapse_pass_through(rows:Vec<Value>,probes:&mut Network<'_>)->Vec<Value>{
    let mut out=Vec::new();
    let mut source=std::collections::VecDeque::from(rows);
    while let Some(mut left)=source.pop_front(){
        if left["status"]!="bound"||!left["line_id"].is_string(){out.push(left);continue}
        while let Some(right)=source.front() {
            if same_line_join(probes,&left,right) {
                merge_display_row(&mut left,source.pop_front().unwrap());continue
            }
            // Look at most four display spans ahead, allowing only short
            // pieces with no named line, never an ambiguous competing line.
            // Accumulate separately so a failed check cannot drop a real row.
            let mut neutral:Vec<&Value>=Vec::new();
            let mut metres=0.;
            let mut edges=0;
            let mut ended=false;
            for r in source.iter().take(5) {
                let prior=neutral.last().copied().unwrap_or(&left);
                if !actual_join(probes,prior,r){break}
                if r["status"]=="bound"&&r["line_id"]==left["line_id"]&&!neutral.is_empty(){
                    ended=true;break
                }
                if r["status"]!="candidate"||!r["line_id"].is_null()
                    ||r["line_options"].as_object().is_none_or(|x|!x.is_empty()) {break}
                let Some(count)=r["track_count"].as_u64()else{break};
                edges+=count;metres+=r["span_meters"].as_f64().unwrap_or(f64::INFINITY);
                if (!r["local_connector"].as_bool().unwrap_or(false)&&(edges>24||metres>1800.))||edges>128||metres>12000.
                    ||!read_clips(r).windows(2).all(|p|probes.contact(&p[0],&p[1]).is_ok()){break}
                neutral.push(r);
            }
            if !ended{break}
            let count=neutral.len();
            for _ in 0..=count {merge_display_row(&mut left,source.pop_front().unwrap());}
        }
        out.push(left);
    }
    out
}

// Overlapping route relations need not make one independently physical
// interval read as a series of switch guesses. Only group when at least two
// source line identities remain common; never pick a line in this pass.
fn collapse_ambiguous(rows:Vec<Value>,probes:&mut Network<'_>)->Vec<Value>{
    let mut out=Vec::new();
    let mut source=std::collections::VecDeque::from(rows);
    while let Some(mut left)=source.pop_front(){
        if left["status"]!="candidate" {out.push(left);continue}
        let mut common=left["line_options"].as_object().cloned().unwrap_or_default();
        if common.len()<2 {out.push(left);continue}
        while let Some(right)=source.front(){
            if right["status"]!="candidate"||!join_rows(probes,&left,right){break}
            let matching=common.iter().filter(|(k,_)|right["line_options"].get(*k).is_some())
                .map(|(k,v)|(k.clone(),v.clone())).collect::<serde_json::Map<_,_>>();
            if matching.len()>=2 {
                common=matching;merge_display_row(&mut left,source.pop_front().unwrap());continue
            }
            let (Some(leadin),Some(after))=(source.front(),source.get(1))else{break};
            let matching=common.iter().filter(|(k,_)|after["line_options"].get(*k).is_some())
                .map(|(k,v)|(k.clone(),v.clone())).collect::<serde_json::Map<_,_>>();
            if matching.len()<2||after["status"]!="candidate"||!join_rows(probes,leadin,after)||
                leadin["line_options"].as_object().is_none_or(|x|!x.is_empty())||
                leadin["span_meters"].as_f64().is_none_or(|m|m>1800.)||
                leadin["track_count"].as_u64().is_none_or(|n|n>24)||
                !read_clips(leadin).windows(2).all(|p|probes.contact(&p[0],&p[1]).is_ok()){break}
            common=matching;
            merge_display_row(&mut left,source.pop_front().unwrap());
            merge_display_row(&mut left,source.pop_front().unwrap());
        }
        left["line_options"]=json!(common);
        out.push(left);
    }
    out
}

fn ordered_geometry(rows:&[Value])->Vec<Clip>{
    let mut route=Vec::new();
    for row in rows {
        route.extend(serde_json::from_value::<Vec<Clip>>(row["junction"]["connector_clips"].clone()).unwrap_or_default());
        route.extend(read_clips(row));
    }
    normalize(&route)
}

fn blocked_signature(rows:&[Value])->Vec<Value>{
    rows.iter().filter(|r|r["status"]=="failed").map(|r|
        json!([r["local_index"], r["from"]["id"],r["from"]["track"],r["from"]["fraction"],
            r["to"]["id"],r["to"]["track"],r["to"]["fraction"],r["reason"]])).collect()
}

fn local_choices(rows:&[Value])->Vec<(u64,Value,Value)> {
    rows.iter().flat_map(|r|{
        if let Some(parts)=r["gap_windows"].as_array(){parts.iter().collect::<Vec<_>>()}else{vec![r]}
    }).flat_map(|part|part["local_preview"].as_array().into_iter().flatten().map(move |v|
        (part["local_index"].as_u64().unwrap_or(u64::MAX),v["key"].clone(),v["signed_clips"].clone())))
        .collect()
}

fn checked_presentation(rows:Vec<Value>,probes:&mut Network<'_>)->Vec<Value>{
    let before=ordered_geometry(&rows);
    let blocked=blocked_signature(&rows);
    let mut display=collapse_candidate_windows(fold_terminal_connectors(project_interchanges(collapse_ambiguous(collapse_pass_through(rows.clone(),probes),probes),probes),probes));
    display=fold_supported_transition_windows(display,probes.database());
    display=fold_certified_identity_with_pending_sections(display);
    finish_editable_rows(&mut display);
    let after=ordered_geometry(&display);
    let after_blocked=blocked_signature(&display);
    let clips_unchanged=before==after;
    let failures_unchanged=blocked==after_blocked;
    let local_choices_unchanged=local_choices(&rows)==local_choices(&display);
    let fallback=!(clips_unchanged&&failures_unchanged&&local_choices_unchanged);
    if fallback{tracing::warn!("corridor presentation failed conservation; original rows retained");}
    let mut rows=if fallback{rows}else{display};
    let local_choice_count=local_choices(&rows).len();
    if let Some(first)=rows.first_mut(){
        let digest=|c:&[Clip]|format!("{:x}",Sha256::digest(serde_json::to_vec(c).unwrap_or_default()));
        first["presentation_proof"]=json!({"version":"junction_main_detail_v1","fallback":fallback,
            "clips_unchanged":clips_unchanged,"failures_unchanged":failures_unchanged,"local_choices_unchanged":local_choices_unchanged,"local_choices":local_choice_count,
            "input_clips":before.len(),"output_clips":after.len(),"input_failed":blocked.len(),"output_failed":after_blocked.len(),
            "input_digest":digest(&before),"output_digest":digest(&after)});
    }
    rows
}

// A middle local window sometimes has the same two physical railways in
// every admissible option, while both neighboring windows already have the
// respective canonical line IDs. Do not add a third placeholder main row.
// Keep each ordered signed option in the right-hand row's editable details;
// this does not prove the end-to-end berth or the exact switch's ownership.
fn fold_supported_transition_windows(mut rows:Vec<Value>,g:&Connection)->Vec<Value>{
    fn unresolved(r:&Value)->bool{
        r["status"]=="candidate"&&read_clips(r).is_empty()
            &&r["reference_preview"].as_array().is_none_or(|v|v.is_empty())
    }
    fn covers(g:&Connection,variant:&Value,left:(&str,&str),right:(&str,&str))->bool{
        if variant["railway_names"]!=json!([left.1,right.1]){return false}
        let Ok(clips)=serde_json::from_value::<Vec<Clip>>(variant["signed_clips"].clone())else{return false};
        let Ok(rails)=read_tracks(g,&clips)else{return false};
        let mut left_seen=false;
        for p in clips {
            let Some(rail)=rails.get(&p.0)else{return false};
            if !direction(Some(rail),p.1){return false}
            if rail.lines.contains_key(left.0){left_seen=true;}
            else if left_seen&&rail.lines.contains_key(right.0){return true}
        }
        false
    }
    let original=|r:&Value|r["gap_windows"].as_array().cloned().unwrap_or_else(||vec![r.clone()]);
    let mut i=1;
    while i+1<rows.len(){
        let eligible={
            let (a,m,b)=(&rows[i-1],&rows[i],&rows[i+1]);
            if !unresolved(a)||!unresolved(m)||!unresolved(b)||!m["line_id"].is_null(){false}
            else if let Some(((a_id,a_name),(b_id,b_name)))=a["line_id"].as_str().zip(a["line_name"].as_str())
                .zip(b["line_id"].as_str().zip(b["line_name"].as_str())){
                a_id!=b_id&&original(m).iter().all(|w|w["local_options_complete"]==true
                    &&w["local_preview"].as_array().is_some_and(|v|!v.is_empty()
                        &&v.iter().all(|variant|covers(g,variant,(a_id,a_name),(b_id,b_name)))))
            }else{false}
        };
        if !eligible {i+=1;continue}
        let m=rows.remove(i);
        let b=&mut rows[i];
        let mut parts=original(&m);
        parts.extend(original(b));
        b["gap_windows"]=json!(parts);
        b["local_preview"]=json!([]);
        b["from"]=m["from"].clone();
        b["reason"]=json!("前后线路均有局部轨道依据；接轨地点与上下游仍待核");
        let mut diagnostics=m["diagnostics"].as_array().cloned().unwrap_or_default();
        diagnostics.extend(b["diagnostics"].as_array().into_iter().flatten().cloned());
        b["diagnostics"]=json!(diagnostics);
        i+=1;
    }
    rows
}

// Adjacent sections may agree on the exact railway identity but not on
// which whole-slice path to adopt. A pending section does not make a second
// occurrence of that railway a transfer. Its choices are never spliced
// into adopted geometry; actual red seams still take precedence.
fn fold_certified_identity_with_pending_sections(rows:Vec<Value>)->Vec<Value>{
    let mut out:Vec<Value>=Vec::new();
    let pending=|r:&Value|r["status"]=="candidate"&&(r["signed_sections_pending"]==true
        ||read_clips(r).is_empty()&&r["reference_preview"].as_array().is_none_or(|v|v.is_empty()));
    let stable=|r:&Value|matches!(r["status"].as_str(),Some("bound"|"candidate"))&&r["line_id"].is_string()
        &&r["explicit_track_edit"]!=true;
    let windows=|r:&Value|r["gap_windows"].as_array().cloned().unwrap_or_else(||{
        if pending(r)&&read_clips(r).is_empty(){vec![r.clone()]}else{vec![]}
    });
    let signed=|r:&Value|r["signed_sections"].as_array().cloned().unwrap_or_else(||{
        let c=read_clips(r);if c.is_empty(){vec![]}else{vec![json!(c)]}
    });
    for row in rows{
        if let Some(previous)=out.last_mut().filter(|p|stable(p)&&stable(&row)&&p["line_id"]==row["line_id"]
            &&(pending(p)||pending(&row))&&row["junction"].is_null()&&row["reversal"].is_null()
            &&p["reference_preview"].as_array().is_none_or(|v|v.is_empty())
            &&row["reference_preview"].as_array().is_none_or(|v|v.is_empty())){
            let mut pending_parts=windows(previous);pending_parts.extend(windows(&row));
            let mut signed_parts=signed(previous);signed_parts.extend(signed(&row));
            let mut clips=read_clips(previous);clips.extend(read_clips(&row));
            let clips=normalize(&clips);
            let mut diagnostics=previous["diagnostics"].as_array().cloned().unwrap_or_default();
            diagnostics.extend(row["diagnostics"].as_array().into_iter().flatten().cloned());
            let mut internal=previous["internal_points"].as_array().cloned().unwrap_or_default();
            internal.extend(row["internal_points"].as_array().into_iter().flatten().cloned());
            previous["internal_points"]=json!(internal);
            if !row["terminal_lead_arrival"].is_null(){
                previous["terminal_lead_arrival"]=row["terminal_lead_arrival"].clone();
            }
            previous["status"]=json!("candidate");
            previous["signed_sections_pending"]=json!(true);
            previous["signed_sections"]=json!(signed_parts);
            previous["reason"]=json!("同一线路的已核区段已保留；其余局部走法与衔接待核");
            previous["to"]=row["to"].clone();
            previous["local_preview"]=json!([]);
            previous["gap_windows"]=json!(pending_parts);
            previous["diagnostics"]=json!(diagnostics);
            previous["track_count"]=json!(clips.len());
            previous["trace"]=json!(clips.iter().map(|c|(&c.0,c.1)).collect::<Vec<_>>());
            previous["clips"]=json!(clips);
        }else{out.push(row);}
    }
    out
}

fn collapse_candidate_windows(rows:Vec<Value>)->Vec<Value> {
    let mut out:Vec<Value>=Vec::new();
    let missing=|r:&Value|r["status"]=="candidate"&&read_clips(r).is_empty()&&r["reference_preview"].as_array().is_none_or(|v|v.is_empty());
    for row in rows {
        if missing(&row)&&let Some(prior)=out.last_mut().filter(|p|missing(p)&&p["line_id"]==row["line_id"]) {
            // The range remains one editable gap; keep every original interval
            // and its own alternatives for diagnosis, without adopting a path.
            let mut windows=prior["gap_windows"].as_array().cloned().unwrap_or_else(||vec![prior.clone()]);
            windows.push(row.clone());
            prior["gap_windows"]=json!(windows);
            prior["local_preview"]=json!([]);
            prior["to"]=row["to"].clone();
            prior["reason"]=json!("多个相邻参考区段的端口或走法待核；逐段记录见接轨详情");
            if let Some(d)=prior["diagnostics"].as_array_mut(){d.extend(row["diagnostics"].as_array().into_iter().flatten().cloned());}
        }else{out.push(row);}
    }
    out
}

// Only a real, operating, continuously traversed station lead can be retained
// with the adjacent main line. Its signed clips and endpoint remain available.
fn fold_terminal_connectors(mut rows:Vec<Value>,probes:&mut Network<'_>)->Vec<Value> {
    if rows.len()<2{return rows}
    let lead=|r:&Value|r["status"]=="candidate"&&r["line_id"].is_null()
        &&r["line_options"].as_object().is_some_and(|v|v.is_empty())
        &&r["span_meters"].as_f64().is_some_and(|m|m<=if r["local_connector"]==true{50_000.}else{12_000.})
        &&r["track_count"].as_u64().is_some_and(|n|n<=if r["local_connector"]==true{256}else{128})
        &&!read_clips(r).is_empty();
    while rows.len()>1&&lead(&rows[0])&&rows[1]["status"]=="bound"
        &&actual_join(probes,&rows[0],&rows[1])&&read_clips(&rows[0]).windows(2).all(|p|probes.contact(&p[0],&p[1]).is_ok()) {
        let mut first=rows.remove(0);
        let second=rows.remove(0);
        first["terminal_lead"]=json!({"kind":"departure","clips":first["clips"],"from":first["from"],"to":first["to"],"identity_pending":first["local_connector"]!=true});
        first["line_id"]=second["line_id"].clone();first["line_name"]=second["line_name"].clone();
        first["line_options"]=second["line_options"].clone();first["status"]=json!("bound");first["reason"]=json!("");
        merge_display_row(&mut first,second);
        rows.insert(0,first);
    }
    while rows.len()>1&&lead(rows.last().unwrap())&&rows[rows.len()-2]["status"]=="bound"
        &&actual_join(probes,&rows[rows.len()-2],rows.last().unwrap())&&read_clips(rows.last().unwrap()).windows(2).all(|p|probes.contact(&p[0],&p[1]).is_ok()) {
        let last=rows.pop().unwrap();let previous=rows.last_mut().unwrap();
        previous["terminal_lead_arrival"]=json!({"kind":"arrival","clips":last["clips"],"from":last["from"],"to":last["to"],"identity_pending":last["local_connector"]!=true});
        merge_display_row(previous,last);
    }
    rows
}

fn finish_editable_rows(rows:&mut [Value]) {
    for i in 0..rows.len() {
        let gap=rows[i]["status"]=="failed"||read_clips(&rows[i]).is_empty()
            ||i>0&&(rows[i-1]["status"]=="failed"||read_clips(&rows[i-1]).is_empty());
        let pending_window=rows[i]["status"]=="candidate"&&read_clips(&rows[i]).is_empty();
        let pending_line=rows[i]["line_id"].is_string()&&(pending_window||rows[i]["signed_sections_pending"]==true);
        let port=&mut rows[i]["from"];
        if i>0&&!verified_owner(port)&&pending_window&&port["name_basis"]=="gap_stop" {
            port["location_hint"]=port["name"].clone();port["name"]=json!("");
            if pending_line{port["location_pending"]=json!(true);}
        }
        if i>0&&pending_line&&port["name"].as_str().unwrap_or("").is_empty(){port["location_pending"]=json!(true);}
        if i>0&&!verified_owner(port)&&!gap {
            if port["location_hint"].is_null(){port["location_hint"]=port["name"].clone();}
            port["name"]=json!("");
            port["location_pending"]=json!(true);
        }
    }
}

fn line_context(row:&Value)->Value {
    json!({"id":row["line_id"],"name":row["line_name"]})
}
fn actual_join(probes:&mut Network<'_>,a:&Value,b:&Value)->bool {
    a["status"]!="failed"&&b["status"]!="failed"
       && last_clip(a).zip(first_clip(b)).is_some_and(|(u,v)|probes.contact(&u,&v).is_ok())
}

fn display_junction(mut ports:Vec<&Value>)->Option<(String,Option<String>)>{
    ports.retain(|p|p["name"].as_str().is_some_and(|s|!s.trim().is_empty()));
    let offices=ports.iter().filter(|p|p["junction_entity_kind"]=="line_office"
        || p["name_basis"]=="mapped_place"&&p["name"].as_str().is_some_and(|v|v.contains("线路所"))).collect::<Vec<_>>();
    let canonical=if offices.is_empty(){ports.iter().filter(|p|p["place_id"].is_string()&&
        matches!(p["name_basis"].as_str(),Some("mapped_place"|"audited_signed_pair"|"timetable_line_boundary"))).collect::<Vec<_>>()}
        else{offices};
    let ids=canonical.iter().filter_map(|p|p["place_id"].as_str()).collect::<BTreeSet<_>>();
    if ids.len()==1 {
        return Some((canonical[0]["name"].as_str()?.to_owned(),ids.first().map(|x|x.to_string())))
    }
    None
}

// Keep line -> junction -> line in the main table. Join-only geometries
// belong to the appropriate transition detail, not to either named line.
fn project_interchanges(rows:Vec<Value>,probes:&mut Network<'_>)->Vec<Value>{
    let mut source=std::collections::VecDeque::from(rows);
    let mut out:Vec<Value>=Vec::new();
    while let Some(first)=source.pop_front(){
        let Some(left)=out.last()else{out.push(first);continue};
        if left["status"]!="bound"||!left["line_id"].is_string()||first["explicit_track_edit"]==true{
            out.push(first);continue
        }
        let remaining=std::iter::once(&first).chain(source.iter());
        let mut connector=Vec::new();
        let mut used=0;
        let mut found=false;
        let mut prior=left;
        let mut metres=0.;
        for row in remaining.take(17) {
            if row["explicit_track_edit"]==true||!actual_join(probes,prior,row){break}
            if row["status"]=="bound"&&row["line_id"].is_string() {
                found=row["line_id"]!=left["line_id"];break
            }
            if row["status"]!="candidate"||!row["line_id"].is_null()
                ||row["line_options"].as_object().is_none_or(|v|!v.is_empty()){break}
            let clips=read_clips(row);
            if clips.is_empty()||!clips.windows(2).all(|p|probes.contact(&p[0],&p[1]).is_ok()){break}
            metres+=row["span_meters"].as_f64().unwrap_or(f64::INFINITY);
            if metres>50_000.||connector.len()+clips.len()>256||row["local_connector"]!=true&&(clips.len()>64||row["span_meters"].as_f64().unwrap_or(f64::INFINITY)>12_000.){break}
            connector.extend(clips);prior=row;used+=1;
        }
        if !found{out.push(first);continue}
        let mut mid=Vec::new();
        let mut right=if used==0{first}else{
            mid.push(first);
            for _ in 1..used{mid.push(source.pop_front().unwrap());}
            source.pop_front().unwrap()
        };
        let ports=std::iter::once(&left["to"]).chain(mid.iter().flat_map(|r|[&r["from"],&r["to"]]))
            .chain(std::iter::once(&right["from"])).collect::<Vec<_>>();
        let display=display_junction(ports);
        let original_exit=right["from"].clone();
        let original_entry=left["to"].clone();
        if let Some((caption,_))=display.as_ref() {
            right["from"]["name"]=json!(caption);
            right["from"]["place_id"]=json!(display.as_ref().and_then(|(_,id)|id.as_deref()));
            if !verified_owner(&right["from"]){right["from"]["name_basis"]=json!("mapped_place");}
        } else if !verified_owner(&right["from"]) {
            let mut context=right["from"].clone();
            context["name_basis"]=json!("unidentified");
            let enter=left["diagnostics"].as_array().and_then(|items|items.last()).and_then(|v|v["from"].as_str()).unwrap_or("");
            let exit=right["diagnostics"].as_array().and_then(|items|items.first()).and_then(|v|v["to"].as_str()).unwrap_or("");
            add_context(&mut context,enter,exit,"换线点归属待核");
            right["from"]["name"]=context["name"].clone();
            right["from"]["location_hint"]=context["location_hint"].clone();
            right["from"]["location_pending"]=json!(true);
        }
        let connector=normalize(&connector);
        let complete=connector.iter().all(|c|(c.2-if c.1{0.}else{1.}).abs()<1e-8&&(c.3-if c.1{1.}else{0.}).abs()<1e-8)
            &&original_exit["clip"]!=true&&original_entry["clip"]!=true;
        // The editor's composed route accepts whole-edge connectors only. If
        // a verified draft contains fractional clips, keep it read-only as
        // baseline evidence; the user may select a fresh exact candidate.
        right["from"]["entry"]=original_entry["id"].clone();
        right["from"]["connector"]=json!(connector.iter().map(|c|(&c.0,c.1)).collect::<Vec<_>>());
        right["from"]["fractional_junction"]=json!(!complete);
        let route=last_clip(left).into_iter().chain(connector.iter().cloned()).chain(first_clip(&right)).collect::<Vec<_>>();
        right["junction"]=json!({"status":"verified","incoming":line_context(left),"outgoing":line_context(&right),
            "entry":original_entry,"exit":original_exit,"clips":normalize(&route),"connector_clips":connector,
            "anchor_group":display.as_ref().and_then(|(_,id)|id.as_deref()),"anchor_label":right["from"]["name"],"reason":"已通过当前图包有向实体接续；不代表实车进路授权",
            "internal_rows":mid.iter().map(|r|json!({"from":r["from"],"to":r["to"],"diagnostics":r["diagnostics"],"evidence":r["evidence"]})).collect::<Vec<_>>()});
        if let Some(diagnostics)=right["diagnostics"].as_array_mut(){
            for item in mid.iter().filter_map(|m|m["diagnostics"].as_array()).flatten() {
                if !diagnostics.iter().any(|x|x["index"]==item["index"]){diagnostics.push(item.clone());}
            }
        }
        out.push(right);
    }
    out
}

fn repair_windows(v:&Value)->Vec<Value> {
    let Some(rr)=v["rows"].as_array() else {return Vec::new()};
    rr.iter().enumerate().map(|(i,r)|{
        let join=v["joins"].get(i).filter(|j|j["status"]=="failed");
        let reason=r["reason"].as_str().unwrap_or("");
        let status=r["status"].as_str().unwrap_or("unknown");
        let lines=r["candidate_options"].as_array().into_iter().flatten()
          .filter(|q|q["rejected"].is_null()&&q["within_time"]==true)
          .flat_map(|q|q["lines"].as_array().into_iter().flatten().filter_map(Value::as_str))
          .collect::<BTreeSet<_>>();
        let blocked=status=="failed"||status=="separate";
        let pending_passenger=reason.contains("乘降待");
        let status=if blocked&&!pending_passenger{"failed"}else if !lines.is_empty()||pending_passenger{"candidate"}else{"pending"};
        json!({"from":{"id":r["from_station"].as_str().unwrap_or(""),"name":r["from_name"]},
            "to":{"id":r["to_station"].as_str().unwrap_or(""),"name":r["to_name"]},
            "status":status,"reason":reason,"local_index":i,
            "diagnostic_only":true,"candidate_lines":lines,"reported_join":join.map(|j|json!({"station":j["station"],"reason":j["reason"]}))})
    }).collect()
}

#[cfg(test)]
mod tests{
 use super::*;
 fn t(a:&str,b:&str,line:&str)->Track{
     Track{from:a.into(),to:b.into(),forward:true,reverse:false,active:true,meters:100.,class:"conventional".into(),lifecycle:"operating".into(),lines:BTreeMap::from([(line.into(),line.into())]),memberships:BTreeMap::from([(line.into(),line.into())]),local_connector:false}
 }
 #[test]
 fn scoped_yard_failure_is_distinct_from_direction_failure(){
    let mut x=t("a","b","main");
    x.class="yard".into();x.active=false;x.reverse=true;
    assert_eq!(track_guard(Some(&x),true),Some("yard_scope"));
    assert_eq!(track_guard(Some(&x),false),Some("yard_scope"));
    assert!(!direction(Some(&x),true));
    x.active=true;x.reverse=false;
    assert_eq!(track_guard(Some(&x),false),Some("direction"));
    assert_eq!(track_guard(Some(&x),true),None);
 }
 #[test]
 fn dated_timing_hold_does_not_disappear_or_create_a_track_break() {
    let windows=vec![json!({"status":"failed","local_index":0,"reason":"conflicting date-specific times",
        "from":{"name":"A"},"to":{"name":"B"}})];
    let geometry=vec![json!({"status":"bound"}),json!({"status":"bound"})];
    let result=unbound_validation(Some("missing_or_conflicting_times"),&windows,&geometry);
    assert_eq!(result["kind"],"timetable");
    assert_eq!(result["red_track_rows"],0);
    assert_eq!(result["diagnostics"][0]["from"],"A");
    let unbound=unbound_validation(Some("incomplete_topology"),&[],&geometry);
    assert_eq!(unbound["state"],"unbound");
    assert_eq!(unbound["red_track_rows"],0);
    assert_eq!(unbound["pending_rows"],0);
 }
 #[test]
 fn missing_or_ambiguous_legs_are_actionable_windows_not_a_fake_chain(){
    let a=json!({"rows":[
        {"from_name":"依兰","to_name":"佳木斯","from_station":"a","to_station":"b","status":"failed","reason":"有参考候选，乘降待核验","candidates":[[["tail",true]],[["other",true]]],
         "candidate_options":[{"within_time":true,"rejected":null,"lines":["哈佳线"]}]},
        {"from_name":"佳木斯","to_name":"鹤岗","from_station":"b","to_station":"c","status":"unknown","reason":"待核验"}],
        "joins":[{"status":"failed","station":"佳木斯","reason":"两端股道不接"}]});
    let q=repair_windows(&a);
    assert_eq!(q.len(),2);
    assert_eq!(q[0]["local_index"],0);
    assert_eq!(q[0]["status"],"candidate");
    assert_eq!(q[0]["reported_join"]["station"],"佳木斯");
    assert_eq!(q[1]["local_index"],1);
    assert_eq!(q[1]["from"]["id"],"b");
    assert!(q[0]["trace"].is_null());
 }
 #[test]
 fn unbound_projection_preserves_each_missing_window_and_keeps_exact_track(){
    let d=Connection::open_in_memory().unwrap();
    d.execute_batch(r#"
      CREATE TABLE node(id,longitude,latitude,source_ref);
      CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
      CREATE TABLE source_object(ref,tags);
      CREATE TABLE entity(id,name,source_ref,kind,status,class);
      CREATE TABLE line_member(line_id,member_id);
      INSERT INTO source_object VALUES ('p','{}'),('q','{}');
      INSERT INTO node VALUES ('h',0.5,2.,'h'),('p',1.,2.,'p'),('q',1.01,2.01,'q');
      INSERT INTO edge VALUES ('edge','p','q',1,0,180.),('head','h','p',1,0,160.);
      INSERT INTO entity VALUES ('edge','rail segment','edge','rail','operating','conventional'),
        ('L','干线','L','line','operating','railway');
      INSERT INTO line_member VALUES ('L','edge'),('L','head');
      INSERT INTO entity VALUES ('head','rail segment','head','rail','operating','conventional');
    "#).unwrap();
    let v=json!({"rows":[
      {"status":"unknown","partial_clips":[["head",true,0.2,0.6]],"from_name":"首站","to_name":"不会成为端点的途经站"},
      {"status":"failed","from_name":"不会成为端点的途经站","to_name":"另一途经站"},
      {"status":"ok","tracks":[["edge",true]],"from_name":"另一途经站","to_name":"末站"}
    ]});
    let r=partial_projection(&d,&v,&[],&HashMap::new(),true,None).unwrap();
    assert_eq!(r.len(),3);
    assert_eq!(r[0]["status"],"bound");
    assert_eq!(r[0]["from"]["fraction"],0.2);
    assert_eq!(r[0]["to"]["fraction"],0.6);
    assert_eq!(r[0]["diagnostics"].as_array().unwrap().len(),1);
    assert_eq!(r[1]["status"],"failed");
    assert_eq!(r[2]["status"],"bound");
    assert_eq!(r[2]["from"]["id"],"p");
    assert_eq!(r[2]["trace"],json!([["edge",true]]));
 }
 #[test]
 fn sidecar_rejects_other_versions_runs_dates_and_mismatched_stops() {
    let tmp=tempfile::tempdir().unwrap();
    let p=tmp.path().join("partial-corridor-v1.sqlite");
    let con=Connection::open(&p).unwrap();
    con.execute_batch("CREATE TABLE partial_meta(scope TEXT PRIMARY KEY); INSERT INTO partial_meta VALUES('right');
       CREATE TABLE saved(run TEXT, day TEXT, slot INTEGER, origin TEXT, destination TEXT, clips TEXT, evidence TEXT);
       CREATE VIEW partial_interval AS SELECT * FROM saved;").unwrap();
    let clips=serde_json::to_string(&vec![("rail",true,0.2,1.0)]).unwrap();
    for (run,day,slot,a,b) in [("r","2026-12-19",0,"a","b"),("r","2026-12-19",1,"c","b"),
        ("other","2026-12-19",1,"b","c"),("r","2026-12-18",1,"b","c")] {
        con.execute("INSERT INTO saved VALUES(?,?,?,?,?,?,?)",params![run,day,slot,a,b,clips,"证据"]).unwrap();
    }
    let stops=["a","b","c"].map(|x|Stop{id:x.into(),name:x.into(),rail:None,arrival:None,departure:None});
    assert!(load_partial(&p,"wrong","2026-12-19","r",&stops).unwrap().is_empty());
    let data=load_partial(&p,"right","2026-12-19","r",&stops).unwrap();
    assert_eq!(data.len(),1);
    assert_eq!(data[&0].0[0],("rail".into(),true,0.2,1.0));
 }
 #[test]
 #[ignore="uses the active national dataset and an isolated read-only sidecar"]
 fn live_partial_uses_real_shared_endpoint() {
    let packs=std::env::var_os("RAILSCOPE_NEXT_PACKS").unwrap();
    let snapshot=std::env::var("RS_PARTIAL_SNAPSHOT").unwrap();
    let run=std::env::var("RS_PARTIAL_RUN").unwrap();
    let date=std::env::var("RS_PARTIAL_DAY").unwrap();
    let result=if std::env::var_os("RS_PARTIAL_DIRECT").is_some() {
        // Faster database integration mode. The GUI smoke still goes through
        // actual pack activation and validates the full map package integrity.
        let pack=std::path::PathBuf::from(&packs).join(&snapshot);
        let manifest=crate::pack::Manifest::read(&pack).unwrap();
        let scope=format!("{snapshot}:{}",manifest.files["canonical.sqlite"]);
        let mut work=Connection::open_in_memory().unwrap();
        crate::operations::initialize(&work).unwrap();
        let b=Connection::open_with_flags(std::env::var_os("RAILSCOPE_NEXT_RESEARCH").unwrap(),
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let g=Connection::open_with_flags(pack.join("canonical.sqlite"),rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let q=serde_json::from_value(json!({"day":date,"run":run})).unwrap();
        let local=crate::operations::local_corridor::execute(&b,&mut work,&g,&snapshot,&scope,q).unwrap();
        execute(&b,&g,&date,&run,&scope,Some(local),&std::path::PathBuf::from(std::env::var_os("RAILSCOPE_NEXT_PARTIAL").unwrap()),
            std::env::var_os("RAILSCOPE_NEXT_JUNCTION_NAMES").map(std::path::PathBuf::from).as_deref()).unwrap()
    }else{
        let profile=tempfile::tempdir().unwrap();
        let engine=crate::Engine::new(packs.into(),profile.path().join("workspace.sqlite")).unwrap();
        if engine.active().as_ref().is_none_or(|p|p.manifest.snapshot!=snapshot){
            engine.activate(&snapshot).unwrap();
        }
        let req=serde_json::from_value(json!({"action":"shared","day":date,"run":run})).unwrap();
        engine.national_repair(&snapshot,req).unwrap()
    };
    assert!(result["group"].is_null(),"a partial read must not provide a whole corridor");
    let rows=result["projection"].as_array().unwrap();
    for (i,r) in rows.iter().enumerate(){
        println!("{} {} {} | {} -> {} | {}",i,r["status"],r["line_name"],r["from"]["name"],r["to"]["name"],r["reason"]);
    }
    assert!(rows.iter().any(|r|r["trace"].as_array().is_some_and(|a|!a.is_empty())&&r["line_id"].is_string()));
    if std::env::var_os("RS_REQUIRE_GAP").as_deref()!=Some(std::ffi::OsStr::new("0")){
        assert!(rows.iter().any(|r|r["status"]=="failed"));
    }
    if let Some(path)=std::env::var_os("RS_PARTIAL_OUTPUT"){
        std::fs::write(path,serde_json::to_vec_pretty(&result).unwrap()).unwrap();
    }
 }
 #[test]
 fn default_labels_raw_ids_and_bare_yards_are_not_place_names(){
    for x in ["铁路设施","铁路车站","道岔","  客场   ","货场","综合场","站场","高速场","012345","osm:way:729",
        "91a9419c-1a0c-5e93-8943-fdec00c384a9"]{assert!(!meaningful_name(x),"{x}")}
    assert!(meaningful_name("上海虹桥"));
    assert!(meaningful_name("平东线路所"));
    assert!(meaningful_name("前场枢纽（鹰厦端）"));
 }
 #[test]
 fn contextual_caption_never_creates_a_station_owner(){
    let mut raw=json!({"name":"","name_basis":"unidentified","id":"actual-switch","track":"e","forward":true,"fraction":1.});
    add_context(&mut raw,"甲","乙","换线点待核");
    assert_eq!(raw["name"],"");
    assert_eq!(raw["location_hint"],"甲—乙区间 · 换线点待核");
    assert_eq!(raw["id"],"actual-switch");
    assert!(raw["place_id"].is_null()&&!verified_owner(&raw));
    let mut station=json!({"name":"丙线路所","name_basis":"mapped_place","place_id":"j"});
    add_context(&mut station,"甲","乙","换线点待核");
    assert_eq!(station["name"],"丙线路所");
    assert_eq!(station["place_id"],"j");
 }
 #[test]
 fn short_same_line_passage_is_not_a_transfer_but_keeps_signed_debug_ports(){
    fn row(a:f64,b:f64,line:Option<&str>,slot:usize)->Value{
        json!({"from":{"id":"node","name":"甲","track":"t","fraction":a},
          "to":{"id":"node","name":"乙","track":"t","fraction":b},
          "clips":[["t",true,a,b]],"trace":[["t",true]],"track_count":1,
          "span_meters":100., "line_id":line,
          "line_options":line.map(|x|BTreeMap::from([(x,x)])).unwrap_or_default(),
          "status":if line.is_some(){"bound"}else{"candidate"},
          "diagnostics":[{"index":slot,"from":"a","to":"b"}]})
    }
    let db=Connection::open_in_memory().unwrap();
    let v=vec![row(0.,0.3,Some("A"),0),row(0.3,0.5,None,1),row(0.5,1.,Some("A"),2)];
    let x=collapse_pass_through(v.clone(),&mut Network::new(&db));
    assert_eq!(x.len(),1);
    assert_eq!(x[0]["clips"],json!([["t",true,0.,1.]]));
    assert_eq!(x[0]["internal_points"].as_array().unwrap().len(),2);
    assert_eq!(x[0]["diagnostics"].as_array().unwrap().len(),3);
    assert_eq!(x[0]["display_continuation"],true);
    let mut protected=v.clone(); protected[1]["from"]["name_basis"]=json!("mapped_place"); protected[1]["from"]["name"]=json!("某线路所");
    let folded=collapse_pass_through(protected,&mut Network::new(&db));
    assert_eq!(folded.len(),1);
    assert_eq!(folded[0]["internal_points"][0]["departure"]["name"],"某线路所");
    let mut absent=v.clone(); absent[1]["status"]=json!("failed");
    assert_eq!(collapse_pass_through(absent,&mut Network::new(&db)).len(),3);
    let mut multiple=v.clone(); multiple[1]["line_options"]=json!({"A":"a","B":"b"});
    assert_eq!(collapse_pass_through(multiple,&mut Network::new(&db)).len(),3);
    let mut alternative=v; alternative[2]["line_id"]=json!("B");
    assert_eq!(collapse_pass_through(alternative,&mut Network::new(&db)).len(),3);
 }
 #[test]
 fn contact_conflicts_require_exact_instance_variant_end_and_direction(){
    let db=Connection::open_in_memory().unwrap();
    db.execute_batch("CREATE TABLE continuous_contact(day TEXT,run TEXT,variant TEXT,side TEXT,edge TEXT,forward INTEGER,fraction REAL,evidence TEXT);
        INSERT INTO continuous_contact VALUES('day','run','alt','departure','a',1,0.25,'verified mismatch');").unwrap();
    let mut item=json!({"key":"alt","end_tracks":[["a",true,0.25,1.],["b",true,0.,0.75]]});
    read_candidate_contacts(&db,"day","run",&mut item);
    assert_eq!(item["contact_conflicts"],json!(["verified mismatch",null]));
    read_candidate_contacts(&db,"different","run",&mut item);
    assert_eq!(item["contact_conflicts"],json!([null,null]));
    item["end_tracks"][0][1]=json!(false);
    read_candidate_contacts(&db,"day","run",&mut item);
    assert_eq!(item["contact_conflicts"],json!([null,null]));
 }
 #[test]
 fn continuous_references_do_not_become_route_clips_or_mask_blocked_edges(){
    let graph=Connection::open_in_memory().unwrap();
    let opts=json!([{"key":"candidate-a","geometry":{"type":"MultiLineString",
      "coordinates":[[[0.,0.],[1.,1.]],[[1.,1.],[2.,1.]]]},"anchors":[[0.,0.],[2.,1.]]}]);
    let normal=json!({"rows":[{"status":"candidate","from_name":"A","to_name":"B","continuous_preview":opts}]});
    let pair=[Stop{id:"a".into(),name:"A".into(),rail:None,arrival:Some(0),departure:Some(0)},
      Stop{id:"b".into(),name:"B".into(),rail:None,arrival:Some(120),departure:Some(120)}];
    let hints=PartialRows::default();
    let projected=partial_projection(&graph,&normal,&pair,&hints,true,None).unwrap();
    assert_eq!(projected.len(),1);
    assert_eq!(projected[0]["status"],"candidate");
    assert_eq!(projected[0]["reference_preview"],opts);
    assert!(projected[0]["clips"].is_null());
    assert_eq!(projected[0]["presentation_proof"]["output_clips"],0);
    let mut bad=normal.clone(); bad["rows"][0]["status"]=json!("failed");
    let failed=partial_projection(&graph,&bad,&pair,&hints,true,None).unwrap();
    assert_eq!(failed[0]["status"],"failed");
    assert!(failed[0]["reference_preview"].is_null());
 }
 #[test]
 fn ordered_geometry_keeps_true_reverse_with_repeated_edge(){
    let a=json!({"clips":[["edge",true,0.,1.]]});
    let b=json!({"junction":{"connector_clips":[["edge",false,1.,0.]]},"clips":[["edge",true,0.,1.]]});
    let clips=ordered_geometry(&[a,b]);
    assert_eq!(clips.len(),3);
    assert_eq!(clips.iter().map(|p|p.1).collect::<Vec<_>>(),vec![true,false,true]);
 }
 #[test]
 fn curated_lookup_matches_exact_signed_pair_and_map_scope(){
    let dir=tempfile::tempdir().unwrap();
    let file=dir.path().join("junction-names-v1.sqlite");
    let db=Connection::open(&file).unwrap();
    db.execute_batch("CREATE TABLE junction_meta(scope TEXT PRIMARY KEY);
       INSERT INTO junction_meta VALUES('scope-one');
       CREATE TABLE junction_name(node TEXT,in_edge TEXT,in_forward INTEGER,out_edge TEXT,out_forward INTEGER,
         place_id TEXT,relation TEXT,evidence TEXT);
       INSERT INTO junction_name VALUES('n','l',1,'r',0,'j','exact_turnout_of','source');").unwrap();
    assert!(open_junction_names(&file,"other").is_none());
    let source=open_junction_names(&file,"scope-one").unwrap();
    let l=("l".to_owned(),true,0.,1.);
    let r=("r".to_owned(),false,1.,0.);
    assert_eq!(audited_match(&source,"n",&l,&r).unwrap().0,"j");
    assert!(audited_match(&source,"other",&l,&r).is_none());
    assert!(audited_match(&source,"n",&r,&l).is_none());
    assert!(audited_match(&source,"n",&l,&("r".into(),true,0.,1.)).is_none());
 }
 #[test]
 fn stops_do_not_split_track_sequence_but_switch_and_opposing_direction_do(){
    let p=vec![("a".into(),true,0.,0.4),("a".into(),true,0.4,1.),("b".into(),true,0.,1.),("c".into(),true,0.,1.),("d".into(),false,1.,0.)];
    let d=HashMap::from([("a".into(),t("n0","n1","R1")),("b".into(),t("n1","n2","R1")),("c".into(),t("n2","n3","R2")),("d".into(),t("n4","n3","R2"))]);
    let n=normalize(&p);assert_eq!(n.len(),4);
    assert_eq!(spans(&n,&d).iter().map(|(a,b,_,v)|(*a,*b,*v)).collect::<Vec<_>>(),vec![(0,2,true),(2,3,true),(3,4,false)]);
    let mut gap=d.clone();
    gap.get_mut("b").unwrap().lines.clear();
    cover_internal_station_gaps(&n,&mut gap,|_,_|true);
    assert!(gap["b"].lines.is_empty(),"a gap between different lines must not invent a membership");
    gap.get_mut("c").unwrap().lines=BTreeMap::from([("R1".into(),"R1".into())]);
    cover_internal_station_gaps(&n,&mut gap,|_,_|true);
    assert_eq!(spans(&n,&gap)[0].1,3,"an unnamed station throat within one line is not a new row");
 }
}

#[cfg(test)]
#[test]
fn unresolved_windows_do_not_repeat_timetable_stations_or_erase_choices() {
    let pending=|i:u64,a:&str,b:&str,key:Option<&str>| json!({
        "status":"candidate","local_index":i,"line_id":key,"from":{"name":a,"name_basis":"gap_stop"},
        "to":{"name":b,"name_basis":"gap_stop"},"local_preview":[{"key":i,"signed_clips":[["a",true,0.0,1.0]]}],
        "diagnostics":[{"index":i,"from":a,"to":b,"reason":"待核"}]
    });
    let hard=json!({"status":"failed","blocking_evidence":true,"from":{"name":"始发"},"to":{"name":"甲"},"reason":"真实冲突"});
    let source=vec![hard,pending(1,"甲","乙",None),pending(2,"乙","丙",None),
        pending(3,"丙","丁",Some("canonical")),pending(4,"丁","终点",Some("canonical"))];
    let mut rows=collapse_candidate_windows(source.clone());
    finish_editable_rows(&mut rows);
    assert_eq!(rows.len(),3);
    assert_eq!(rows[0],source[0]);
    assert_eq!(rows[1]["from"]["name"],"");
    assert_eq!(rows[1]["gap_windows"].as_array().unwrap().len(),2);
    assert_eq!(rows[2]["line_id"],"canonical");
    assert_eq!(rows[2]["to"]["name"],"终点");
    assert_eq!(local_choices(&rows),local_choices(&source));
    assert_eq!(blocked_signature(&rows),blocked_signature(&source));
}

#[cfg(test)]
#[test]
fn hard_first_gap_does_not_hide_downstream_same_line_through_stops() {
    let d=Connection::open_in_memory().unwrap();
    d.execute_batch(r#"
      CREATE TABLE node(id,longitude,latitude,source_ref);
      CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
      CREATE TABLE source_object(ref,tags);
      CREATE TABLE entity(id,name,source_ref,kind,status,class);
      CREATE TABLE line_member(line_id,member_id);
      INSERT INTO source_object VALUES ('p','{}'),('q','{}');
      INSERT INTO node VALUES ('p',1.,2.,'p'),('q',1.01,2.01,'q');
      INSERT INTO edge VALUES ('r','p','q',1,0,180.);
      INSERT INTO entity VALUES ('r','signed rail','r','rail','operating','conventional'),
        ('L','同一条干线','L','line','operating','railway');
      INSERT INTO line_member VALUES ('L','r');
    "#).unwrap();
    let plan=json!({"rows":[
        {"status":"failed","from_name":"首站","to_name":"甲站","reason":"禁止的进路"},
        {"status":"unverified","from_name":"甲站","to_name":"乙站","partial_clips":[["r",true,0.0,0.25]]},
        {"status":"unverified","from_name":"乙站","to_name":"丙站","partial_clips":[["r",true,0.25,0.75]]},
        {"status":"unverified","from_name":"丙站","to_name":"末站","partial_clips":[["r",true,0.75,1.0]]}
    ]});
    let rows=partial_projection(&d,&plan,&[],&PartialRows::default(),true,None).unwrap();
    assert_eq!(rows.len(),2,"one real hard row plus one downstream physical railway");
    assert_eq!(rows[0]["status"],"failed");
    assert_eq!(rows[0]["reason"],"禁止的进路");
    assert!(read_clips(&rows[0]).is_empty(),"don't span the real gap");
    assert_eq!(rows[1]["line_name"],"同一条干线");
    assert_eq!(rows[1]["clips"],json!([["r",true,0.0,1.0]]));
    assert_eq!(rows[1]["diagnostics"].as_array().unwrap().len(),3,"retain every original via interval");
    assert_eq!(rows[1]["internal_points"].as_array().unwrap().len(),2);
    assert_eq!(rows[0]["presentation_proof"]["failures_unchanged"],true);
}

#[cfg(test)]
#[test]
fn pending_middle_variant_requires_all_exact_neighbor_identities() {
    let d=Connection::open_in_memory().unwrap();
    d.execute_batch(r#"
      CREATE TABLE edge(id,from_node,to_node,forward,reverse,meters);
      CREATE TABLE source_object(ref,tags);
      CREATE TABLE entity(id,name,source_ref,kind,status,class);
      CREATE TABLE line_member(line_id,member_id);
      INSERT INTO source_object VALUES ('e','{}'),('f','{}');
      INSERT INTO edge VALUES ('e','p','q',1,0,180.),('f','q','r',1,0,180.);
      INSERT INTO entity VALUES ('e','e','e','rail','operating','conventional'),
        ('f','f','f','rail','operating','conventional'),('L','甲线','L','line','operating','railway'),
        ('R','乙线','R','line','operating','railway');
      INSERT INTO line_member VALUES ('L','e'),('R','f');
    "#).unwrap();
    let a=json!({"status":"candidate","line_id":"L","line_name":"甲线"});
    let b=json!({"status":"candidate","line_id":"R","line_name":"乙线"});
    let mut m=json!({"status":"candidate","local_index":1,"local_options_complete":true,
        "from":{"name":"待核站","name_basis":"gap_stop"},
        "local_preview":[{"key":"x","railway_names":["甲线","乙线"],"signed_clips":[["e",true,0.,1.],["f",true,0.,1.]]}]});
    let before=vec![a.clone(),m.clone(),b.clone()];
    let after=fold_supported_transition_windows(before.clone(),&d);
    assert_eq!(after.len(),2);
    assert_eq!(local_choices(&before),local_choices(&after));
    assert_eq!(after[1]["line_id"],"R");
    m["local_options_complete"]=json!(false);
    assert_eq!(fold_supported_transition_windows(vec![a,m,b],&d).len(),3);
}

#[cfg(test)]
#[test]
fn pending_same_identity_shares_real_line_without_creating_continuity() {
    let signed=|track:&str|json!({"status":"bound","line_id":"L","line_name":"正线",
        "clips":[[track,true,0.,1.]],"diagnostics":[{"index":0}],"from":{"id":track},"to":{"id":track}});
    let pending=json!({"status":"candidate","line_id":"L","line_name":"正线","local_index":1,
        "local_preview":[{"key":"unadopted","signed_clips":[["p",true,0.,1.]]}],"diagnostics":[{"index":1}]});
    let hard=json!({"status":"failed","blocking_evidence":true,"reason":"断开","local_index":3});
    let source=vec![signed("a"),pending,signed("b"),hard.clone(),signed("end")];
    let result=fold_certified_identity_with_pending_sections(source.clone());
    assert_eq!(result.len(),3);
    assert_eq!(result[0]["status"],"candidate");
    assert_eq!(result[0]["signed_sections_pending"],true);
    assert_eq!(result[0]["signed_sections"].as_array().unwrap().len(),2);
    assert_eq!(read_clips(&result[0]),vec![("a".into(),true,0.,1.),("b".into(),true,0.,1.)]);
    assert_eq!(result[1],hard);
    assert_eq!(ordered_geometry(&source),ordered_geometry(&result));
    assert_eq!(local_choices(&source),local_choices(&result));
    assert_eq!(blocked_signature(&source),blocked_signature(&result));
}
