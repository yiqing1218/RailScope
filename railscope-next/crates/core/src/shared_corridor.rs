//! Shared physical rail corridors are independent of train-day schedules.
use anyhow::{Context,Result,ensure};
use rusqlite::{Connection,OptionalExtension,params};
use serde_json::{Value,json};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet,HashMap};

type Clip=(String,bool,f64,f64);
#[derive(Clone,Debug,Default)]
struct Track {
    from:String,to:String,forward:bool,reverse:bool,active:bool,meters:f64,
    lines:BTreeMap<String,String>,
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
         l.id,l.name,t.meters
         FROM json_each(?1) j JOIN edge t ON t.id=j.value JOIN entity e ON e.id=t.id
         LEFT JOIN line_member m ON m.member_id=t.id
         LEFT JOIN entity l ON l.id=m.line_id AND l.kind='line' AND l.class='railway' AND l.status NOT IN ('construction','planned','disused')")?;
    let mut rows=stmt.query([ids])?;let mut out=HashMap::new();
    while let Some(r)=rows.next()?{
        let key:String=r.get(0)?;
        if !out.contains_key(&key){out.insert(key.clone(),Track{from:r.get(1)?,to:r.get(2)?,forward:r.get(3)?,reverse:r.get(4)?,active:r.get(5)?,meters:r.get(8)?,lines:BTreeMap::new()});}
        if let (Some(id),Some(name))=(r.get::<_,Option<String>>(6)?,r.get::<_,Option<String>>(7)?) {
            if !name.trim().is_empty(){out.get_mut(&key).unwrap().lines.insert(id,name);}
        }
    }
    Ok(out)
}

fn end(g:&Connection,id:&str,label:Option<&str>,clip:&Clip,arrival:bool)->Result<Value>{
    let r:Option<(f64,f64,Option<String>)>=g.query_row(
        "SELECT n.longitude,n.latitude,coalesce(nullif(json_extract(o.tags,'$.name:zh'),''),nullif(json_extract(o.tags,'$.name'),''))
         FROM node n LEFT JOIN source_object o ON o.ref=n.source_ref WHERE n.id=?",
         [id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?))).optional()?;
    let f=if arrival{clip.3}else{clip.2};
    let clipped=(f-if clip.1==arrival{1.}else{0.}).abs()>1e-8;
    let precise=r.as_ref().and_then(|x|x.2.as_deref());
    let name=label.or(precise).map(str::to_owned).unwrap_or_else(||
        if clipped{"股道内定位点".into()}else{"未命名接轨点".into()});
    Ok(json!({"id":id,"name":name,"point":r.map(|(x,y,_)|[x,y]),"clip":clipped,
        "track":clip.0,"forward":clip.1,"fraction":f}))
}
fn direction(t:Option<&Track>,d:bool)->bool{
    t.is_some_and(|x|x.active&&(if d{x.forward}else{x.reverse}))
}
fn oriented(t:&Track,d:bool)->(&str,&str){if d{(&t.from,&t.to)}else{(&t.to,&t.from)}}
fn continuous(t:&HashMap<String,Track>,a:&Clip,b:&Clip)->bool{
    let (Some(l),Some(r))=(t.get(&a.0),t.get(&b.0))else{return false};
    a.0==b.0&&a.1==b.1&&(a.3-b.2).abs()<1e-8 ||
    oriented(l,a.1).1==oriented(r,b.1).0
       &&(a.3-if a.1{1.}else{0.}).abs()<1e-8&&(b.2-if b.1{0.}else{1.}).abs()<1e-8
}

// Consume the longest span for which one source line is common to every known
// member. Station yards without relation membership are not inferred to belong
// to either adjacent line. Multiple surviving identities remain explicit.
fn spans(path:&[Clip],t:&HashMap<String,Track>)->Vec<(usize,usize,BTreeMap<String,String>,bool)>{
    let empty=BTreeMap::new();
    let mut out=Vec::new();let mut i=0;
    while i<path.len(){
        let good=direction(t.get(&path[i].0),path[i].1)&&(i==0||continuous(t,&path[i-1],&path[i]));
        let mut choices=t.get(&path[i].0).map_or_else(BTreeMap::new,|v|v.lines.clone());
        let mut z=i+1;
        while z<path.len() {
            let pass=direction(t.get(&path[z].0),path[z].1)&&continuous(t,&path[z-1],&path[z]);
            if good!=pass{break}
            let next=t.get(&path[z].0).map_or(&empty,|v|&v.lines);
            if choices.is_empty()&&next.is_empty(){z+=1;continue}
            let common=choices.iter().filter(|(k,_)|next.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
            if common.is_empty(){break} choices=common;z+=1;
        }
        out.push((i,z,choices,good));i=z;
    }
    out
}
fn cover_internal_station_gaps(path:&[Clip],tracks:&mut HashMap<String,Track>){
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
        if i==path.len()||meters>1800.||i-a>24||!path[a-1..=i].windows(2).all(|p|continuous(tracks,&p[0],&p[1])){continue}
        let (Some(left),Some(right))=(tracks.get(&path[a-1].0),tracks.get(&path[i].0))else{continue};
        let common=left.lines.iter().filter(|(k,_)|right.lines.contains_key(*k)).map(|(k,v)|(k.clone(),v.clone())).collect::<BTreeMap<_,_>>();
        if common.len()!=1{continue}
        for r in &path[a..i]{if let Some(t)=tracks.get_mut(&r.0){t.lines=common.clone();}}
    }
}
fn project(g:&Connection,path:&[Clip],start:Option<&str>,finish:Option<&str>,known:bool)->Result<Vec<Value>> {
    let mut assets=read_tracks(g,path)?;
    cover_internal_station_gaps(path,&mut assets);
    let mut out=Vec::new();
    for (i,z,choices,valid) in spans(path,&assets){
        let a=&path[i];let b=&path[z-1];
        let from=assets.get(&a.0).map_or("",|v|oriented(v,a.1).0);
        let to=assets.get(&b.0).map_or("",|v|oriented(v,b.1).1);
        let label=if choices.len()==1 {choices.values().next().cloned()}else{None};
        let id=if choices.len()==1 {choices.keys().next().cloned()}else{None};
        out.push(json!({"from":end(g,from,(i==0).then_some(start).flatten(),a,false)?,
          "to":end(g,to,(z==path.len()).then_some(finish).flatten(),b,true)?,
          "line_id":id,"line_name":label,"line_options":choices,
          "status":if !valid&&known{"failed"}else if !known||choices.len()!=1{"candidate"}else{"bound"},
          "reason":if !valid{"当前图包方向、用途或接续未通过"}else if choices.is_empty(){"原参考轨道未归属到唯一线路"}else if choices.len()>1{"有多条来源线路重叠"}else if !known{"局部参考，未验证整趟"}else{""},
          "track_count":z-i,"trace":known.then(||path[i..z].iter().map(|x|(&x.0,x.1)).collect::<Vec<_>>())}));
    }
    Ok(out)
}
pub(crate) fn execute(b:&Connection,g:&Connection,day:&str,run:&str,scope:&str,local:Option<Value>)->Result<Value>{
    chrono::NaiveDate::parse_from_str(day,"%Y-%m-%d")?;
    let (name,a,z,corridor):(String,String,String,Option<String>)=b.query_row(
        "SELECT r.code,coalesce(a.name,r.origin),coalesce(z.name,r.destination),r.corridor FROM run r
         LEFT JOIN station a ON a.id=r.origin LEFT JOIN station z ON z.id=r.destination
         WHERE r.day=? AND r.id=? AND r.record='dated_plan'",
        params![day,run],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?)))?;
    if let Some(cid)=corridor{
        let (serialized,source):(String,String)=b.query_row("SELECT edges,source FROM corridor WHERE id=?",[&cid],|r|Ok((r.get(0)?,r.get(1)?)))?;
        let raw:Vec<Clip>=serde_json::from_str(&serialized).context("参考通道轨段格式错误")?;
        ensure!(raw.len()<=60000,"参考通道轨段超出安全上限");
        let path=normalize(&raw);
        let group_id=format!("{:x}",Sha256::digest(serde_json::to_vec(&(scope,&path))?));
        // Legacy duplicate IDs may contain exactly the same directed clips.
        // Matching geography never transfers a timetable or a dispatch claim.
        let mut unique=b.prepare("SELECT r.code,r.id FROM run r JOIN corridor c ON c.id=r.corridor
          WHERE r.day=?1 AND r.record='dated_plan' AND c.edges=?2 ORDER BY r.code,r.id LIMIT 501")?;
        let refs=unique.query_map(params![day,serialized],|r|Ok(json!({"code":r.get::<_,String>(0)?,"run":r.get::<_,String>(1)?})))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let rows=project(g,&path,Some(&a),Some(&z),true)?;
        return Ok(json!({"day":day,"run":run,"code":name,"group":group_id,
            "corridor":cid,"reference_source":source,"refs":refs,"rows":rows,"first":a,"last":z}));
    }
    let mut rows=Vec::new();
    if let Some(v)=local {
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
    Ok(json!({"day":day,"run":run,"code":name,"group":null,"refs":[],"rows":rows,"first":a,"last":z}))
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
     Track{from:a.into(),to:b.into(),forward:true,reverse:false,active:true,meters:100.,lines:BTreeMap::from([(line.into(),line.into())])}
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
 fn stops_do_not_split_track_sequence_but_switch_and_opposing_direction_do(){
    let p=vec![("a".into(),true,0.,0.4),("a".into(),true,0.4,1.),("b".into(),true,0.,1.),("c".into(),true,0.,1.),("d".into(),false,1.,0.)];
    let d=HashMap::from([("a".into(),t("n0","n1","R1")),("b".into(),t("n1","n2","R1")),("c".into(),t("n2","n3","R2")),("d".into(),t("n4","n3","R2"))]);
    let n=normalize(&p);assert_eq!(n.len(),4);
    assert_eq!(spans(&n,&d).iter().map(|(a,b,_,v)|(*a,*b,*v)).collect::<Vec<_>>(),vec![(0,2,true),(2,3,true),(3,4,false)]);
    let mut gap=d.clone();
    gap.get_mut("b").unwrap().lines.clear();
    cover_internal_station_gaps(&n,&mut gap);
    assert!(gap["b"].lines.is_empty(),"a gap between different lines must not invent a membership");
    gap.get_mut("c").unwrap().lines=BTreeMap::from([("R1".into(),"R1".into())]);
    cover_internal_station_gaps(&n,&mut gap);
    assert_eq!(spans(&n,&gap)[0].1,3,"an unnamed station throat within one line is not a new row");
 }
}
